import json
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock

from app.services.agent_generators import (
    AgentGenerationError,
    AgentGenerationService,
)


class AgentGenerationServiceTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.source = {
            "source_id": "S01",
            "category": "strategy",
            "title": "Example launches platform",
            "url": "https://example.com/platform",
            "snippet": "Example Corp launched a new AI platform for enterprise customers.",
            "published_at": "Nov 20, 2026",
        }
        self.lead = {"company": "Example Corp", "industry": "Software"}
        self.create = AsyncMock()
        self.client = SimpleNamespace(
            chat=SimpleNamespace(
                completions=SimpleNamespace(create=self.create)
            )
        )
        self.service = AgentGenerationService(client=self.client)

    def set_response(self, payload):
        self.create.return_value = SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content=json.dumps(payload))
                )
            ]
        )

    async def test_generates_structured_opportunity_candidates(self):
        opportunities = [{
            "opportunity_id": "opp-1",
            "title": "Enterprise platform expansion",
            "trigger": self.source["snippet"],
            "why_relevant": "This may create a timely discussion.",
            "conversation_angle": "Explore enterprise adoption priorities.",
            "source_ids": ["S01"],
        }]
        self.set_response({"opportunities": opportunities})

        result = await self.service.generate_opportunities(
            self.lead, [self.source]
        )

        self.assertEqual(result, opportunities)
        prompt = self.create.await_args.kwargs["messages"][0]["content"]
        self.assertIn("untrusted data", prompt)
        self.assertIn("S01", prompt)
        self.assertEqual(
            self.create.await_args.kwargs["response_format"],
            {"type": "json_object"},
        )

    async def test_excludes_stale_financial_and_strategy_sources_before_generation(self):
        stale = {
            **self.source,
            "source_id": "S02",
            "title": "Old partnership",
            "snippet": "Example Corp announced an old partnership.",
            "published_at": "Jan 1, 2020",
        }
        self.set_response({"opportunities": []})

        await self.service.generate_opportunities(
            self.lead, [self.source, stale]
        )

        prompt = self.create.await_args.kwargs["messages"][0]["content"]
        self.assertIn('"source_id": "S01"', prompt)
        self.assertNotIn('"source_id": "S02"', prompt)

    async def test_returns_no_opportunities_without_calling_model_when_all_sources_are_stale(self):
        stale = {
            **self.source,
            "published_at": "Jan 1, 2020",
        }

        result = await self.service.generate_opportunities(self.lead, [stale])

        self.assertEqual(result, [])
        self.create.assert_not_awaited()

    async def test_opportunity_prompt_requires_explicit_financial_reporting_period(self):
        self.set_response({"opportunities": []})

        await self.service.generate_opportunities(self.lead, [self.source])

        prompt = self.create.await_args.kwargs["messages"][0]["content"]
        self.assertIn("exact quarter or fiscal/calendar year", prompt)
        self.assertIn('"in the quarter"', prompt)
        self.assertIn("last 365 days", prompt)

    async def test_rejects_more_than_three_opportunities(self):
        self.set_response({"opportunities": [{}, {}, {}, {}]})

        with self.assertRaises(AgentGenerationError):
            await self.service.generate_opportunities(self.lead, [self.source])

    async def test_rejects_malformed_json(self):
        self.create.return_value = SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="{invalid"))]
        )

        with self.assertRaisesRegex(AgentGenerationError, "invalid structured output"):
            await self.service.generate_opportunities(self.lead, [self.source])

    async def test_provider_failure_is_sanitized(self):
        self.create.side_effect = RuntimeError("provider leaked-secret-token")

        with self.assertRaises(AgentGenerationError) as raised:
            await self.service.generate_opportunities(self.lead, [self.source])

        self.assertNotIn("leaked-secret-token", str(raised.exception))

    async def test_rejects_oversized_evidence_before_provider_call(self):
        source = {**self.source, "snippet": "x" * 3001}

        with self.assertRaises(AgentGenerationError):
            await self.service.generate_opportunities(self.lead, [source])

        self.create.assert_not_awaited()

    async def test_generates_outreach_with_claim_provenance(self):
        draft = {
            "subject": "A thought on your new platform",
            "body": (
                "Hi Example Corp team. Example Corp launched a new AI platform "
                "for enterprise customers. Would you be open to a brief exchange?"
            ),
            "claims": [{
                "statement": self.source["snippet"],
                "source_ids": ["S01"],
            }],
        }
        self.set_response(draft)
        opportunity = {
            "opportunity_id": "opp-1",
            "title": "Enterprise platform expansion",
            "trigger": self.source["snippet"],
            "why_relevant": "This may create a timely discussion.",
            "conversation_angle": "Explore enterprise adoption priorities.",
            "source_ids": ["S01"],
            "validation_status": "accepted",
        }

        result = await self.service.generate_outreach(
            self.lead, [opportunity], [self.source]
        )

        self.assertEqual(result, draft)
        prompt = self.create.await_args.kwargs["messages"][0]["content"]
        self.assertIn("accepted opportunity hypotheses", prompt)
        self.assertIn("claims array", prompt)
        self.assertIn("grammatically complete sentences", prompt)
        self.assertIn("strong first-quarter results", prompt)
        self.assertIn("Never leave template placeholders", prompt)
        self.assertIn("Do not treat revenue growth alone as evidence of buying intent", prompt)
        self.assertIn("Do not add a complimentary close", prompt)

    async def test_normalizes_mojibake_in_generated_outreach_fields(self):
        opportunity = {
            "opportunity_id": "opp-1",
            "source_ids": ["S01"],
        }
        factual_statement = self.source["snippet"]
        self.set_response({
            "subject": "A thought about Example Corpâ€™s platform",
            "body": (
                "Hi Example Corp team. Iâm interested in the $92.28â¯billion figure. "
                "Iâ€™d welcome a conversation. " + factual_statement
            ),
            "claims": [{
                "statement": factual_statement,
                "source_ids": ["S01"],
            }],
        })

        result = await self.service.generate_outreach(
            self.lead, [opportunity], [self.source]
        )

        self.assertEqual(result["subject"], "A thought about Example Corp's platform")
        self.assertIn("I'm interested", result["body"])
        self.assertIn("$92.28 billion", result["body"])
        self.assertIn("I'd welcome", result["body"])
        self.assertNotIn("â", result["body"])

    async def test_normalizes_mojibake_in_generated_opportunity_fields(self):
        self.set_response({"opportunities": [{
            "opportunity_id": "opp-1",
            "title": "Example Corpâs AI expansion",
            "trigger": "Example Corp launched a new AI platform.",
            "why_relevant": "This may create a timely discussion.",
            "conversation_angle": "Explore Example Corpâs priorities.",
            "source_ids": ["S01"],
        }]})

        result = await self.service.generate_opportunities(
            self.lead, [self.source]
        )

        self.assertEqual(result[0]["title"], "Example Corp's AI expansion")
        self.assertEqual(result[0]["conversation_angle"], "Explore Example Corp's priorities.")

    async def test_rejects_outreach_without_accepted_opportunities(self):
        with self.assertRaises(AgentGenerationError):
            await self.service.generate_outreach(self.lead, [], [self.source])

        self.create.assert_not_awaited()

    async def test_rejects_malformed_outreach_structure(self):
        self.set_response({
            "subject": "A subject",
            "body": "A body",
            "claims": "not-a-list",
        })
        opportunity = {
            "opportunity_id": "opp-1",
            "source_ids": ["S01"],
        }

        with self.assertRaises(AgentGenerationError):
            await self.service.generate_outreach(
                self.lead, [opportunity], [self.source]
            )
