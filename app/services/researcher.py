import asyncio
import json
import logging
import re
from datetime import datetime, timezone

import httpx
from openai import AsyncOpenAI
from pydantic import ValidationError

from app.core.config import settings
from app.schemas.research import (
    CompanyResearchResult,
    ResearchQueryResult,
    ResearchSource,
    ResearchSynthesis,
)

logger = logging.getLogger(__name__)

RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}
SECTION_TITLES = (
    ("financial_news_triggers", "Financial & News Triggers"),
    ("strategic_shifts", "Strategic Shifts"),
    ("personalization_hooks", "Personalization Hooks"),
    ("concise_summary", "Concise Summary"),
)

SECTION_SOURCE_CATEGORIES = {
    "financial_news_triggers": {"financials"},
    "strategic_shifts": {"strategy"},
    "personalization_hooks": {"leadership"},
}
LEADERSHIP_TERMS = {
    "ceo", "chief", "executive", "chairman", "chairwoman", "chair",
    "president", "cfo", "cto", "coo", "founder", "vice", "officer",
}
CLAIM_STOP_WORDS = {
    "a", "an", "and", "are", "as", "at", "by", "for", "from", "in",
    "is", "it", "its", "of", "on", "or", "the", "their", "to", "was",
    "were", "with", "that", "this", "after", "before", "during", "than",
    "has", "have", "had", "be", "been", "being", "would", "could",
}


class ResearchUnavailableError(Exception):
    """Raised when every web-search query fails to return usable evidence."""


class ResearchGenerationError(Exception):
    """Raised when evidence exists but the LLM cannot synthesize it safely."""


