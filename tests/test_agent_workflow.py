from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock

from app.services.agent_workflow import (
    AgentWorkflowError,
    AgentWorkflowValidationError,
    run_agent_workflow,
)


class AgentWorkflowGraphTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.context = {
            "run_id": "run-1",
            "lead_id": 42,
            "attempt": 1,
            "input_snapshot": {
                "company": "Example Corp",
                "industry": "Software",
                "research_summary": "Example launched a new platform.",
                "research_sources": [
                    {
                        "source_id": "S01",
                        "category": "strategy",
                        "title": "Platform launch",
                        "url": "https://example.com/news",
                        "snippet": "Example launched a new platform.",
                    }
                ],
            },
        }
        self.generate_opportunities = AsyncMock(
            return_value=[
                {
                    "opportunity_id": "opp-1",
                    "title": "Platform expansion",
                    "source_ids": ["S01"],
                }
            ]
        )
        self.validate_opportunities = AsyncMock(
            return_value={
                "accepted": [
                    {
                        "opportunity_id": "opp-1",
                        "title": "Platform expansion",
                        "source_ids": ["S01"],
                    }
                ],
                "rejected": [],
            }
        )
        self.generate_outreach = AsyncMock(
            return_value={"subject": "A platform discussion", "body": "Hello."}
        )
        self.validate_outreach = AsyncMock(return_value={"valid": True, "findings": []})

    async def execute(self, context=None):
        return await run_agent_workflow(
            context or self.context,
            opportunity_generator=self.generate_opportunities,
            opportunity_validator=self.validate_opportunities,
            outreach_generator=self.generate_outreach,
            outreach_validator=self.validate_outreach,
        )

    async def test_valid_path_generates_and_validates_outreach(self):
        result = await self.execute()

        self.assertEqual(result["outcome"], "awaiting_approval")
        self.assertEqual(result["evidence_source_ids"], ["S01"])
        self.assertEqual(len(result["opportunities"]["accepted"]), 1)
        self.assertEqual(result["outreach_draft"]["subject"], "A platform discussion")
        self.generate_opportunities.assert_awaited_once()
        self.validate_opportunities.assert_awaited_once()
        self.generate_outreach.assert_awaited_once()
        self.validate_outreach.assert_awaited_once()

    async def test_insufficient_evidence_skips_all_generators(self):
        context = {
            **self.context,
            "input_snapshot": {
                "company": "Example Corp",
                "industry": "Software",
                "research_summary": "",
                "research_sources": [],
            },
        }

        result = await self.execute(context)

        self.assertEqual(result["outcome"], "insufficient_evidence")
        self.assertIsNone(result["outreach_draft"])
        self.generate_opportunities.assert_not_awaited()
        self.validate_opportunities.assert_not_awaited()
        self.generate_outreach.assert_not_awaited()
        self.validate_outreach.assert_not_awaited()

    async def test_no_accepted_opportunities_skips_outreach(self):
        self.validate_opportunities.return_value = {
            "accepted": [],
            "rejected": [{"opportunity_id": "opp-1", "reason": "unsupported"}],
        }

        result = await self.execute()

        self.assertEqual(result["outcome"], "insufficient_evidence")
        self.assertEqual(len(result["opportunities"]["rejected"]), 1)
        self.generate_outreach.assert_not_awaited()
        self.validate_outreach.assert_not_awaited()

    async def test_opportunity_generator_cannot_exceed_three_candidates(self):
        self.generate_opportunities.return_value = [{}, {}, {}, {}]

        with self.assertRaisesRegex(AgentWorkflowError, "output limit"):
            await self.execute()

        self.generate_outreach.assert_not_awaited()

    async def test_invalid_outreach_is_rejected_before_result(self):
        self.validate_outreach.return_value = {
            "valid": False,
            "findings": [{"code": "unsupported_claim"}],
        }

        with self.assertRaises(AgentWorkflowValidationError):
            await self.execute()

    async def test_missing_lead_context_fails_closed(self):
        context = {
            **self.context,
            "input_snapshot": {"company": "", "industry": "Software"},
        }

        with self.assertRaisesRegex(AgentWorkflowError, "missing lead context"):
            await self.execute(context)
