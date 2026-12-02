from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock

from app.services.agent_run_handler import build_agent_run_handler
from app.services.agent_workflow import AgentWorkflowValidationError


class AgentRunHandlerTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.source = {
            "source_id": "S01",
            "category": "strategy",
            "title": "Example Corp platform launch",
            "url": "https://example.com/news",
            "snippet": (
                "Example Corp launched its new cloud analytics platform "
                "in November 2026."
            ),
            "published_at": "Nov 20, 2026",
            "retrieved_at": "2026-12-01T10:00:00+00:00",
        }
        self.context = {
            "run_id": "run-123",
            "lead_id": 42,
            "attempt": 1,
            "input_snapshot": {
                "company": "Example Corp",
                "industry": "Software",
                "research_summary": "Example Corp launched a cloud analytics platform.",
                "research_sources": [self.source],
            },
        }
        self.generator = AsyncMock()
        self.generator.generate_opportunities.return_value = [
            {
                "opportunity_id": "opp-1",
                "title": "Cloud analytics launch",
                "trigger": (
                    "Example Corp launched its new cloud analytics platform "
                    "in November 2026."
                ),
                "why_relevant": (
                    "This launch may create a timely discussion about analytics."
                ),
                "conversation_angle": (
                    "Ask how the company is approaching analytics adoption."
                ),
                "source_ids": ["S01"],
            }
        ]
        self.generator.generate_outreach.return_value = {
            "subject": "A question about your analytics launch",
            "body": (
                "Hello, I noticed that Example Corp launched its new cloud "
                "analytics platform in November 2026. Would you be open to "
                "a short discussion?"
            ),
            "claims": [
                {
                    "statement": (
                        "Example Corp launched its new cloud analytics platform "
                        "in November 2026."
                    ),
                    "source_ids": ["S01"],
                }
            ],
        }

    async def test_handler_connects_generators_and_real_validators(self):
        handler = build_agent_run_handler(self.generator)

        result = await handler(self.context)

        self.assertEqual(result["outcome"], "awaiting_approval")
        self.assertEqual(
            result["opportunities"]["accepted"][0]["source_ids"],
            ["S01"],
        )
        self.assertTrue(result["outreach_validation"]["valid"])
        self.generator.generate_opportunities.assert_awaited_once_with(
            {"company": "Example Corp", "industry": "Software"},
            [self.source],
        )
        self.generator.generate_outreach.assert_awaited_once()

    async def test_insufficient_snapshot_skips_generation(self):
        context = {
            **self.context,
            "input_snapshot": {
                "company": "Example Corp",
                "industry": "Software",
                "research_summary": "",
                "research_sources": [],
            },
        }
        handler = build_agent_run_handler(self.generator)

        result = await handler(context)

        self.assertEqual(result["outcome"], "insufficient_evidence")
        self.assertIsNone(result["outreach_draft"])
        self.generator.generate_opportunities.assert_not_awaited()
        self.generator.generate_outreach.assert_not_awaited()

    async def test_invalid_outreach_fails_closed(self):
        self.generator.generate_outreach.return_value = {
            "subject": "A question",
            "body": "Hello, we can solve your internal bottleneck.",
            "claims": [
                {
                    "statement": "Example Corp has an internal bottleneck.",
                    "source_ids": ["S01"],
                }
            ],
        }
        handler = build_agent_run_handler(self.generator)

        with self.assertRaises(AgentWorkflowValidationError):
            await handler(self.context)


if __name__ == "__main__":
    import unittest
    unittest.main()
