import unittest

from app.repositories.agent_run_repo import (
    InvalidAgentRunTransitionError,
    validate_agent_run_transition,
)
from app.schemas.agent_run import AgentRunStatus


class AgentRunLifecycleTests(unittest.TestCase):
    def test_queued_run_can_start_or_fail(self):
        validate_agent_run_transition(
            AgentRunStatus.QUEUED,
            AgentRunStatus.RUNNING,
        )
        validate_agent_run_transition(
            AgentRunStatus.QUEUED,
            AgentRunStatus.FAILED,
        )

    def test_running_run_can_await_approval_or_fail(self):
        validate_agent_run_transition(
            AgentRunStatus.RUNNING,
            AgentRunStatus.AWAITING_APPROVAL,
        )
        validate_agent_run_transition(
            AgentRunStatus.RUNNING,
            AgentRunStatus.FAILED,
        )

    def test_awaiting_approval_can_be_approved_or_rejected(self):
        validate_agent_run_transition(
            AgentRunStatus.AWAITING_APPROVAL,
            AgentRunStatus.APPROVED,
        )
        validate_agent_run_transition(
            AgentRunStatus.AWAITING_APPROVAL,
            AgentRunStatus.REJECTED,
        )

    def test_approved_and_rejected_runs_are_terminal(self):
        for terminal in (AgentRunStatus.APPROVED, AgentRunStatus.REJECTED):
            with self.subTest(status=terminal):
                with self.assertRaises(InvalidAgentRunTransitionError):
                    validate_agent_run_transition(
                        terminal,
                        AgentRunStatus.RUNNING,
                    )

    def test_failed_run_is_terminal_in_initial_lifecycle(self):
        with self.assertRaises(InvalidAgentRunTransitionError):
            validate_agent_run_transition(
                AgentRunStatus.FAILED,
                AgentRunStatus.RUNNING,
            )

    def test_cannot_skip_human_approval(self):
        with self.assertRaises(InvalidAgentRunTransitionError):
            validate_agent_run_transition(
                AgentRunStatus.RUNNING,
                AgentRunStatus.APPROVED,
            )

    def test_cannot_approve_a_rejected_run(self):
        with self.assertRaises(InvalidAgentRunTransitionError):
            validate_agent_run_transition(
                AgentRunStatus.REJECTED,
                AgentRunStatus.APPROVED,
            )


if __name__ == "__main__":
    unittest.main()
