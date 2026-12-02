import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from app.workers.agent_run_worker import AgentRunWorker


class SessionContext:
    async def __aenter__(self):
        return SimpleNamespace(sync_session=SimpleNamespace(info={}))

    async def __aexit__(self, exc_type, exc, traceback):
        return False


class AgentRunWorkerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.session_factory = MagicMock(return_value=SessionContext())
        self.repository = MagicMock()
        self.repository_factory = MagicMock(return_value=self.repository)

    async def test_run_once_executes_and_persists_handler_result(self):
        run = SimpleNamespace(
            id="run-1",
            lead_id=12,
            attempt_count=1,
            input_snapshot={"company": "Example"},
        )
        self.repository.claim_next_run = AsyncMock(
            return_value=(run, "lease-token")
        )
        self.repository.complete_claimed_run = AsyncMock(return_value=True)
        self.repository.release_claimed_run = AsyncMock()
        handler = AsyncMock(return_value={"opportunities": []})
        worker = AgentRunWorker(
            self.session_factory,
            handler,
            repository_factory=self.repository_factory,
        )

        worked = await worker.run_once()

        self.assertTrue(worked)
        handler.assert_awaited_once_with(
            {
                "run_id": "run-1",
                "lead_id": 12,
                "attempt": 1,
                "input_snapshot": {"company": "Example"},
            }
        )
        self.repository.complete_claimed_run.assert_awaited_once_with(
            "run-1",
            "lease-token",
            result={"opportunities": []},
        )
        self.repository.release_claimed_run.assert_not_awaited()

    async def test_run_once_releases_failed_attempt_with_safe_error(self):
        run = SimpleNamespace(
            id="run-2",
            lead_id=13,
            attempt_count=2,
            input_snapshot={"company": "Example"},
        )
        self.repository.claim_next_run = AsyncMock(
            return_value=(run, "lease-token")
        )
        self.repository.release_claimed_run = AsyncMock(return_value=True)
        handler = AsyncMock(side_effect=RuntimeError("provider secret detail"))
        worker = AgentRunWorker(
            self.session_factory,
            handler,
            repository_factory=self.repository_factory,
        )

        worked = await worker.run_once()

        self.assertTrue(worked)
        self.repository.release_claimed_run.assert_awaited_once_with(
            "run-2",
            "lease-token",
            error_code="worker_execution_error",
            safe_error_message=(
                "The workflow attempt failed. It will be retried "
                "when attempts remain."
            ),
            retryable=True,
        )

    async def test_validation_failure_is_terminal_and_not_retried(self):
        from app.services.agent_workflow import AgentWorkflowValidationError

        run = SimpleNamespace(
            id="run-validation",
            lead_id=13,
            attempt_count=1,
            input_snapshot={"company": "Example"},
        )
        self.repository.claim_next_run = AsyncMock(
            return_value=(run, "lease-token")
        )
        self.repository.release_claimed_run = AsyncMock(return_value=True)
        handler = AsyncMock(
            side_effect=AgentWorkflowValidationError("validation failed")
        )
        worker = AgentRunWorker(
            self.session_factory,
            handler,
            repository_factory=self.repository_factory,
        )

        worked = await worker.run_once()

        self.assertTrue(worked)
        self.repository.release_claimed_run.assert_awaited_once_with(
            "run-validation",
            "lease-token",
            error_code="workflow_validation_failed",
            safe_error_message=(
                "Generated content failed deterministic validation and "
                "requires a workflow or prompt correction."
            ),
            retryable=False,
        )

    async def test_run_once_returns_false_when_queue_is_empty(self):
        self.repository.claim_next_run = AsyncMock(return_value=None)
        handler = AsyncMock()
        worker = AgentRunWorker(
            self.session_factory,
            handler,
            repository_factory=self.repository_factory,
        )

        worked = await worker.run_once()

        self.assertFalse(worked)
        handler.assert_not_awaited()

    async def test_worker_rejects_too_short_lease(self):
        with self.assertRaises(ValueError):
            AgentRunWorker(
                self.session_factory,
                AsyncMock(),
                lease_seconds=2,
                repository_factory=self.repository_factory,
            )


if __name__ == "__main__":
    unittest.main()
