import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from app.repositories.agent_run_repo import (
    AgentRunRepository,
    IdempotencyConflictError,
    InvalidAgentRunTransitionError,
)
from app.schemas.agent_run import AgentRunStatus


def result_for(value):
    return SimpleNamespace(scalar_one_or_none=lambda: value)


class AgentRunRepositoryTests(unittest.IsolatedAsyncioTestCase):
    async def test_idempotent_create_returns_existing_run_for_same_lead(self):
        existing = SimpleNamespace(id="run-1", lead_id=7, workspace_id="workspace-1")
        session = MagicMock()
        session.execute = AsyncMock(return_value=result_for(existing))
        session.commit = AsyncMock()

        run, created = await AgentRunRepository(session, "workspace-1").create_run(
            lead_id=7,
            workspace_id="workspace-1",
            input_snapshot={"company": "Example"},
            idempotency_key="request-123",
        )

        self.assertIs(run, existing)
        self.assertFalse(created)
        session.add.assert_not_called()
        session.commit.assert_not_awaited()

    async def test_idempotency_key_cannot_be_reused_for_another_lead(self):
        existing = SimpleNamespace(id="run-1", lead_id=7)
        session = MagicMock()
        session.execute = AsyncMock(return_value=result_for(existing))

        with self.assertRaises(IdempotencyConflictError):
            await AgentRunRepository(session, "workspace-1").create_run(
                lead_id=8,
                workspace_id="workspace-1",
                input_snapshot={"company": "Other"},
                idempotency_key="request-123",
            )

        session.add.assert_not_called()

    async def test_approve_transition_records_decision_timestamp(self):
        now = datetime.now(timezone.utc)
        record = SimpleNamespace(
            id="run-1",
            status=AgentRunStatus.AWAITING_APPROVAL.value,
            current_step="persist_result",
            result={"draft": {"subject": "Hello"}},
            error_code=None,
            error_message=None,
            decision_note=None,
            started_at=now,
            completed_at=now,
            approved_at=None,
            rejected_at=None,
            lease_expires_at=None,
            updated_at=now,
        )
        session = MagicMock()
        session.execute = AsyncMock(return_value=result_for(record))
        session.commit = AsyncMock()
        session.refresh = AsyncMock()

        updated = await AgentRunRepository(session).transition(
            "run-1",
            target=AgentRunStatus.APPROVED,
            expected={AgentRunStatus.AWAITING_APPROVAL},
            decision_note="Reviewed and approved",
        )

        self.assertIs(updated, record)
        self.assertEqual(record.status, AgentRunStatus.APPROVED.value)
        self.assertEqual(record.decision_note, "Reviewed and approved")
        self.assertIsNotNone(record.approved_at)
        self.assertIsNone(record.lease_expires_at)
        session.commit.assert_awaited_once()

    async def test_transition_rejects_unexpected_source_state(self):
        record = SimpleNamespace(
            id="run-1",
            status=AgentRunStatus.QUEUED.value,
        )
        session = MagicMock()
        session.execute = AsyncMock(return_value=result_for(record))
        session.commit = AsyncMock()

        with self.assertRaises(InvalidAgentRunTransitionError):
            await AgentRunRepository(session).transition(
                "run-1",
                target=AgentRunStatus.APPROVED,
                expected={AgentRunStatus.AWAITING_APPROVAL},
            )

        session.commit.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
