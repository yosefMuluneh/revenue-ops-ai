"""Bounded LangGraph orchestration for evidence-backed sales workflows.

LLM generation and deterministic validation are injected collaborators. This
keeps graph control flow testable and prevents model output from deciding
workflow transitions or invoking arbitrary tools.
"""
from collections.abc import Awaitable, Callable
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph


class AgentWorkflowError(Exception):
    """Base exception for sales workflow execution."""


class AgentWorkflowValidationError(AgentWorkflowError):
    """Raised when a generated artifact fails deterministic validation."""


class AgentWorkflowState(TypedDict):
    run_id: str
    lead_id: int
    attempt: int
    input_snapshot: dict[str, Any]
    lead: dict[str, Any]
    research_summary: str
    sources: list[dict[str, Any]]
    usable_source_ids: list[str]
    evidence_audit: dict[str, Any]
    candidate_opportunities: list[dict[str, Any]]
    accepted_opportunities: list[dict[str, Any]]
    rejected_opportunities: list[dict[str, Any]]
    outreach_draft: dict[str, Any] | None
    outreach_validation: dict[str, Any]
    insufficient_evidence: bool
    current_step: str
    result: dict[str, Any]


OpportunityGenerator = Callable[
    [dict[str, Any], list[dict[str, Any]]],
    Awaitable[list[dict[str, Any]]],
]
OpportunityValidator = Callable[
    [list[dict[str, Any]], list[dict[str, Any]]],
    Awaitable[dict[str, Any]],
]
OutreachGenerator = Callable[
    [dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]],
    Awaitable[dict[str, Any]],
]
OutreachValidator = Callable[
    [dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]],
    Awaitable[dict[str, Any]],
]


