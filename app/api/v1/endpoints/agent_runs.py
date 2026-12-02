"""API for durable agent workflow runs and human review decisions."""
from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.repositories.agent_run_repo import (
    AgentRunNotFoundError,
    AgentRunRepository,
    IdempotencyConflictError,
    InvalidAgentRunTransitionError,
)
from app.repositories.lead_repo import LeadRepository
from app.schemas.agent_run import (
    AgentRunCreate,
    AgentRunDecision,
    AgentRunResponse,
    AgentRunStatus,
)

router = APIRouter()


@router.post(
    "/",
    response_model=AgentRunResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def create_agent_run(
    payload: AgentRunCreate,
    idempotency_header: str | None = Header(
        default=None,
        alias="Idempotency-Key",
        min_length=1,
        max_length=128,
    ),
    db: AsyncSession = Depends(get_db),
):
    """Queue a run using an immutable copy of the lead's existing research."""
    if (
        idempotency_header is not None
        and payload.idempotency_key is not None
        and idempotency_header != payload.idempotency_key
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Body and Idempotency-Key header values must match.",
        )

    idempotency_key = idempotency_header or payload.idempotency_key
    lead = await LeadRepository(db).get_lead_by_id(payload.lead_id)
    if lead is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Lead not found.",
        )

    sources = lead.research_sources or []
    if not isinstance(sources, list):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Lead research sources are not in a supported format.",
        )

    snapshot = {
        "company": lead.company,
        "industry": lead.industry,
        "research_summary": lead.research_summary or "",
        "research_sources": sources,
    }
    try:
        run, _created = await AgentRunRepository(db).create_run(
            lead_id=lead.id,
            input_snapshot=snapshot,
            idempotency_key=idempotency_key,
        )
    except IdempotencyConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    return run


@router.get("/", response_model=list[AgentRunResponse])
async def list_agent_runs(
    lead_id: int | None = Query(default=None, gt=0),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    """List newest workflow runs, optionally filtered by lead."""
    return await AgentRunRepository(db).list_runs(
        lead_id=lead_id,
        limit=limit,
        offset=offset,
    )


@router.get("/{run_id}", response_model=AgentRunResponse)
async def get_agent_run(
    run_id: str,
    db: AsyncSession = Depends(get_db),
):
    run = await AgentRunRepository(db).get_by_id(run_id)
    if run is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Agent run not found.",
        )
    return run


async def _record_decision(
    run_id: str,
    decision: AgentRunDecision,
    target: AgentRunStatus,
    db: AsyncSession,
):
    try:
        return await AgentRunRepository(db).transition(
            run_id,
            target=target,
            expected={AgentRunStatus.AWAITING_APPROVAL},
            current_step=target.value,
            decision_note=decision.note,
        )
    except AgentRunNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Agent run not found.",
        ) from exc
    except InvalidAgentRunTransitionError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc


@router.post("/{run_id}/approve", response_model=AgentRunResponse)
async def approve_agent_run(
    run_id: str,
    decision: AgentRunDecision,
    db: AsyncSession = Depends(get_db),
):
    """Approve only a run containing a validated draft; never send or mutate leads."""
    run = await AgentRunRepository(db).get_by_id(run_id)
    if run is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Agent run not found.",
        )

    result = run.result if isinstance(run.result, dict) else {}
    opportunities = result.get("opportunities")
    accepted = opportunities.get("accepted") if isinstance(opportunities, dict) else None
    draft = result.get("outreach_draft")
    validation = result.get("outreach_validation")
    approvable = (
        result.get("outcome") == "awaiting_approval"
        and isinstance(accepted, list)
        and bool(accepted)
        and isinstance(draft, dict)
        and isinstance(validation, dict)
        and validation.get("valid") is True
    )
    if not approvable:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This run has no validated outreach draft to approve.",
        )

    return await _record_decision(
        run_id,
        decision,
        AgentRunStatus.APPROVED,
        db,
    )


@router.post("/{run_id}/reject", response_model=AgentRunResponse)
async def reject_agent_run(
    run_id: str,
    decision: AgentRunDecision,
    db: AsyncSession = Depends(get_db),
):
    """Record rejection only; this endpoint has no external side effects."""
    return await _record_decision(
        run_id,
        decision,
        AgentRunStatus.REJECTED,
        db,
    )
