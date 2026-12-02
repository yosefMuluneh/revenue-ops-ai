"""Production handler that connects the durable worker to the sales workflow graph.

The handler consumes only the immutable snapshot stored with the run. It does
not reload mutable lead data, persist drafts to the Lead row, or perform
external actions. The worker owns run-result persistence and lease handling.
"""
from typing import Any

from app.services.agent_generators import AgentGenerationService
from app.services.agent_validators import (
    validate_opportunities,
    validate_outreach_draft,
)
from app.services.agent_workflow import run_agent_workflow


def build_agent_run_handler(
    generation_service: AgentGenerationService | None = None,
):
    """Build the async worker callback with injectable generation adapters."""
    generator = generation_service or AgentGenerationService()

    async def validate_opportunity_candidates(
        candidates: list[dict[str, Any]],
        sources: list[dict[str, Any]],
    ) -> dict[str, Any]:
        return validate_opportunities(candidates, sources)

    async def validate_outreach(
        draft: dict[str, Any],
        accepted_opportunities: list[dict[str, Any]],
        sources: list[dict[str, Any]],
    ) -> dict[str, Any]:
        return validate_outreach_draft(draft, accepted_opportunities, sources)

    async def handle(run_context: dict[str, Any]) -> dict[str, Any]:
        return await run_agent_workflow(
            run_context,
            opportunity_generator=generator.generate_opportunities,
            opportunity_validator=validate_opportunity_candidates,
            outreach_generator=generator.generate_outreach,
            outreach_validator=validate_outreach,
        )

    return handle
