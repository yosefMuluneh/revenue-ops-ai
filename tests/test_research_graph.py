import unittest
from datetime import datetime, timezone

from app.schemas.research import ResearchQueryResult, ResearchSource
from app.services.research_graph import (
    MAX_RESEARCH_ITERATIONS,
    build_research_queries,
    run_company_research,
)


class FakeResearchService:
    timeout = 1.0

    def __init__(self):
        self.search_calls = []
        self.synthesized_sources = []

    @staticmethod
    def _is_stale_publication(source):
        return False

    async def _search_google(self, client, category, query):
        self.search_calls.append((category, query))
        source = ResearchSource(
            category=category,
            title=f"{category} source",
            url=f"https://example.com/{category}/{len(self.search_calls)}",
            snippet=f"Evidence for {category} from a test source.",
            published_at="Nov 30, 2026",
            retrieved_at=datetime.now(timezone.utc),
        )
        return ResearchQueryResult(
            category=category,
            query=query,
            sources=[source],
        )

    async def _synthesize(self, company_name, industry, sources):
        self.synthesized_sources = sources
        return "validated research summary"


class ResearchGraphPlanningTests(unittest.TestCase):
    def test_initial_plan_covers_all_research_categories(self):
        planned = build_research_queries("Example Corp", iteration=0)

        self.assertEqual(
            [category for category, _ in planned],
            ["financials", "strategy", "leadership"],
        )
        self.assertIn("financial news", planned[0][1])
        self.assertIn("partnership", planned[1][1])
        self.assertIn("leadership team", planned[2][1])

    def test_followup_plan_only_includes_requested_gaps(self):
        planned = build_research_queries(
            "Example Corp",
            iteration=1,
            categories=["strategy"],
        )

        self.assertEqual(len(planned), 1)
        self.assertEqual(planned[0][0], "strategy")
        self.assertIn("strategic agreement", planned[0][1])

    def test_iteration_limit_is_bounded(self):
        self.assertEqual(MAX_RESEARCH_ITERATIONS, 2)


class ResearchGraphExecutionTests(unittest.IsolatedAsyncioTestCase):
    async def test_graph_runs_targeted_followup_and_synthesizes_once(self):
        service = FakeResearchService()

        result = await run_company_research(
            service,
            company_name="Example Corp",
            industry="Software",
        )

        # One initial query and one targeted follow-up for each category.
        self.assertEqual(len(service.search_calls), 6)
        self.assertEqual(len(result.query_results), 6)
        self.assertEqual(len(result.sources), 6)
        self.assertEqual(result.summary, "validated research summary")
        self.assertEqual(
            [source.source_id for source in result.sources],
            [f"S{index:02d}" for index in range(1, 7)],
        )
        self.assertEqual(len(service.synthesized_sources), 6)


if __name__ == "__main__":
    unittest.main()
