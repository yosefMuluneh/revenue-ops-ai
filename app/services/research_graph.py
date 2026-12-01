import asyncio
import logging
from datetime import datetime
from typing import TypedDict

import httpx
from langgraph.graph import END, START, StateGraph

from app.schemas.research import (
    CompanyResearchResult,
    ResearchQueryResult,
    ResearchSource,
)

logger = logging.getLogger(__name__)

MAX_RESEARCH_ITERATIONS = 2
MIN_SOURCES_PER_CATEGORY = 2
CATEGORIES = ("financials", "strategy", "leadership")


class ResearchGraphState(TypedDict):
    company_name: str
    industry: str
    iteration: int
    planned_queries: list[tuple[str, str]]
    query_results: list[ResearchQueryResult]
    sources: list[ResearchSource]
    categories_needing_evidence: list[str]
    summary: str


def build_research_queries(
    company_name: str,
    iteration: int,
    categories: list[str] | tuple[str, ...] = CATEGORIES,
) -> list[tuple[str, str]]:
    """Build constrained search plans; the second pass targets evidence gaps."""
    year = datetime.now().year
    queries = {
        "financials": (
            f"{company_name} financial news funding revenue growth"
            if iteration == 0
            else f"{company_name} latest quarterly earnings revenue operating results {year}"
        ),
        "strategy": (
            f'"{company_name}" (partnership OR launch OR product OR AI initiative '
            f'OR expansion OR strategic investment) after:{year - 1}-01-01 '
            f'-acquisition-history -merger-timeline'
            if iteration == 0
            else f'"{company_name}" {year} partnership product launch deployment '
            f'investment expansion strategic agreement'
        ),
        "leadership": (
            f"{company_name} leadership team recent news announcements"
            if iteration == 0
            else f"{company_name} executive appointment CEO CFO leadership changes {year}"
        ),
    }
    return [(category, queries[category]) for category in categories if category in queries]


def categories_with_insufficient_evidence(
    sources: list[ResearchSource],
    service,
) -> list[str]:
    """Return categories that need another search pass, using unique usable URLs."""
    missing = []
    for category in CATEGORIES:
        category_sources = {
            source.url: source
            for source in sources
            if source.category == category
            and (
                category == "leadership"
                or not service._is_stale_publication(source)
            )
        }
        if len(category_sources) < MIN_SOURCES_PER_CATEGORY:
            missing.append(category)
    return missing


def build_research_graph(service):
    """Create a bounded LangGraph workflow around the existing research service."""

    async def plan_research(state: ResearchGraphState) -> dict:
        categories = (
            list(CATEGORIES)
            if state["iteration"] == 0
            else state["categories_needing_evidence"]
        )
        planned = build_research_queries(
            state["company_name"],
            state["iteration"],
            categories,
        )
        logger.info(
            "Research planner company=%s iteration=%s categories=%s",
            state["company_name"],
            state["iteration"] + 1,
            [category for category, _ in planned],
        )
        return {"planned_queries": planned}

    async def execute_searches(state: ResearchGraphState) -> dict:
        if not state["planned_queries"]:
            return {"iteration": state["iteration"] + 1}

        async with httpx.AsyncClient(timeout=service.timeout) as client:
            outcomes = await asyncio.gather(
                *(
                    service._search_google(client, category, query)
                    for category, query in state["planned_queries"]
                ),
                return_exceptions=True,
            )

        results = []
        for (category, query), outcome in zip(state["planned_queries"], outcomes):
            if isinstance(outcome, Exception):
                logger.warning(
                    "Research graph search failed category=%s: %s",
                    category,
                    outcome,
                )
                results.append(
                    ResearchQueryResult(
                        category=category,
                        query=query,
                        error="Search execution failed unexpectedly.",
                    )
                )
            else:
                results.append(outcome)

        combined_results = state["query_results"] + results
        # Keep one source record per category/URL across iterative search passes.
        unique_sources: dict[tuple[str, str], ResearchSource] = {}
        for result in combined_results:
            for source in result.sources:
                unique_sources.setdefault((source.category, source.url), source)

        return {
            "iteration": state["iteration"] + 1,
            "query_results": combined_results,
            "sources": list(unique_sources.values()),
        }

    async def assess_evidence(state: ResearchGraphState) -> dict:
        missing = categories_with_insufficient_evidence(state["sources"], service)
        logger.info(
            "Research evidence assessment company=%s sources=%s missing_categories=%s",
            state["company_name"],
            len(state["sources"]),
            missing,
        )
        return {"categories_needing_evidence": missing}

    def route_after_assessment(state: ResearchGraphState) -> str:
        if (
            state["categories_needing_evidence"]
            and state["iteration"] < MAX_RESEARCH_ITERATIONS
        ):
            return "plan_research"
        return "synthesize"

    async def synthesize(state: ResearchGraphState) -> dict:
        sources = state["sources"]
        if not sources:
            errors = "; ".join(
                result.error or "No usable results"
                for result in state["query_results"]
            )
            from app.services.researcher import ResearchUnavailableError

            raise ResearchUnavailableError(
                f"No web evidence was retrieved. Search errors: {errors}"
            )

        for index, source in enumerate(sources, start=1):
            source.source_id = f"S{index:02d}"

        summary = await service._synthesize(
            state["company_name"],
            state["industry"],
            sources,
        )
        return {"sources": sources, "summary": summary}

    workflow = StateGraph(ResearchGraphState)
    workflow.add_node("plan_research", plan_research)
    workflow.add_node("execute_searches", execute_searches)
    workflow.add_node("assess_evidence", assess_evidence)
    workflow.add_node("synthesize", synthesize)

    workflow.add_edge(START, "plan_research")
    workflow.add_edge("plan_research", "execute_searches")
    workflow.add_edge("execute_searches", "assess_evidence")
    workflow.add_conditional_edges(
        "assess_evidence",
        route_after_assessment,
        {
            "plan_research": "plan_research",
            "synthesize": "synthesize",
        },
    )
    workflow.add_edge("synthesize", END)
    return workflow.compile()


async def run_company_research(
    service,
    company_name: str,
    industry: str,
) -> CompanyResearchResult:
    """Execute the graph and adapt its state to the established API result model."""
    graph = build_research_graph(service)
    final_state = await graph.ainvoke(
        {
            "company_name": company_name,
            "industry": industry,
            "iteration": 0,
            "planned_queries": [],
            "query_results": [],
            "sources": [],
            "categories_needing_evidence": [],
            "summary": "",
        }
    )
    return CompanyResearchResult(
        summary=final_state["summary"],
        sources=final_state["sources"],
        query_results=final_state["query_results"],
    )
