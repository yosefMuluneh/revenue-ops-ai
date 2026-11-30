import asyncio
import json
import logging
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
                    title=title,
                    url=url,
                    snippet=snippet,
                    published_at=result.get("date") or result.get("datePublished"),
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
            if char in "\\n\\t" or unicodedata.category(char) not in {"Cc", "Cf"}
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
                    "- " + ResearchService._normalize_statement(claim.statement) + " " +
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
5. Preserve dates and reporting periods exactly. Distinguish fiscal/calendar years,
   quarters, forecasts, estimates, and actual reported results.
6. Keep historical events in historical context. Do not describe old acquisitions
   as current strategic shifts.
7. Do not make comparative claims unless the supplied snippet explicitly supports
   the comparison.
8. Personalization hooks must be directly evidenced and useful as conversation
   context. Do not turn facts into sales opportunities or recommendations.
9. If evidence is insufficient for a section, return an empty array for it.
10. The concise_summary must contain only a few of the strongest claims already
    supported by their cited source records.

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
            return self._render_synthesis(synthesis)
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
            "strategy": f"{company_name} {industry} new products mergers acquisitions expansion",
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
