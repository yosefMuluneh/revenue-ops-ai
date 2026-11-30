from datetime import datetime, timezone
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock

from app.schemas.research import ResearchQueryResult, ResearchSource
from app.services.researcher import (
    ResearchService,
    ResearchUnavailableError,
)


class ResearchServiceTests(IsolatedAsyncioTestCase):
    def test_parse_sources_preserves_title_url_snippet_and_date(self):
        sources = ResearchService._parse_sources(
            "financials",
            {
                "organic": [
                    {
                        "title": "Company raises funding",
                        "link": "https://example.com/funding",
                        "snippet": "The company announced a funding round.",
                        "date": "Nov 20, 2026",
                    },
                    {"title": "Incomplete result", "link": "https://example.com"},
                ]
            },
        )

        self.assertEqual(len(sources), 1)
        self.assertEqual(sources[0].title, "Company raises funding")
        self.assertEqual(sources[0].url, "https://example.com/funding")
        self.assertEqual(
            sources[0].snippet,
            "The company announced a funding round.",
        )
        self.assertEqual(sources[0].published_at, "Nov 20, 2026")
        self.assertIsNotNone(sources[0].retrieved_at.tzinfo)

    async def test_partial_search_results_are_synthesized_and_preserved(self):
        service = ResearchService()
        source = ResearchSource(
            category="financials",
            title="Funding announcement",
            url="https://example.com/news",
            snippet="A funding announcement was published.",
            published_at="Nov 20, 2026",
            retrieved_at=datetime.now(timezone.utc),
        )
        service._search_google = AsyncMock(
            side_effect=[
                ResearchQueryResult(
                    category="financials",
                    query="company funding",
                    sources=[source],
                ),
                ResearchQueryResult(
                    category="strategy",
                    query="company strategy",
                    error="Search provider request failed after retries.",
                ),
                ResearchQueryResult(
                    category="leadership",
                    query="company leadership",
                    sources=[],
                    error="Search returned no usable organic results.",
                ),
            ]
        )
        service._synthesize = AsyncMock(return_value="Evidence-based summary")

        result = await service.perform_company_research("Example Co", "Software")

        self.assertEqual(result.summary, "Evidence-based summary")
        self.assertEqual(len(result.sources), 1)
        self.assertEqual(result.sources[0].url, "https://example.com/news")
        self.assertEqual(result.sources[0].source_id, "S01")
        service._synthesize.assert_awaited_once()

    async def test_all_searches_failing_does_not_call_llm(self):
        service = ResearchService()
        service._search_google = AsyncMock(
            side_effect=[
                ResearchQueryResult(
                    category=category,
                    query=f"Example Co {category}",
                    sources=[],
                    error="Search provider request failed.",
                )
                for category in ("financials", "strategy", "leadership")
            ]
        )
        service._synthesize = AsyncMock()

        with self.assertRaises(ResearchUnavailableError):
            await service.perform_company_research("Example Co", "Software")

        service._synthesize.assert_not_awaited()
