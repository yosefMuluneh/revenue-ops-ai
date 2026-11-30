from datetime import datetime, timezone
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock

from app.schemas.research import (
    ResearchClaim,
    ResearchQueryResult,
    ResearchSource,
    ResearchSynthesis,
)
from app.services.researcher import (
    ResearchGenerationError,
    ResearchService,
    ResearchUnavailableError,
)


def make_source(source_id="S01"):
    return ResearchSource(
        source_id=source_id,
        category="financials",
        title="Funding announcement",
        url="https://example.com/news",
        snippet="Example Co announced a funding round of $10 million.",
        published_at="Nov 20, 2026",
        retrieved_at=datetime.now(timezone.utc),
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
        self.assertEqual(sources[0].snippet, "The company announced a funding round.")
        self.assertEqual(sources[0].published_at, "Nov 20, 2026")
        self.assertIsNotNone(sources[0].retrieved_at.tzinfo)

    def test_structured_synthesis_renders_ascii_citations_deterministically(self):
        synthesis = ResearchSynthesis(
            financial_news_triggers=[
                ResearchClaim(
                    statement="Example Co announced a $10 million funding round.",
                    source_ids=["S01"],
                )
            ]
        )
        rendered = ResearchService._render_synthesis(synthesis)

        self.assertIn(
            "- Example Co announced a $10 million funding round. [S01]",
            rendered,
        )
        self.assertEqual(rendered.count("[S01]"), 1)
        self.assertIn("### Concise Summary", rendered)
        self.assertNotIn("ã", rendered)

    def test_statement_normalization_repairs_mojibake_and_typography(self):
        normalized = ResearchService._normalize_statement(
            "Revenue was $10â\\u0080¯billion; the 24â\\u0080\\u0091hour outage "
            "affected cafÃ© operations."
        )

        self.assertEqual(
            normalized,
            "Revenue was $10 billion; the 24-hour outage affected café operations.",
        )
        self.assertTrue(normalized.isprintable())

    def test_renderer_normalizes_model_text_before_returning_report(self):
        synthesis = ResearchSynthesis(
            financial_news_triggers=[
                ResearchClaim(
                    statement="Revenue was $10â\\u0080¯billion.",
                    source_ids=["S01"],
                )
            ]
        )

        rendered = ResearchService._render_synthesis(synthesis)

        self.assertIn("- Revenue was $10 billion. [S01]", rendered)
        self.assertNotIn("â", rendered)
        self.assertNotIn("\\u0080", rendered)

    def test_structured_synthesis_rejects_unknown_source_ids(self):
        content = (
            '{"financial_news_triggers": ['
            '{"statement": "Unsupported claim.", "source_ids": ["S99"]}]}'
        )
        with self.assertRaises(ResearchGenerationError):
            ResearchService._parse_synthesis(content, [make_source()])

    def test_structured_synthesis_rejects_malformed_json(self):
        with self.assertRaises(ResearchGenerationError):
            ResearchService._parse_synthesis("{not valid json", [make_source()])

    def test_structured_synthesis_rejects_claims_without_sources(self):
        content = (
            '{"financial_news_triggers": ['
            '{"statement": "Claim without evidence.", "source_ids": []}]}'
        )
        with self.assertRaises(ResearchGenerationError):
            ResearchService._parse_synthesis(content, [make_source()])

    async def test_partial_search_results_are_synthesized_and_preserved(self):
        service = ResearchService()
        source = make_source()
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
