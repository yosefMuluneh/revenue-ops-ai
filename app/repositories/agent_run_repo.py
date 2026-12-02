from datetime import datetime, timedelta, timezone
from typing import Any, Iterable
from uuid import uuid4

from sqlalchemy import and_, or_, select, update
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


class LostAgentRunLeaseError(AgentRunRepositoryError):
    """Raised when a worker attempts to mutate a run after losing its lease."""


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
    def __init__(self, session: AsyncSession, workspace_id: str | None = None):
        self.session = session
        self.workspace_id = workspace_id

    async def get_by_id(self, run_id: str) -> AgentRun | None:
        statement = select(AgentRun).where(AgentRun.id == run_id)
        if self.workspace_id is not None:
            statement = statement.where(AgentRun.workspace_id == self.workspace_id)
        result = await self.session.execute(statement)
        return result.scalar_one_or_none()

    async def list_runs(
        self,
        *,
        lead_id: int | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> list[AgentRun]:
        """Return newest runs with bounded pagination."""
        if limit < 1 or limit > 100:
            raise ValueError("limit must be between 1 and 100")
        if offset < 0:
            raise ValueError("offset cannot be negative")

        statement = select(AgentRun)
        if self.workspace_id is not None:
            statement = statement.where(AgentRun.workspace_id == self.workspace_id)
        if lead_id is not None:
            statement = statement.where(AgentRun.lead_id == lead_id)
        statement = statement.order_by(
            AgentRun.created_at.desc(),
            AgentRun.id.desc(),
        ).limit(limit).offset(offset)
        result = await self.session.execute(statement)
        return list(result.scalars().all())

    async def get_by_idempotency_key(self, key: str) -> AgentRun | None:
        statement = select(AgentRun).where(AgentRun.idempotency_key == key)
        if self.workspace_id is not None:
            statement = statement.where(AgentRun.workspace_id == self.workspace_id)
        result = await self.session.execute(statement)
        return result.scalar_one_or_none()

    async def create_run(
        self,
        *,
        lead_id: int,
        workspace_id: str,
        input_snapshot: dict[str, Any],
        idempotency_key: str | None = None,
        max_attempts: int = 3,
    ) -> tuple[AgentRun, bool]:
        """Create a queued run; return (run, created).

        An idempotency key is unique across this application. Reusing it for a
        different lead is a conflict; reusing it for the same lead returns the
        original run without changing its evidence snapshot.
        """
        if max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")
        if idempotency_key is not None and not idempotency_key.strip():
            raise ValueError("idempotency_key cannot be blank")

        if idempotency_key:
            existing = await self.get_by_idempotency_key(idempotency_key)
            if existing is not None:
                if existing.lead_id != lead_id or existing.workspace_id != workspace_id:
                    raise IdempotencyConflictError(
                        "Idempotency key is already associated with another lead."
                    )
                return existing, False

        run = AgentRun(
            lead_id=lead_id,
            workspace_id=workspace_id,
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
                if existing is not None and existing.lead_id == lead_id and existing.workspace_id == workspace_id:
                    return existing, False
                if existing is not None:
                    raise IdempotencyConflictError(
                        "Idempotency key is already associated with another lead."
                    )
            raise
        await self.session.refresh(run)
        return run, True

    async def claim_next_run(
        self,
        *,
        lease_seconds: int = 120,
    ) -> tuple[AgentRun, str] | None:
        """Atomically claim one queued or lease-expired run.

        PostgreSQL row locks with SKIP LOCKED allow multiple workers to poll
        without claiming the same row. The returned token fences off workers
        whose lease expires and is subsequently reclaimed by another worker.
        """
        if lease_seconds < 1:
            raise ValueError("lease_seconds must be at least 1")

        now = datetime.now(timezone.utc)
        lease_token = str(uuid4())
        try:
            # Exhausted runs whose workers disappeared are finalized safely.
            exhausted_query = (
                select(AgentRun)
                .where(
                    AgentRun.status == AgentRunStatus.RUNNING.value,
                    AgentRun.lease_expires_at <= now,
                    AgentRun.attempt_count >= AgentRun.max_attempts,
                )
                .order_by(AgentRun.lease_expires_at)
                .with_for_update(skip_locked=True)
                .limit(50)
            )
            exhausted = (
                await self.session.execute(exhausted_query)
            ).scalars().all()
            for record in exhausted:
                record.status = AgentRunStatus.FAILED.value
                record.current_step = "worker_lease_expired"
                record.error_code = "worker_lease_expired"
                record.error_message = (
                    "The worker lease expired after the maximum number of attempts."
                )
                record.completed_at = now
                record.updated_at = now
                record.lease_expires_at = None
                record.lease_token = None

            candidate_query = (
                select(AgentRun)
                .where(
                    or_(
                        AgentRun.status == AgentRunStatus.QUEUED.value,
                        and_(
                            AgentRun.status == AgentRunStatus.RUNNING.value,
                            AgentRun.lease_expires_at <= now,
                            AgentRun.attempt_count < AgentRun.max_attempts,
                        ),
                    )
                )
                .order_by(AgentRun.created_at, AgentRun.id)
                .with_for_update(skip_locked=True)
                .limit(1)
            )
            record = (
                await self.session.execute(candidate_query)
            ).scalar_one_or_none()

            if record is not None:
                record.status = AgentRunStatus.RUNNING.value
                record.attempt_count += 1
                record.started_at = record.started_at or now
                record.updated_at = now
                record.current_step = "claimed"
                record.lease_expires_at = now + timedelta(seconds=lease_seconds)
                record.lease_token = lease_token
                record.error_code = None
                record.error_message = None

            await self.session.commit()
            if record is None:
                return None
            return record, lease_token
        except Exception:
            await self.session.rollback()
            raise

    async def renew_lease(
        self,
        run_id: str,
        lease_token: str,
        *,
        lease_seconds: int = 120,
    ) -> bool:
        """Extend a still-active lease only when the caller owns its token."""
        if lease_seconds < 1:
            raise ValueError("lease_seconds must be at least 1")
        now = datetime.now(timezone.utc)
        statement = (
            update(AgentRun)
            .where(
                AgentRun.id == run_id,
                AgentRun.status == AgentRunStatus.RUNNING.value,
                AgentRun.lease_token == lease_token,
                AgentRun.lease_expires_at > now,
            )
            .values(
                lease_expires_at=now + timedelta(seconds=lease_seconds),
                updated_at=now,
            )
        )
        result = await self.session.execute(statement)
        await self.session.commit()
        return result.rowcount == 1

    async def complete_claimed_run(
        self,
        run_id: str,
        lease_token: str,
        *,
        result: dict[str, Any],
    ) -> bool:
        """Persist a successful worker result if its lease is still valid."""
        now = datetime.now(timezone.utc)
        statement = (
            update(AgentRun)
            .where(
                AgentRun.id == run_id,
                AgentRun.status == AgentRunStatus.RUNNING.value,
                AgentRun.lease_token == lease_token,
                AgentRun.lease_expires_at > now,
            )
            .values(
                status=AgentRunStatus.AWAITING_APPROVAL.value,
                current_step="persist_result",
                result=result,
                completed_at=now,
                updated_at=now,
                lease_expires_at=None,
                lease_token=None,
                error_code=None,
                error_message=None,
            )
        )
        response = await self.session.execute(statement)
        await self.session.commit()
        return response.rowcount == 1

    async def release_claimed_run(
        self,
        run_id: str,
        lease_token: str,
        *,
        error_code: str,
        safe_error_message: str,
        retryable: bool = True,
    ) -> bool:
        """Retry transient failures; terminally fail non-retryable errors."""
        now = datetime.now(timezone.utc)
        query = (
            select(AgentRun)
            .where(
                AgentRun.id == run_id,
                AgentRun.status == AgentRunStatus.RUNNING.value,
                AgentRun.lease_token == lease_token,
                AgentRun.lease_expires_at > now,
            )
            .with_for_update()
        )
        record = (await self.session.execute(query)).scalar_one_or_none()
        if record is None:
            await self.session.rollback()
            return False

        record.error_code = error_code
        record.error_message = safe_error_message
        record.updated_at = now
        record.lease_token = None
        if not retryable or record.attempt_count >= record.max_attempts:
            record.status = AgentRunStatus.FAILED.value
            record.current_step = "failed"
            record.completed_at = now
            record.lease_expires_at = None
        else:
            # Keep status=running; the expired lease makes it eligible to retry.
            record.current_step = "retry_pending"
            record.lease_expires_at = now

        await self.session.commit()
        return True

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
        statement = select(AgentRun).where(AgentRun.id == run_id)
        if self.workspace_id is not None:
            statement = statement.where(AgentRun.workspace_id == self.workspace_id)
        query = statement.with_for_update()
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
            record.lease_token = None

        await self.session.commit()
        await self.session.refresh(record)
        return record
