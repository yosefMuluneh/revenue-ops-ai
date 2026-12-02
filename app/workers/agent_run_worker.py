import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.repositories.agent_run_repo import AgentRunRepository
from app.services.agent_workflow import AgentWorkflowValidationError


RunHandler = Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]
RepositoryFactory = Callable[[AsyncSession], AgentRunRepository]


class AgentRunWorker:
    """Poll and execute durable agent runs outside the API request lifecycle.

    The handler receives a JSON-serializable snapshot and must not perform
    external side effects. A later orchestration layer supplies the handler.
    """

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        handler: RunHandler,
        *,
        lease_seconds: int = 120,
        poll_interval_seconds: float = 1.0,
        repository_factory: RepositoryFactory = AgentRunRepository,
        logger: logging.Logger | None = None,
    ) -> None:
        if lease_seconds < 3:
            raise ValueError("lease_seconds must be at least 3")
        if poll_interval_seconds <= 0:
            raise ValueError("poll_interval_seconds must be positive")

        self.session_factory = session_factory
        self.handler = handler
        self.lease_seconds = lease_seconds
        self.poll_interval_seconds = poll_interval_seconds
        self.repository_factory = repository_factory
        self.logger = logger or logging.getLogger(__name__)

    async def _heartbeat(self, run_id: str, lease_token: str) -> None:
        interval = max(1.0, self.lease_seconds / 3)
        while True:
            await asyncio.sleep(interval)
            async with self.session_factory() as session:
                session.sync_session.info["worker_mode"] = True
                renewed = await self.repository_factory(session).renew_lease(
                    run_id,
                    lease_token,
                    lease_seconds=self.lease_seconds,
                )
            if not renewed:
                self.logger.warning(
                    "Agent run lease was lost; run_id=%s",
                    run_id,
                )
                return

    async def run_once(self) -> bool:
        """Execute at most one run. Return False when the queue is empty."""
        async with self.session_factory() as session:
            session.sync_session.info["worker_mode"] = True
            claimed = await self.repository_factory(session).claim_next_run(
                lease_seconds=self.lease_seconds,
            )
        if claimed is None:
            return False

        run, lease_token = claimed
        run_context = {
            "run_id": run.id,
            "lead_id": run.lead_id,
            "attempt": run.attempt_count,
            "input_snapshot": run.input_snapshot,
        }
        heartbeat = asyncio.create_task(self._heartbeat(run.id, lease_token))
        try:
            result = await self.handler(run_context)
            if not isinstance(result, dict):
                raise TypeError("Agent run handler must return a dictionary.")
        except Exception as exc:
            deterministic_validation_failure = isinstance(
                exc, AgentWorkflowValidationError
            )
            self.logger.exception(
                "Agent run execution failed; run_id=%s attempt=%s",
                run.id,
                run.attempt_count,
            )
            async with self.session_factory() as session:
                session.sync_session.info["worker_mode"] = True
                await self.repository_factory(session).release_claimed_run(
                    run.id,
                    lease_token,
                    error_code=(
                        "workflow_validation_failed"
                        if deterministic_validation_failure
                        else "worker_execution_error"
                    ),
                    safe_error_message=(
                        "Generated content failed deterministic validation and "
                        "requires a workflow or prompt correction."
                        if deterministic_validation_failure
                        else "The workflow attempt failed. It will be retried "
                        "when attempts remain."
                    ),
                    retryable=not deterministic_validation_failure,
                )
        else:
            async with self.session_factory() as session:
                session.sync_session.info["worker_mode"] = True
                completed = await self.repository_factory(
                    session
                ).complete_claimed_run(
                    run.id,
                    lease_token,
                    result=result,
                )
            if not completed:
                self.logger.warning(
                    "Discarded result from worker with expired lease; run_id=%s",
                    run.id,
                )
        finally:
            # Also stop the heartbeat when this task is cancelled during shutdown.
            heartbeat.cancel()
            await asyncio.gather(heartbeat, return_exceptions=True)

        return True

    async def run_forever(self, stop_event: asyncio.Event) -> None:
        """Poll until the caller requests a graceful stop."""
        while not stop_event.is_set():
            worked = await self.run_once()
            if worked:
                continue
            try:
                await asyncio.wait_for(
                    stop_event.wait(),
                    timeout=self.poll_interval_seconds,
                )
            except TimeoutError:
                pass
