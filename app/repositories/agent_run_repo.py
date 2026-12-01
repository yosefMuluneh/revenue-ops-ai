from datetime import datetime, timezone
from typing import Any, Iterable

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.agent_run import AgentRun
from app.schemas.agent_run import AgentRunStatus


class AgentRunRepositoryError(Exception):
    """Base exception for agent run persistence errors."""


class AgentRunNotFoundError(AgentRunRepositoryError):
    pass


class InvalidAgentRunTransitionError(AgentRunRepositoryError):
    pass


class IdempotencyConflictError(AgentRunRepositoryError):
    pass


_ALLOWED_TRANSITIONS: dict[AgentRunStatus, set[AgentRunStatus]] = {
    AgentRunStatus.QUEUED: {AgentRunStatus.RUNNING, AgentRunStatus.FAILED},
    AgentRunStatus.RUNNING: {
        AgentRunStatus.AWAITING_APPROVAL,
        AgentRunStatus.FAILED,
    },
    AgentRunStatus.AWAITING_APPROVAL: {
        AgentRunStatus.APPROVED,
        AgentRunStatus.REJECTED,
    },
    AgentRunStatus.APPROVED: set(),
    AgentRunStatus.REJECTED: set(),
    AgentRunStatus.FAILED: set(),
}


def validate_agent_run_transition(
    current: AgentRunStatus,
    target: AgentRunStatus,
) -> None:
    """Raise when a requested lifecycle transition is not explicitly allowed."""
    if target not in _ALLOWED_TRANSITIONS[current]:
        raise InvalidAgentRunTransitionError(
            f"Cannot transition agent run from '{current.value}' to '{target.value}'."
        )


class AgentRunRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_by_id(self, run_id: str) -> AgentRun | None:
        result = await self.session.execute(
            select(AgentRun).where(AgentRun.id == run_id)
        )
        return result.scalar_one_or_none()

    async def get_by_idempotency_key(self, key: str) -> AgentRun | None:
        result = await self.session.execute(
            select(AgentRun).where(AgentRun.idempotency_key == key)
        )
        return result.scalar_one_or_none()

    async def create_run(
        self,
        *,
        lead_id: int,
        input_snapshot: dict[str, Any],
        idempotency_key: str | None = None,
        max_attempts: int = 3,
    ) -> tuple[AgentRun, bool]:
        """Create a queued run; return (run, created).

        An idempotency key is unique across this application. Reusing it for a
        different lead is a conflict; reusing it for the same lead returns the
        original run without changing its evidence snapshot.
        """
        if idempotency_key:
            existing = await self.get_by_idempotency_key(idempotency_key)
            if existing is not None:
                if existing.lead_id != lead_id:
                    raise IdempotencyConflictError(
                        "Idempotency key is already associated with another lead."
                    )
                return existing, False

        run = AgentRun(
            lead_id=lead_id,
            input_snapshot=input_snapshot,
            idempotency_key=idempotency_key,
            max_attempts=max_attempts,
            status=AgentRunStatus.QUEUED.value,
        )
        self.session.add(run)
        try:
            await self.session.commit()
        except IntegrityError:
            await self.session.rollback()
            if idempotency_key:
                existing = await self.get_by_idempotency_key(idempotency_key)
                if existing is not None and existing.lead_id == lead_id:
                    return existing, False
                if existing is not None:
                    raise IdempotencyConflictError(
                        "Idempotency key is already associated with another lead."
                    )
            raise
        await self.session.refresh(run)
        return run, True

    async def transition(
        self,
        run_id: str,
        *,
        target: AgentRunStatus,
        expected: Iterable[AgentRunStatus] | None = None,
        current_step: str | None = None,
        result: dict[str, Any] | None = None,
        error_code: str | None = None,
        error_message: str | None = None,
        decision_note: str | None = None,
    ) -> AgentRun:
        """Lock and transition one run, enforcing its lifecycle atomically."""
        query = (
            select(AgentRun)
            .where(AgentRun.id == run_id)
            .with_for_update()
        )
        record = (await self.session.execute(query)).scalar_one_or_none()
        if record is None:
            raise AgentRunNotFoundError(f"Agent run '{run_id}' was not found.")

        current = AgentRunStatus(record.status)
        validate_agent_run_transition(current, target)
        if expected is not None and current not in set(expected):
            raise InvalidAgentRunTransitionError(
                f"Agent run is '{current.value}', not in the expected source states."
            )

        now = datetime.now(timezone.utc)
        record.status = target.value
        record.updated_at = now
        if current_step is not None:
            record.current_step = current_step
        if result is not None:
            record.result = result
        if error_code is not None:
            record.error_code = error_code
        if error_message is not None:
            record.error_message = error_message
        if decision_note is not None:
            record.decision_note = decision_note

        if target == AgentRunStatus.RUNNING and record.started_at is None:
            record.started_at = now
        if target in {
            AgentRunStatus.AWAITING_APPROVAL,
            AgentRunStatus.APPROVED,
            AgentRunStatus.REJECTED,
            AgentRunStatus.FAILED,
        }:
            record.completed_at = now
        if target == AgentRunStatus.APPROVED:
            record.approved_at = now
        elif target == AgentRunStatus.REJECTED:
            record.rejected_at = now

        if target != AgentRunStatus.RUNNING:
            record.lease_expires_at = None

        await self.session.commit()
        await self.session.refresh(record)
        return record