class ResearchService:
    def __init__(self):
        self.client = AsyncOpenAI(
            base_url="https://api.groq.com/openai/v1",
            api_key=settings.GROQ_API_KEY,
        )
        self.serper_url = "https://google.serper.dev/search"
        self.timeout = httpx.Timeout(settings.RESEARCH_TIMEOUT_SECONDS)

    @staticmethod
    def _parse_sources(category: str, data: dict) -> list[ResearchSource]:
        retrieved_at = datetime.now(timezone.utc)
        sources = []
        for result in data.get("organic", []):
            title = result.get("title")
            url = result.get("link")
            snippet = result.get("snippet")
            if not title or not url or not snippet:
                continue
            sources.append(
                ResearchSource(
                    category=category,
                    title=ResearchService._normalize_statement(title),
                    url=url,
                    snippet=ResearchService._normalize_statement(snippet),
                    published_at=ResearchService._normalize_statement(
                        result.get("date") or result.get("datePublished") or ""
                    ) or None,
                    retrieved_at=retrieved_at,
                )
            )
        return sources

    @staticmethod
    def _parse_synthesis(content: str, sources: list[ResearchSource]) -> ResearchSynthesis:
        """Parse structured model output and reject references to unknown sources."""
        try:
            synthesis = ResearchSynthesis.model_validate(json.loads(content))
        except (json.JSONDecodeError, ValidationError, TypeError) as exc:
            raise ResearchGenerationError(
                "The language model returned invalid structured research."
            ) from exc

        valid_source_ids = {
            source.source_id for source in sources if source.source_id
        }
        for section_name, _ in SECTION_TITLES:
            for claim in getattr(synthesis, section_name):
                if not claim.statement.strip():
                    raise ResearchGenerationError("A research claim was empty.")
                unknown_ids = set(claim.source_ids) - valid_source_ids
                if unknown_ids:
                    raise ResearchGenerationError(
                        "The synthesis referenced source IDs that were not retrieved."
                    )
                if len(set(claim.source_ids)) != len(claim.source_ids):
                    raise ResearchGenerationError(
                        "A research claim contained duplicate source IDs."
                    )
        return synthesis

    @staticmethod
    def _claim_source_supports(
        statement: str,
        source: ResearchSource,
    ) -> bool:
        """Apply conservative lexical and numeric checks to each cited snippet."""
        evidence = ResearchService._normalize_statement(source.snippet).lower()
        claim = ResearchService._normalize_statement(statement).lower()

        claim_numbers = {
            number.replace(",", "").rstrip("%")
            for number in re.findall(r"\b\d[\d,]*(?:\.\d+)?%?\b", claim)
        }
        evidence_numbers = {
            number.replace(",", "").rstrip("%")
            for number in re.findall(r"\b\d[\d,]*(?:\.\d+)?%?\b", evidence)
        }
        if not claim_numbers.issubset(evidence_numbers):
            return False

        claim_terms = {
            term for term in re.findall(r"[a-z0-9]+", claim)
            if len(term) > 2 and term not in CLAIM_STOP_WORDS
        }
        evidence_terms = {
            term for term in re.findall(r"[a-z0-9]+", evidence)
            if len(term) > 2 and term not in CLAIM_STOP_WORDS
        }
        if not claim_terms:
            return False

        overlap = len(claim_terms & evidence_terms)
        minimum_overlap = 1 if len(claim_terms) == 1 else 2
        return overlap >= minimum_overlap and overlap / len(claim_terms) >= 0.35

    @staticmethod
    def _claim_reporting_period_is_supported(
        statement: str,
        source: ResearchSource,
    ) -> bool:
        """Require an explicit, source-grounded reporting period for financial metrics."""
        claim = ResearchService._normalize_statement(statement).lower()
        snippet = ResearchService._normalize_statement(source.snippet).lower()

        quarter_patterns = {
            1: r"\b(?:q1|first[- ]quarter)\b",
            2: r"\b(?:q2|second[- ]quarter)\b",
            3: r"\b(?:q3|third[- ]quarter)\b",
            4: r"\b(?:q4|fourth[- ]quarter)\b",
        }
        claimed_quarters = [
            quarter
            for quarter, pattern in quarter_patterns.items()
            if re.search(pattern, claim)
        ]
        claimed_fiscal_years = set(
            re.findall(r"\bfy\s?(?:20)?(\d{2})\b", claim)
        )
        claimed_named_fiscal_years = set(
            re.findall(r"\bfiscal year\s+(20\d{2})\b", claim)
        )
        claimed_calendar_years = set(
            re.findall(r"\bcalendar year\s+(20\d{2})\b", claim)
        )
        annual_claim = any(
            phrase in claim for phrase in ("annual", "full-year", "full year", "year ended")
        )

        # "Latest quarter", "the quarter", and "year over year" are not
        # reporting periods. Do not convert a publication date into a period.
        if not (
            claimed_quarters
            or claimed_fiscal_years
            or claimed_named_fiscal_years
            or claimed_calendar_years
            or annual_claim
        ):
            return False

        # A release heading such as "FY26 Q4" must not lend its period to a
        # separate annual metric bullet in the same search-result snippet.
        clauses = [
            clause.strip()
            for clause in re.split(r"[·•;]|(?<=[.!?])\s+", snippet)
            if clause.strip()
        ]
        metric_terms = {
            term for term in re.findall(r"[a-z]+", claim)
            if term in {
                "revenue", "income", "profit", "earnings", "sales",
                "growth", "margin", "cash", "capex", "azure", "cloud",
            }
        }
        metric_clauses = [
            clause for clause in clauses
            if metric_terms & set(re.findall(r"[a-z]+", clause))
        ]
        if not metric_clauses:
            return False

        if claimed_quarters:
            for quarter in claimed_quarters:
                pattern = quarter_patterns[quarter]
                if not any(re.search(pattern, clause) for clause in metric_clauses):
                    return False

        # A snippet may state the fiscal-year boundary in one sentence and
        # the annual-report metric in the next. Carry only an explicit fiscal-year
        # context forward within this snippet; never use the search-result title.
        fiscal_context_clauses = []
        active_fiscal_years = set()
        for clause in clauses:
            explicit_years = set(
                re.findall(r"\bfiscal(?: year)?\s+(20\d{2})\b", clause)
            )
            explicit_years.update(
                f"20{year}" for year in re.findall(r"\bfy\s?(?:20)?(\d{2})\b", clause)
            )
            if explicit_years:
                active_fiscal_years = explicit_years
            if metric_terms & set(re.findall(r"[a-z]+", clause)):
                fiscal_context_clauses.append((clause, set(active_fiscal_years)))

        for year in claimed_fiscal_years:
            full_year = f"20{year}"
            if not any(
                re.search(rf"\bfy\s?(?:20)?{year}\b", clause)
                or re.search(rf"\bfiscal(?: year)?\s+{full_year}\b", clause)
                or full_year in context_years
                for clause, context_years in fiscal_context_clauses
            ):
                return False

        for year in claimed_named_fiscal_years:
            if not any(re.search(rf"\bfiscal year\s+{year}\b", clause) for clause in metric_clauses):
                return False

        for year in claimed_calendar_years:
            if not any(re.search(rf"\bcalendar year\s+{year}\b", clause) for clause in metric_clauses):
                return False

        if annual_claim:
            annual_patterns = (
                r"\bannual\b", r"\bfull[- ]year\b",
                r"\bfor the year\b", r"\byear ended\b",
            )
            if not any(
                any(re.search(pattern, clause) for pattern in annual_patterns)
                for clause in metric_clauses
            ):
                return False

        return True

    @staticmethod
    def _is_stale_acquisition_claim(
        statement: str,
        source: ResearchSource,
    ) -> bool:
        """Keep old acquisition history out of the current strategic-shifts section."""
        text = f"{statement} {source.snippet}".lower()
        acquisition_terms = ("acquired", "acquisition", "acquire", "merger", "takeover")
        if not any(term in text for term in acquisition_terms):
            return False

        # Prefer dates attached to the claim itself. A newly published article can
        # still describe a deal that happened years earlier.
        statement_years = [
            int(year)
            for year in re.findall(r"\b(?:19|20)\d{2}\b", statement)
        ]
        snippet_years = [
            int(year)
            for year in re.findall(r"\b(?:19|20)\d{2}\b", source.snippet)
        ]
        event_years = statement_years or snippet_years
        if not event_years:
            return False
        return max(event_years) < datetime.now(timezone.utc).year - 1

    @staticmethod
    def _is_stale_publication(source: ResearchSource) -> bool:
        """Reject undated or older-than-365-day evidence."""
        if not source.published_at:
            return True

        raw_date = source.published_at.strip()
        parsed_date = None
        for date_format in (
            "%b %d, %Y", "%B %d, %Y", "%b %Y", "%B %Y",
            "%Y-%m-%d", "%d %b %Y", "%d %B %Y",
        ):
            try:
                parsed_date = datetime.strptime(raw_date, date_format).replace(
                    tzinfo=timezone.utc
                )
                break
            except ValueError:
                continue

        if parsed_date is not None:
            age_days = (datetime.now(timezone.utc) - parsed_date).days
            return age_days > 365

        # Relative dates such as "2 days ago" are current search-provider
        # metadata; unrecognized absolute dates are not safe to treat as recent.
        if re.search(r"\b(?:\d+\s+)?(?:hours?|days?|weeks?|months?)\s+ago\b", raw_date, re.I):
            return False
        return True

    @staticmethod
    def _claim_status_matches_source(statement: str, source: ResearchSource) -> bool:
        """Preserve future commitments and do not invent signed agreements."""
        claim = ResearchService._normalize_statement(statement).lower()
        evidence = ResearchService._normalize_statement(source.snippet).lower()
        future_patterns = (
            r"\bwill\b", r"\bplans? to\b", r"\bexpected to\b",
            r"\bset to\b", r"\bintends? to\b", r"\baims? to\b",
        )
        completion_patterns = (
            r"\bbecame\b", r"\bhas become\b", r"\bdeployed\b",
            r"\blaunched\b", r"\bcompleted\b", r"\bintroduced\b",
            r"\bexpanded\b", r"\bentered\b", r"\bsigned\b",
            r"\bagreed\b", r"\bsecured\b",
        )
        source_is_future = any(re.search(pattern, evidence) for pattern in future_patterns)
        claim_is_completed = any(re.search(pattern, claim) for pattern in completion_patterns)
        if source_is_future and claim_is_completed:
            return False
        # A future commitment must remain future/intent language in the report.
        if source_is_future and not any(
            re.search(pattern, claim) for pattern in future_patterns
        ):
            return False
        return True

    @staticmethod
    def _is_material_strategic_signal(
        statement: str,
        source: ResearchSource,
    ) -> bool:
        """Prefer concrete external developments over generic internal commentary."""
        text = ResearchService._normalize_statement(
            f"{statement} {source.snippet}"
        ).lower()

        internal_commentary = (
            "microsoft digital",
            "it organization",
            "framework to measure",
            "measure the business value",
            "internal framework",
            "inside track",
            "our employees",
            "employee productivity",
        )
        if any(phrase in text for phrase in internal_commentary):
            return False

        material_signal_patterns = (
            r"\bpartnership\b", r"\bpartners? with\b",
            r"\bcollaborat(?:e|es|ed|ion)\b",
            r"\blaunch(?:es|ed|ing)?\b", r"\bintroduc(?:e|es|ed|ing)\b",
            r"\breleas(?:e|es|ed|ing)\b", r"\bproduct\b",
            r"\binvest(?:s|ed|ing|ment|ments)?\b",
            r"\bdatacent(?:er|re)s?\b", r"\bdata centers?\b",
            r"\binfrastructure\b", r"\bexpand(?:s|ed|ing)?\b",
            r"\bdeploy(?:s|ed|ment|ing)?\b", r"\bagreement\b",
            r"\bavailable\b", r"\bavailability\b",
            r"\bcommit(?:s|ted|ment|ments)?\b",
        )
        return any(re.search(pattern, text) for pattern in material_signal_patterns)

    @staticmethod
    def _is_current_official_leadership_source(source: ResearchSource) -> bool:
        """Recognize Microsoft's live leadership directory as current role evidence."""
        from urllib.parse import urlsplit

        hostname = (urlsplit(source.url).hostname or "").lower()
        official_domain = hostname == "microsoft.com" or hostname.endswith(".microsoft.com")
        title = ResearchService._normalize_statement(source.title).lower()
        leadership_page = any(term in title for term in ("leadership", "executive officers"))
        return official_domain and leadership_page

    @staticmethod
    def _is_valuation_commentary(statement: str, source: ResearchSource) -> bool:
        """Exclude stock-market multiples from operational financial news triggers."""
        text = f"{statement} {source.snippet}".lower()
        market_commentary_phrases = (
            "times earnings",
            "price-to-earnings",
            "price to earnings",
            "p/e ratio",
            "shares were trading",
            "stock was trading",
            "trading at approximately",
            "all-time high",
            "record high",
            "share price",
            "stock price",
            "stock rise",
            "stock rally",
            "shares rose",
            "shares climbed",
            "shares gained",
            "market capitalization",
            "market cap",
        )
        return any(phrase in text for phrase in market_commentary_phrases)

    @staticmethod
    def _filter_synthesis(
        synthesis: ResearchSynthesis,
        sources: list[ResearchSource],
    ) -> ResearchSynthesis:
        """Drop claims whose cited snippets fail conservative evidence checks."""
        source_by_id = {
            source.source_id: source
            for source in sources
            if source.source_id
        }
        filtered_sections = {}
        removed_claims = 0

        for section_name, _ in SECTION_TITLES:
            accepted = []
            seen_statements = set()
            for claim in getattr(synthesis, section_name):
                supporting_sources = []
                for source_id in claim.source_ids:
                    source = source_by_id.get(source_id)
                    if source is None:
                        continue
                    allowed_categories = SECTION_SOURCE_CATEGORIES.get(section_name)
                    if allowed_categories and source.category not in allowed_categories:
                        continue
                    if not ResearchService._claim_source_supports(claim.statement, source):
                        continue
                    if (
                        section_name == "financial_news_triggers"
                        and not ResearchService._claim_reporting_period_is_supported(
                            claim.statement, source
                        )
                    ):
                        continue
                    if (
                        section_name == "financial_news_triggers"
                        and ResearchService._is_valuation_commentary(claim.statement, source)
                    ):
                        continue
                    if (
                        section_name in {"financial_news_triggers", "strategic_shifts"}
                        and ResearchService._is_stale_publication(source)
                    ):
                        continue
                    if (
                        section_name == "strategic_shifts"
                        and not ResearchService._claim_status_matches_source(
                            claim.statement, source
                        )
                    ):
                        continue
                    if (
                        section_name == "strategic_shifts"
                        and not ResearchService._is_material_strategic_signal(
                            claim.statement, source
                        )
                    ):
                        continue
                    if (
                        section_name == "strategic_shifts"
                        and ResearchService._is_stale_acquisition_claim(claim.statement, source)
                    ):
                        continue
                    if section_name == "personalization_hooks":
                        if not (
                            set(re.findall(r"[a-z]+", claim.statement.lower()))
                            & LEADERSHIP_TERMS
                        ):
                            continue
                        if (
                            not source.published_at
                            and not ResearchService._is_current_official_leadership_source(source)
                        ):
                            continue
                    supporting_sources.append(source_id)

                normalized_statement = ResearchService._normalize_statement(
                    claim.statement
                ).casefold()
                if not supporting_sources or normalized_statement in seen_statements:
                    removed_claims += 1
                    continue

                seen_statements.add(normalized_statement)
                accepted.append(
                    claim.model_copy(update={"source_ids": supporting_sources})
                )
            filtered_sections[section_name] = accepted

        # Build the summary only from claims that survived section-specific
        # evidence checks. Never allow the model to reintroduce rejected claims.
        summary_claims = []
        summary_seen = set()
        for section_name in (
            "financial_news_triggers",
            "strategic_shifts",
            "personalization_hooks",
        ):
            for claim in filtered_sections[section_name]:
                normalized = ResearchService._normalize_statement(
                    claim.statement
                ).casefold()
                if normalized in summary_seen:
                    continue
                summary_seen.add(normalized)
                summary_claims.append(claim)
                if len(summary_claims) == 5:
                    break
            if len(summary_claims) == 5:
                break
        filtered_sections["concise_summary"] = summary_claims

        if removed_claims:
            logger.info(
                "Filtered %s research claims that did not meet evidence checks",
                removed_claims,
            )
        return ResearchSynthesis.model_validate(filtered_sections)

    @staticmethod
    def _normalize_statement(value: str) -> str:
        """Repair common UTF-8-as-Latin-1 mojibake and normalize report typography."""
        import unicodedata

        text = unicodedata.normalize("NFC", value)

        # Recover UTF-8 bytes that were incorrectly decoded as Latin-1.
        # Repeat to handle text that passed through this mistake more than once.
        mojibake_markers = ("â", "Ã", "Â", "ð")
        for _ in range(2):
            if not any(marker in text for marker in mojibake_markers):
                break
            try:
                repaired = text.encode("latin-1").decode("utf-8")
            except (UnicodeEncodeError, UnicodeDecodeError):
                break
            if repaired == text:
                break
            text = repaired

        # Some providers/terminal paths drop the continuation bytes after
        # the common UTF-8 en-dash marker, leaving strings such as "Fiveâyear".
        text = re.sub(r"â(?=[A-Za-z0-9])", "-", text)

        replacements = {
            "\u00a0": " ",
            "\u202f": " ",
            "\u2007": " ",
            "\u2011": "-",
            "\u2010": "-",
            "\u2012": "-",
            "\u2013": "-",
            "\u2014": "-",
            "\u2018": "'",
            "\u2019": "'",
            "\u201c": '"',
            "\u201d": '"',
            "\u2026": "...",
        }
        text = "".join(replacements.get(char, char) for char in text)

        # Remove stray C0/C1 control characters, preserving ordinary whitespace.
        text = "".join(
            char
            for char in text
            if char in "\n\t" or unicodedata.category(char) not in {"Cc", "Cf"}
        )
        return text.strip()

    @staticmethod
    def _render_synthesis(synthesis: ResearchSynthesis) -> str:
        """Render normalized Markdown and stable citation markers."""
        sections = []
        for field_name, title in SECTION_TITLES:
            claims = getattr(synthesis, field_name)
            if claims:
                body = "\n".join(
                    "- " + re.sub(
                        r"\s*[\[(]S\d+[\])]",
                        "",
                        ResearchService._normalize_statement(claim.statement),
                    ).rstrip() + " " +
                    "".join(f"[{source_id}]" for source_id in claim.source_ids)
                    for claim in claims
                )
            else:
                body = "Insufficient evidence in the retrieved snippets."
            sections.append(f"### {title}\n{body}")
        return "\n\n".join(sections)

    async def _search_google(
        self,
        client: httpx.AsyncClient,
        category: str,
        query: str,
    ) -> ResearchQueryResult:
        headers = {
            "X-API-KEY": settings.SERPER_API_KEY,
            "Content-Type": "application/json",
        }
        payload = {"q": query, "num": 5}
        max_attempts = settings.RESEARCH_MAX_RETRIES + 1

        for attempt in range(max_attempts):
            try:
                response = await client.post(
                    self.serper_url,
                    headers=headers,
                    json=payload,
                )
                response.raise_for_status()
                data = response.json()
                sources = self._parse_sources(category, data)
                return ResearchQueryResult(
                    category=category,
                    query=query,
                    sources=sources,
                    error=None if sources else "Search returned no usable organic results.",
                )
            except httpx.HTTPStatusError as exc:
                status = exc.response.status_code
                if status not in RETRYABLE_STATUS_CODES or attempt == max_attempts - 1:
                    logger.warning(
                        "Research search failed for category=%s status=%s",
                        category,
                        status,
                    )
                    return ResearchQueryResult(
                        category=category,
                        query=query,
                        error=f"Search provider returned HTTP {status}.",
                    )
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                if attempt == max_attempts - 1:
                    logger.warning(
                        "Research search transport failure for category=%s: %s",
                        category,
                        exc,
                    )
                    return ResearchQueryResult(
                        category=category,
                        query=query,
                        error="Search provider request failed after retries.",
                    )
            except (ValueError, TypeError) as exc:
                logger.warning(
                    "Invalid search response for category=%s: %s",
                    category,
                    exc,
                )
                return ResearchQueryResult(
                    category=category,
                    query=query,
                    error="Search provider returned an invalid response.",
                )

            delay = settings.RESEARCH_RETRY_BASE_DELAY * (2 ** attempt)
            await asyncio.sleep(delay)

        return ResearchQueryResult(
            category=category,
            query=query,
            error="Search provider request failed.",
        )

    async def _synthesize_strategic_fallback(
        self,
        company_name: str,
        industry: str,
        sources: list[ResearchSource],
    ) -> list:
        """Run a focused second pass when the broad synthesis omits strategy evidence."""
        strategy_sources = [
            source for source in sources if source.category == "strategy"
        ]
        if not strategy_sources:
            return []

        evidence = [source.model_dump(mode="json") for source in strategy_sources]
        prompt = f"""
You are performing a focused evidence audit for the strategic-shifts section
of a company research report.

Company: {company_name}
Industry: {industry}

Review EVERY supplied strategy source. Do not summarize the company generally.
Extract each distinct, recent, material external development that is directly
stated in a snippet: partnerships, major agreements, product launches,
deployments, infrastructure investments, or geographic/market expansion.
Do not omit a development merely because it appears in a secondary source.
Exclude generic commentary, internal process/frameworks, old acquisition
history, and developments that are only speculative.

For every claim:
- State the named parties and material amount/duration when present.
- Preserve exact event status and tense. "Will adopt" is not "adopted";
  "pledged" is not "spent"; "expanded a partnership" is not "completed a rollout".
- Cite only source IDs whose snippets directly support the complete statement.
- Do not infer an agreement was signed unless the snippet says it was signed.
- Return an empty array only if none of the supplied snippets support a material
  external development.

Return only valid JSON in this exact shape:
{{
  "strategic_shifts": [
    {{"statement": "One directly supported development.", "source_ids": ["S01"]}}
  ]
}}
Use source IDs exactly as supplied. Do not include markdown or citation markers.

STRATEGY EVIDENCE:
{json.dumps(evidence, ensure_ascii=True, indent=2)}
"""
        try:
            response = await self.client.chat.completions.create(
                model=settings.MODEL_NAME,
                messages=[{"role": "user", "content": prompt}],
                temperature=0,
                response_format={"type": "json_object"},
            )
            content = response.choices[0].message.content
            if not content or not content.strip():
                logger.warning(
                    "Focused strategy synthesis returned empty output for company=%s",
                    company_name,
                )
                return []
            focused = self._parse_synthesis(content, strategy_sources)
            filtered = self._filter_synthesis(focused, strategy_sources)
            logger.info(
                "Focused strategy pass company=%s candidates=%s accepted=%s",
                company_name,
                sum(len(getattr(focused, name)) for name in (
                    "financial_news_triggers", "strategic_shifts",
                    "personalization_hooks", "concise_summary",
                )),
                len(filtered.strategic_shifts),
            )
            return filtered.strategic_shifts
        except ResearchGenerationError:
            logger.warning(
                "Focused strategy synthesis failed validation for company=%s",
                company_name,
                exc_info=True,
            )
            return []
        except Exception:
            logger.exception(
                "Focused strategy synthesis failed for company=%s",
                company_name,
            )
            return []

    async def _synthesize(
        self,
        company_name: str,
        industry: str,
        sources: list[ResearchSource],
    ) -> str:
        evidence = [source.model_dump(mode="json") for source in sources]
        prompt = f"""
You are an evidence-led company research analyst. Extract only concise factual
claims that are directly supported by the supplied search-result snippets.

Research target: {company_name}
Industry: {industry}

STRICT EVIDENCE RULES:
1. Use only the supplied records. Do not use prior knowledge or fill gaps.
2. Every claim MUST include one or more exact source_ids copied from the records.
3. A source supports a claim only when its snippet directly states the fact.
   A title alone is insufficient. Do not infer missing details.
4. Do not combine unrelated snippets. Do not infer causation, intent, opportunity,
   current status, or future outcomes.
5. Preserve dates, currency, units, and reporting periods exactly. Distinguish
   fiscal/calendar years, quarters, forecasts, estimates, and actual results.
   Every financial performance metric MUST name an explicit quarter or year
   (for example, Q1 FY2027, fiscal year 2026, or calendar year 2026), and that
   exact period must appear in the same snippet clause as the metric. Reject
   vague phrases such as "latest quarter", "the quarter", or "year over year"
   when the reporting period is not identified. A search-result title may
   identify an FY/Q4 earnings release while its snippet reports full-year
   figures. Never infer metric scope from a title, publication date, or release
   label alone.
6. Financial triggers must be recent company performance, material news, or
   operating developments. Exclude share-price multiples and generic valuation
   commentary unless directly material to a recent company event.
7. Strategic shifts must be recent, material company developments.
   Require a dated source published within the last 365 days; omit undated or
   older strategic announcements rather than presenting them as current.
   Prioritize externally verifiable partnerships, product launches, deployments,
   infrastructure investments, major agreements, and geographic or market
   expansion. Inspect every strategy record before deciding the section is empty.
   When a recent snippet explicitly reports a material partnership, investment,
   deployment, launch, or expansion, include a concise claim preserving its
   amount, duration, parties, and event status when those details are present.
   Do not omit a directly stated material development merely because it is
   described in a secondary source. Exclude generic thought leadership, internal productivity/process
   commentary, and internal frameworks that do not describe a material external
   development. Exclude acquisition-history lists and completed deals announced
   before the previous calendar year; do not present historical events as current
   strategy. Preserve the source's exact event status and tense: "will deploy"
   is not "deployed", "plans to" is not "launched", and an announced intention
   is not a completed outcome.
8. Financial claims must come from a dated source published within the last
   365 days. Do not use undated financial snippets. If a source does not state
   the reporting period for a metric, omit the metric rather than guessing.
9. Personalization hooks are limited to current named executives and their roles,
   or recent company-specific initiatives directly useful in a business discussion.
   Exclude generic leadership rosters, unrelated incidents, and unsupported
   interpretations of outages or internal slogans.
10. Do not make comparative claims unless the supplied snippet explicitly supports
    the comparison and identifies the benchmark.
11. If evidence is insufficient for a section, return an empty array for it.
12. The concise_summary must contain only a few of the strongest, non-duplicative
    claims already supported by their cited source records.

OUTPUT CONTRACT:
Return one valid JSON object and nothing else, with exactly these four array fields:
{{
  "financial_news_triggers": [
    {{"statement": "A single factual claim.", "source_ids": ["S01"]}}
  ],
  "strategic_shifts": [],
  "personalization_hooks": [],
  "concise_summary": []
}}
Use the exact field names and structure. Each statement should be plain text,
one claim only, with no Markdown bullets or citation markers. source_ids must
be an array of exact IDs present in the records. Never invent an ID.
Use plain ASCII punctuation in statements. Do not include URLs.

EVIDENCE RECORDS:
{json.dumps(evidence, ensure_ascii=True, indent=2)}
"""
        try:
            response = await self.client.chat.completions.create(
                model=settings.MODEL_NAME,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.1,
                response_format={"type": "json_object"},
            )
            content = response.choices[0].message.content
            if not content or not content.strip():
                raise ResearchGenerationError("The language model returned an empty response.")
            synthesis = self._parse_synthesis(content, sources)
            filtered_synthesis = self._filter_synthesis(synthesis, sources)

            # Broad prompts can under-select a material item among many records.
            # If that section is empty, make one targeted pass over strategy
            # evidence instead of weakening the claim validator.
            if not filtered_synthesis.strategic_shifts:
                focused_claims = await self._synthesize_strategic_fallback(
                    company_name,
                    industry,
                    sources,
                )
                if focused_claims:
                    filtered_synthesis = filtered_synthesis.model_copy(
                        update={"strategic_shifts": focused_claims}
                    )
                    filtered_synthesis = self._filter_synthesis(
                        filtered_synthesis,
                        sources,
                    )

            logger.info(
                "Research synthesis company=%s generated_claims=%s accepted_claims=%s",
                company_name,
                sum(len(getattr(synthesis, name)) for name, _ in SECTION_TITLES),
                sum(len(getattr(filtered_synthesis, name)) for name, _ in SECTION_TITLES),
            )
            return self._render_synthesis(filtered_synthesis)
        except ResearchGenerationError:
            raise
        except Exception as exc:
            logger.exception("Research synthesis failed for company=%s", company_name)
            raise ResearchGenerationError("Unable to synthesize the collected evidence.") from exc

    async def perform_company_research(
        self,
        company_name: str,
        industry: str,
    ) -> CompanyResearchResult:
        queries = {
            "financials": f"{company_name} financial news funding revenue growth",
            "strategy": (
                f'"{company_name}" (partnership OR launch OR product OR AI initiative '
                f'OR expansion OR strategic investment) after:2025-01-01 '
                f'-acquisition-history -merger-timeline'
            ),
            "leadership": f"{company_name} leadership team recent news announcements",
        }

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            query_results = await asyncio.gather(
                *(
                    self._search_google(client, category, query)
                    for category, query in queries.items()
                )
            )

        sources = [
            source
            for query_result in query_results
            for source in query_result.sources
        ]
        if not sources:
            errors = "; ".join(
                result.error or "No results"
                for result in query_results
            )
            raise ResearchUnavailableError(
                f"No web evidence was retrieved. Search errors: {errors}"
            )

        for index, source in enumerate(sources, start=1):
            source.source_id = f"S{index:02d}"

        summary = await self._synthesize(company_name, industry, sources)
        return CompanyResearchResult(
            summary=summary,
            sources=sources,
            query_results=query_results,
        )
