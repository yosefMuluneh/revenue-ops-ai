import asyncio
import json
import logging
from datetime import datetime, timezone

import httpx
from openai import AsyncOpenAI

from app.core.config import settings
from app.schemas.research import (
    CompanyResearchResult,
    ResearchQueryResult,
    ResearchSource,
)

logger = logging.getLogger(__name__)

RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}


class ResearchUnavailableError(Exception):
    """Raised when every web-search query fails to return usable evidence."""


class ResearchGenerationError(Exception):
    """Raised when evidence exists but the LLM cannot synthesize it."""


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
        evidence = [
            source.model_dump(mode="json")
            for source in sources
        ]
        prompt = f"""
You are an evidence-led company research analyst.

Research target: {company_name}
Industry: {industry}

Use only the supplied web evidence. Do not use prior knowledge to fill gaps.
If the evidence does not establish a fact, explicitly say that it was not found.
Do not invent financial figures, dates, leadership changes, or company events.
Keep source URLs available in the evidence records returned separately by the API.

EVIDENCE:
{json.dumps(evidence, ensure_ascii=False, indent=2)}

Prepare a concise dossier with these sections:
### Financial & News Triggers
### Strategic Shifts
### Personalization Hooks
### Concise Summary
"""
        try:
            response = await self.client.chat.completions.create(
                model=settings.MODEL_NAME,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.2,
            )
            summary = response.choices[0].message.content
            if not summary or not summary.strip():
                raise ResearchGenerationError("The language model returned an empty summary.")
            return summary.strip()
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

        summary = await self._synthesize(company_name, industry, sources)
        return CompanyResearchResult(
            summary=summary,
            sources=sources,
            query_results=query_results,
        )
