from datetime import datetime, timezone
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.v1.endpoints.agent_runs import router
from app.core.db import get_db
from app.core.auth import get_current_workspace
from app.repositories.agent_run_repo import (
    IdempotencyConflictError,
    InvalidAgentRunTransitionError,
)
from app.schemas.agent_run import AgentRunStatus


def make_run(**overrides):
    values = {
        "id": "run-123",
        "lead_id": 42,
        "status": AgentRunStatus.QUEUED.value,
        "current_step": None,
        "attempt_count": 0,
        "max_attempts": 3,
        "input_snapshot": {
            "company": "Example Corp",
            "industry": "Software",
            "research_summary": "Research summary",
            "research_sources": [],
        },
        "result": None,
        "error_code": None,
        "error_message": None,
        "decision_note": None,
        "created_at": datetime.now(timezone.utc),
        "updated_at": datetime.now(timezone.utc),
        "started_at": None,
        "completed_at": None,
        "approved_at": None,
        "rejected_at": None,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


class AgentRunApiTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.app = FastAPI()
        self.app.include_router(router, prefix="/api/v1/agent-runs")

        async def override_get_db():
            yield object()

        self.app.dependency_overrides[get_db] = override_get_db
        self.app.dependency_overrides[get_current_workspace] = lambda: SimpleNamespace(workspace=SimpleNamespace(id="workspace-1"))
        self.client = TestClient(self.app)

    def tearDown(self):
        self.client.close()
        self.app.dependency_overrides.clear()

    @patch("app.api.v1.endpoints.agent_runs.AgentRunRepository")
    @patch("app.api.v1.endpoints.agent_runs.LeadRepository")
    def test_create_run_captures_immutable_lead_research_snapshot(
        self, lead_repo_class, run_repo_class
    ):
        lead = SimpleNamespace(
            id=42,
            company="Example Corp",
            industry="Software",
            research_summary="Recent platform launch.",
            research_sources=[
                {
                    "source_id": "S01",
                    "category": "strategy",
                    "title": "Platform launch",
                    "url": "https://example.com",
                    "snippet": "Example launched a platform.",
                }
            ],
        )
        lead_repo_class.return_value.get_lead_by_id = AsyncMock(return_value=lead)
        run = make_run(
            input_snapshot={
                "company": "Example Corp",
                "industry": "Software",
                "research_summary": "Recent platform launch.",
                "research_sources": lead.research_sources,
            }
        )
        run_repo_class.return_value.create_run = AsyncMock(return_value=(run, True))

        response = self.client.post(
            "/api/v1/agent-runs/",
            json={"lead_id": 42},
            headers={"Idempotency-Key": "request-abc"},
        )

        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.json()["id"], "run-123")
        self.assertEqual(
            response.json()["input_snapshot"]["research_sources"],
            lead.research_sources,
        )
        run_repo_class.return_value.create_run.assert_awaited_once_with(
            lead_id=42,
            workspace_id="workspace-1",
            input_snapshot={
                "company": "Example Corp",
                "industry": "Software",
                "research_summary": "Recent platform launch.",
                "research_sources": lead.research_sources,
            },
            idempotency_key="request-abc",
        )

    @patch("app.api.v1.endpoints.agent_runs.LeadRepository")
    def test_create_returns_404_for_unknown_lead(self, lead_repo_class):
        lead_repo_class.return_value.get_lead_by_id = AsyncMock(return_value=None)

        response = self.client.post(
            "/api/v1/agent-runs/",
            json={"lead_id": 999},
        )

        self.assertEqual(response.status_code, 404)

    @patch("app.api.v1.endpoints.agent_runs.AgentRunRepository")
    @patch("app.api.v1.endpoints.agent_runs.LeadRepository")
    def test_idempotency_conflict_returns_409(self, lead_repo_class, run_repo_class):
        lead_repo_class.return_value.get_lead_by_id = AsyncMock(
            return_value=SimpleNamespace(
                id=42,
                company="Example",
                industry="Software",
                research_summary="",
                research_sources=[],
            )
        )
        run_repo_class.return_value.create_run = AsyncMock(
            side_effect=IdempotencyConflictError("key belongs to another lead")
        )

        response = self.client.post(
            "/api/v1/agent-runs/",
            json={"lead_id": 42},
            headers={"Idempotency-Key": "reused-key"},
        )

        self.assertEqual(response.status_code, 409)

    @patch("app.api.v1.endpoints.agent_runs.AgentRunRepository")
    def test_get_run_returns_404_when_missing(self, run_repo_class):
        run_repo_class.return_value.get_by_id = AsyncMock(return_value=None)

        response = self.client.get("/api/v1/agent-runs/missing")

        self.assertEqual(response.status_code, 404)

    @patch("app.api.v1.endpoints.agent_runs.AgentRunRepository")
    def test_approve_records_decision_without_side_effects(self, run_repo_class):
        pending = make_run(
            status=AgentRunStatus.AWAITING_APPROVAL.value,
            result={
                "outcome": "awaiting_approval",
                "opportunities": {"accepted": [{"opportunity_id": "opp-1"}]},
                "outreach_draft": {"subject": "Subject", "body": "Body"},
                "outreach_validation": {"valid": True},
            },
        )
        approved = make_run(
            status=AgentRunStatus.APPROVED.value,
            current_step="approved",
            decision_note="Reviewed",
            approved_at=datetime.now(timezone.utc),
        )
        run_repo_class.return_value.get_by_id = AsyncMock(return_value=pending)
        run_repo_class.return_value.transition = AsyncMock(return_value=approved)

        response = self.client.post(
            "/api/v1/agent-runs/run-123/approve",
            json={"note": "Reviewed"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "approved")
        run_repo_class.return_value.transition.assert_awaited_once()

    @patch("app.api.v1.endpoints.agent_runs.AgentRunRepository")
    def test_approve_rejects_insufficient_evidence_run(self, run_repo_class):
        pending = make_run(
            status=AgentRunStatus.AWAITING_APPROVAL.value,
            result={
                "outcome": "insufficient_evidence",
                "opportunities": {"accepted": []},
                "outreach_draft": None,
                "outreach_validation": {},
            },
        )
        run_repo_class.return_value.get_by_id = AsyncMock(return_value=pending)
        run_repo_class.return_value.transition = AsyncMock()

        response = self.client.post(
            "/api/v1/agent-runs/run-123/approve",
            json={"note": "Reviewed"},
        )

        self.assertEqual(response.status_code, 409)
        self.assertIn("no validated outreach draft", response.json()["detail"])
        run_repo_class.return_value.transition.assert_not_awaited()

    @patch("app.api.v1.endpoints.agent_runs.AgentRunRepository")
    def test_illegal_decision_transition_returns_409(self, run_repo_class):
        run_repo_class.return_value.get_by_id = AsyncMock(return_value=make_run(
            status=AgentRunStatus.AWAITING_APPROVAL.value,
            result={
                "outcome": "awaiting_approval",
                "opportunities": {"accepted": [{"opportunity_id": "opp-1"}]},
                "outreach_draft": {"subject": "Subject", "body": "Body"},
                "outreach_validation": {"valid": True},
            },
        ))
        run_repo_class.return_value.transition = AsyncMock(
            side_effect=InvalidAgentRunTransitionError("Run is not awaiting approval")
        )

        response = self.client.post(
            "/api/v1/agent-runs/run-123/approve",
            json={"note": "Approve"},
        )

        self.assertEqual(response.status_code, 409)

    @patch("app.api.v1.endpoints.agent_runs.AgentRunRepository")
    def test_list_runs_supports_lead_filter_and_pagination(self, run_repo_class):
        run_repo_class.return_value.list_runs = AsyncMock(return_value=[make_run()])

        response = self.client.get(
            "/api/v1/agent-runs/?lead_id=42&limit=5&offset=10"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()), 1)
        run_repo_class.return_value.list_runs.assert_awaited_once_with(
            lead_id=42,
            limit=5,
            offset=10,
        )


if __name__ == "__main__":
    import unittest
    unittest.main()