def _source_records(snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    records = snapshot.get("research_sources", snapshot.get("sources", []))
    if records is None:
        return []
    if not isinstance(records, list):
        raise AgentWorkflowError("Research sources must be a list.")
    return [record if isinstance(record, dict) else {} for record in records]


def _load_context(state: AgentWorkflowState) -> dict[str, Any]:
    snapshot = state["input_snapshot"]
    company = str(snapshot.get("company") or "").strip()
    industry = str(snapshot.get("industry") or "").strip()
    if not company or not industry:
        raise AgentWorkflowError("The run snapshot is missing lead context.")

    summary = snapshot.get("research_summary") or ""
    if not isinstance(summary, str):
        raise AgentWorkflowError("The research summary must be text.")

    sources = _source_records(snapshot)
    return {
        "lead": {"company": company, "industry": industry},
        "research_summary": summary,
        "sources": sources,
        "current_step": "load_context",
    }


def _audit_evidence(state: AgentWorkflowState) -> dict[str, Any]:
    usable_ids: list[str] = []
    seen: set[str] = set()
    malformed_count = 0
    for source in state["sources"]:
        source_id = source.get("source_id")
        required = ("title", "url", "snippet")
        if (
            not isinstance(source_id, str)
            or not source_id.strip()
            or source_id in seen
            or any(not isinstance(source.get(key), str) or not source[key].strip()
                   for key in required)
        ):
            malformed_count += 1
            continue
        seen.add(source_id)
        usable_ids.append(source_id)

    sufficient = bool(usable_ids) and bool(state["research_summary"].strip())
    return {
        "usable_source_ids": usable_ids,
        "evidence_audit": {
            "source_count": len(state["sources"]),
            "usable_source_count": len(usable_ids),
            "malformed_source_count": malformed_count,
            "sufficient_for_opportunity_analysis": sufficient,
        },
        "insufficient_evidence": not sufficient,
        "current_step": "audit_evidence",
    }


def _route_after_audit(state: AgentWorkflowState) -> str:
    return "sufficient" if not state["insufficient_evidence"] else "insufficient"


def _route_after_opportunity_validation(state: AgentWorkflowState) -> str:
    return "continue" if state["accepted_opportunities"] else "insufficient"


def build_agent_workflow(
    *,
    opportunity_generator: OpportunityGenerator,
    opportunity_validator: OpportunityValidator,
    outreach_generator: OutreachGenerator,
    outreach_validator: OutreachValidator,
):
    """Build a finite graph; all model and validation behavior is injected."""

    async def identify_opportunities(state: AgentWorkflowState) -> dict[str, Any]:
        candidates = await opportunity_generator(state["lead"], state["sources"])
        if not isinstance(candidates, list) or len(candidates) > 3:
            raise AgentWorkflowError("Opportunity generation exceeded its output limit.")
        if any(not isinstance(item, dict) for item in candidates):
            raise AgentWorkflowError("Opportunity output must contain objects.")
        return {
            "candidate_opportunities": candidates,
            "current_step": "identify_opportunities",
        }

    async def validate_opportunities(state: AgentWorkflowState) -> dict[str, Any]:
        validation = await opportunity_validator(
            state["candidate_opportunities"],
            state["sources"],
        )
        if not isinstance(validation, dict):
            raise AgentWorkflowError("Opportunity validator returned an invalid result.")
        accepted = validation.get("accepted", [])
        rejected = validation.get("rejected", [])
        if not isinstance(accepted, list) or not isinstance(rejected, list):
            raise AgentWorkflowError("Opportunity validation lists are malformed.")
        if any(not isinstance(item, dict) for item in accepted + rejected):
            raise AgentWorkflowError("Validated opportunities must be objects.")
        return {
            "accepted_opportunities": accepted,
            "rejected_opportunities": rejected,
            "current_step": "validate_opportunities",
        }

    async def generate_outreach(state: AgentWorkflowState) -> dict[str, Any]:
        draft = await outreach_generator(
            state["lead"],
            state["accepted_opportunities"],
            state["sources"],
        )
        if not isinstance(draft, dict):
            raise AgentWorkflowError("Outreach generator must return an object.")
        return {"outreach_draft": draft, "current_step": "generate_outreach"}

    async def validate_outreach(state: AgentWorkflowState) -> dict[str, Any]:
        draft = state["outreach_draft"]
        if draft is None:
            raise AgentWorkflowError("Outreach draft is missing.")
        validation = await outreach_validator(
            draft,
            state["accepted_opportunities"],
            state["sources"],
        )
        if not isinstance(validation, dict) or not isinstance(validation.get("valid"), bool):
            raise AgentWorkflowError("Outreach validator returned an invalid result.")
        if not validation["valid"]:
            raise AgentWorkflowValidationError(
                "The generated outreach draft did not pass evidence validation."
            )
        return {
            "outreach_validation": validation,
            "current_step": "validate_outreach",
        }

    def finalize(state: AgentWorkflowState) -> dict[str, Any]:
        result = {
            "outcome": (
                "insufficient_evidence"
                if state["insufficient_evidence"] or not state["accepted_opportunities"]
                else "awaiting_approval"
            ),
            "lead": state["lead"],
            "evidence_audit": state["evidence_audit"],
            "opportunities": {
                "accepted": state["accepted_opportunities"],
                "rejected": state["rejected_opportunities"],
            },
            "outreach_draft": state["outreach_draft"],
            "outreach_validation": state["outreach_validation"],
            "evidence_source_ids": state["usable_source_ids"],
        }
        return {"result": result, "current_step": "finalize"}

    builder = StateGraph(AgentWorkflowState)
    builder.add_node("load_context", _load_context)
    builder.add_node("audit_evidence", _audit_evidence)
    builder.add_node("identify_opportunities", identify_opportunities)
    builder.add_node("validate_opportunities", validate_opportunities)
    builder.add_node("generate_outreach", generate_outreach)
    builder.add_node("validate_outreach", validate_outreach)
    builder.add_node("finalize", finalize)

    builder.add_edge(START, "load_context")
    builder.add_edge("load_context", "audit_evidence")
    builder.add_conditional_edges(
        "audit_evidence",
        _route_after_audit,
        {"sufficient": "identify_opportunities", "insufficient": "finalize"},
    )
    builder.add_edge("identify_opportunities", "validate_opportunities")
    builder.add_conditional_edges(
        "validate_opportunities",
        _route_after_opportunity_validation,
        {"continue": "generate_outreach", "insufficient": "finalize"},
    )
    builder.add_edge("generate_outreach", "validate_outreach")
    builder.add_edge("validate_outreach", "finalize")
    builder.add_edge("finalize", END)
    return builder.compile()


async def run_agent_workflow(
    run_context: dict[str, Any],
    *,
    opportunity_generator: OpportunityGenerator,
    opportunity_validator: OpportunityValidator,
    outreach_generator: OutreachGenerator,
    outreach_validator: OutreachValidator,
) -> dict[str, Any]:
    """Execute the graph once with JSON-serializable worker context."""
    snapshot = run_context.get("input_snapshot")
    if not isinstance(snapshot, dict):
        raise AgentWorkflowError("The worker context has no valid input snapshot.")

    initial: AgentWorkflowState = {
        "run_id": str(run_context.get("run_id") or ""),
        "lead_id": int(run_context.get("lead_id") or 0),
        "attempt": int(run_context.get("attempt") or 0),
        "input_snapshot": snapshot,
        "lead": {},
        "research_summary": "",
        "sources": [],
        "usable_source_ids": [],
        "evidence_audit": {},
        "candidate_opportunities": [],
        "accepted_opportunities": [],
        "rejected_opportunities": [],
        "outreach_draft": None,
        "outreach_validation": {},
        "insufficient_evidence": False,
        "current_step": "queued",
        "result": {},
    }
    graph = build_agent_workflow(
        opportunity_generator=opportunity_generator,
        opportunity_validator=opportunity_validator,
        outreach_generator=outreach_generator,
        outreach_validator=outreach_validator,
    )
    final_state = await graph.ainvoke(initial)
    return final_state["result"]
