import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from app.repositories.agent_run_repo import AgentRunRepository
from app.schemas.agent_run import AgentRunStatus


def row_result(record):
    return SimpleNamespace(scalar_one_or_none=lambda: record)


def rows_result(records):
    return SimpleNamespace(
        scalars=lambda: SimpleNamespace(all=lambda: records),
    )


class AgentRunQueueTests(unittest.IsolatedAsyncioTestCase):
    async def test_claim_queued_run_increments_attempt_and_assigns_lease(self):
        record = SimpleNamespace(
            id="run-queued",
            status=AgentRunStatus.QUEUED.value,
            attempt_count=0,
            max_attempts=3,
            started_at=None,
            created_at=datetime.now(timezone.utc),
            current_step=None,
            updated_at=None,
            lease_expires_at=None,
            lease_token=None,
            error_code=None,
            error_message=None,
        )
        session = MagicMock()
        session.execute = AsyncMock(
            side_effect=[rows_result([]), row_result(record)]
        )
        session.commit = AsyncMock()
        session.rollback = AsyncMock()

        claimed = await AgentRunRepository(session).claim_next_run(
            lease_seconds=90
        )

        self.assertIsNotNone(claimed)
        returned_record, token = claimed
        self.assertIs(returned_record, record)
        self.assertEqual(record.status, AgentRunStatus.RUNNING.value)
        self.assertEqual(record.attempt_count, 1)
        self.assertEqual(record.current_step, "claimed")
        self.assertEqual(record.lease_token, token)
        self.assertIsNotNone(record.lease_expires_at)
        self.assertGreater(record.lease_expires_at, datetime.now(timezone.utc))
        session.commit.assert_awaited_once()
        session.rollback.assert_not_awaited()

    async def test_expired_running_run_can_be_reclaimed(self):
        record = SimpleNamespace(
            id="run-expired",
            status=AgentRunStatus.RUNNING.value,
            attempt_count=1,
            max_attempts=3,
            started_at=datetime.now(timezone.utc) - timedelta(minutes=5),
            created_at=datetime.now(timezone.utc) - timedelta(minutes=5),
            current_step="identify_opportunities",
            updated_at=None,
            lease_expires_at=datetime.now(timezone.utc) - timedelta(minutes=1),
            lease_token="old-token",
            error_code="worker_timeout",
            error_message="Previous attempt timed out.",
        )
        session = MagicMock()
        session.execute = AsyncMock(
            side_effect=[rows_result([]), row_result(record)]
        )
        session.commit = AsyncMock()

        claimed = await AgentRunRepository(session).claim_next_run()

        self.assertIsNotNone(claimed)
        _, new_token = claimed
        self.assertEqual(record.attempt_count, 2)
        self.assertNotEqual(new_token, "old-token")
        self.assertEqual(record.lease_token, new_token)
        self.assertIsNone(record.error_code)
        self.assertEqual(record.status, AgentRunStatus.RUNNING.value)

    async def test_expired_run_at_attempt_limit_is_marked_failed(self):
        now = datetime.now(timezone.utc)
        exhausted = SimpleNamespace(
            id="run-exhausted",
            status=AgentRunStatus.RUNNING.value,
            attempt_count=3,
            max_attempts=3,
            lease_expires_at=now - timedelta(minutes=1),
            current_step="research",
            error_code=None,
            error_message=None,
            completed_at=None,
            updated_at=None,
            lease_token="stale-token",
        )
        session = MagicMock()
        session.execute = AsyncMock(
            side_effect=[rows_result([exhausted]), row_result(None)]
        )
        session.commit = AsyncMock()

        claimed = await AgentRunRepository(session).claim_next_run()

        self.assertIsNone(claimed)
        self.assertEqual(exhausted.status, AgentRunStatus.FAILED.value)
        self.assertEqual(exhausted.error_code, "worker_lease_expired")
        self.assertIsNone(exhausted.lease_expires_at)
        self.assertIsNone(exhausted.lease_token)
        self.assertIsNotNone(exhausted.completed_at)
        session.commit.assert_awaited_once()

    async def test_successful_completion_is_fenced_by_lease_token(self):
        session = MagicMock()
        session.execute = AsyncMock(return_value=SimpleNamespace(rowcount=1))
        session.commit = AsyncMock()

        completed = await AgentRunRepository(session).complete_claimed_run(
            "run-1",
            "valid-token",
            result={"opportunities": []},
        )

        self.assertTrue(completed)
        session.commit.assert_awaited_once()

    async def test_lease_renewal_returns_false_when_token_is_stale(self):
        session = MagicMock()
        session.execute = AsyncMock(return_value=SimpleNamespace(rowcount=0))
        session.commit = AsyncMock()

        renewed = await AgentRunRepository(session).renew_lease(
            "run-1",
            "stale-token",
            lease_seconds=60,
        )

        self.assertFalse(renewed)
        session.commit.assert_awaited_once()

    async def test_failed_attempt_is_released_for_retry_before_limit(self):
        now = datetime.now(timezone.utc)
        record = SimpleNamespace(
            id="run-retry",
            status=AgentRunStatus.RUNNING.value,
            lease_token="active-token",
            lease_expires_at=now + timedelta(minutes=1),
            attempt_count=1,
            max_attempts=3,
            error_code=None,
            error_message=None,
            current_step="claimed",
            updated_at=None,
            completed_at=None,
        )
        session = MagicMock()
        session.execute = AsyncMock(return_value=row_result(record))
        session.commit = AsyncMock()

        released = await AgentRunRepository(session).release_claimed_run(
            "run-retry",
            "active-token",
            error_code="temporary_provider_error",
            safe_error_message="The workflow attempt failed and will be retried.",
        )

        self.assertTrue(released)
        self.assertEqual(record.status, AgentRunStatus.RUNNING.value)
        self.assertEqual(record.current_step, "retry_pending")
        self.assertLessEqual(record.lease_expires_at, datetime.now(timezone.utc))
        self.assertIsNone(record.lease_token)
        self.assertEqual(record.error_code, "temporary_provider_error")
        session.commit.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
