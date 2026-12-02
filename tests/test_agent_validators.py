from unittest import TestCase

from app.services.agent_validators import (
    validate_opportunities,
    validate_outreach_draft,
)


class AgentEvidenceValidatorTests(TestCase):
    def setUp(self):
        self.sources = [
            {
                "source_id": "S01",
                "category": "strategy",
                "title": "Example launches platform",
                "url": "https://example.com/platform",
                "snippet": "Example Corp launched a new AI platform for enterprise customers.",
                "published_at": "Nov 20, 2026",
            }
        ]
        self.candidate = {
            "opportunity_id": "opp-1",
            "title": "Enterprise platform expansion",
            "trigger": "Example Corp launched a new AI platform for enterprise customers.",
            "why_relevant": "This may create a timely discussion about enterprise adoption.",
            "conversation_angle": "Explore how the platform roadmap affects enterprise workflows.",
            "source_ids": ["S01"],
        }

    def test_accepts_opportunity_with_supported_current_strategy_trigger(self):
        result = validate_opportunities([self.candidate], self.sources)

        self.assertEqual(len(result["accepted"]), 1)
        self.assertEqual(result["accepted"][0]["validation_status"], "accepted")
        self.assertEqual(result["accepted"][0]["source_ids"], ["S01"])
        self.assertEqual(result["rejected"], [])

    def test_accepts_equivalent_abbreviated_billion_amount(self):
        sources = [{
            "source_id": "S07",
            "category": "strategy",
            "title": "EY and Microsoft to invest over $1bn",
            "url": "https://example.com/ey-microsoft",
            "snippet": (
                "EY and Microsoft have expanded their partnership, pledging "
                "more than $1bn over five years to help organisations scale AI."
            ),
            "published_at": "May 22, 2026",
        }]
        candidate = {
            **self.candidate,
            "trigger": (
                "EY and Microsoft have pledged more than $1 billion over five "
                "years to help organisations scale AI."
            ),
            "source_ids": ["S07"],
        }

        result = validate_opportunities([candidate], sources)

        self.assertEqual(len(result["accepted"]), 1)
        self.assertEqual(result["rejected"], [])

    def test_rejects_financial_amount_with_mismatched_scale(self):
        sources = [{
            "source_id": "S07",
            "category": "strategy",
            "title": "EY and Microsoft to invest over $1bn",
            "url": "https://example.com/ey-microsoft",
            "snippet": (
                "EY and Microsoft have expanded their partnership, pledging "
                "more than $1bn over five years to help organisations scale AI."
            ),
            "published_at": "May 22, 2026",
        }]
        candidate = {
            **self.candidate,
            "trigger": (
                "EY and Microsoft have pledged more than $1 million over five "
                "years to help organisations scale AI."
            ),
            "source_ids": ["S07"],
        }

        result = validate_opportunities([candidate], sources)

        self.assertEqual(result["accepted"], [])
        self.assertIn(
            "trigger_not_supported_by_source",
            result["rejected"][0]["reasons"],
        )

    def test_rejects_opportunity_that_infers_vendor_demand_from_evidence(self):
        financial_source = {
            **self.sources[0],
            "category": "financials",
            "title": "Example Corp reports revenue growth",
            "snippet": "Example Corp fiscal first-quarter revenue rose 19% to $92.28 billion.",
        }
        candidate = {
            **self.candidate,
            "trigger": financial_source["snippet"],
            "why_relevant": "The result creates potential interest in expanding enterprise engagements.",
            "conversation_angle": "Ask where external vendors could contribute to further growth.",
        }

        result = validate_opportunities([candidate], [financial_source])

        self.assertEqual(result["accepted"], [])
        self.assertIn(
            "unsupported_commercial_inference",
            result["rejected"][0]["reasons"],
        )

    def test_rejects_outreach_that_suggests_unsupported_vendor_demand(self):
        statement = self.candidate["trigger"]
        draft = {
            "subject": "A thought on your new platform",
            "body": (
                "Hi Example Corp team. " + statement
                + " I wonder whether external vendors could help accelerate adoption."
            ),
            "claims": [{"statement": statement, "source_ids": ["S01"]}],
        }

        result = validate_outreach_draft(draft, [self.candidate], self.sources)

        self.assertFalse(result["valid"])
        self.assertIn(
            "unsupported_commercial_inference",
            [item["code"] for item in result["findings"]],
        )

    def test_rejected_opportunity_includes_candidate_details_and_source_checks(self):
        candidate = {
            **self.candidate,
            "why_relevant": (
                "The initiative creates potential collaboration points for "
                "technology and consulting firms."
            ),
        }

        result = validate_opportunities([candidate], self.sources)

        self.assertEqual(result["accepted"], [])
        rejected = result["rejected"][0]
        self.assertEqual(rejected["trigger"], candidate["trigger"])
        self.assertEqual(rejected["why_relevant"], candidate["why_relevant"])
        self.assertEqual(rejected["conversation_angle"], candidate["conversation_angle"])
        self.assertEqual(
            rejected["source_checks"],
            [{"source_id": "S01", "supported": True, "reason": None}],
        )
        self.assertIn("unsupported_commercial_inference", rejected["reasons"])

    def test_rejects_unknown_source_id(self):
        candidate = {**self.candidate, "source_ids": ["S99"]}

        result = validate_opportunities([candidate], self.sources)

        self.assertEqual(result["accepted"], [])
        self.assertIn("unknown_source_id", result["rejected"][0]["reasons"])
        self.assertEqual(
            result["rejected"][0]["source_checks"],
            [{"source_id": "S99", "supported": False, "reason": "unknown_source_id"}],
        )

    def test_rejects_trigger_not_supported_by_source(self):
        candidate = {
            **self.candidate,
            "trigger": "Example Corp acquired a competitor for 900 million dollars.",
        }

        result = validate_opportunities([candidate], self.sources)

        self.assertEqual(result["accepted"], [])
        self.assertIn(
            "trigger_not_supported_by_source",
            result["rejected"][0]["reasons"],
        )

    def test_rejects_stale_or_undated_strategy_source(self):
        sources = [{**self.sources[0], "published_at": None}]

        result = validate_opportunities([self.candidate], sources)

        self.assertEqual(result["accepted"], [])
        self.assertIn(
            "trigger_not_supported_by_source",
            result["rejected"][0]["reasons"],
        )

    def test_accepts_draft_claim_only_when_it_uses_accepted_evidence(self):
        opportunities = [self.candidate]
        statement = self.candidate["trigger"]
        draft = {
            "subject": "A thought on your new platform",
            "body": f"Hello team. {statement} I would welcome a conversation.",
            "claims": [{"statement": statement, "source_ids": ["S01"]}],
        }

        result = validate_outreach_draft(draft, opportunities, self.sources)

        self.assertTrue(result["valid"])
        self.assertEqual(result["validated_claim_count"], 1)

    def test_rejects_draft_claim_using_source_outside_accepted_opportunities(self):
        opportunities = [{**self.candidate, "source_ids": []}]
        statement = self.candidate["trigger"]
        draft = {
            "subject": "A thought on your new platform",
            "body": statement,
            "claims": [{"statement": statement, "source_ids": ["S01"]}],
        }

        result = validate_outreach_draft(draft, opportunities, self.sources)

        self.assertFalse(result["valid"])
        self.assertIn(
            "claim_0_source_not_from_accepted_opportunity",
            [item["code"] for item in result["findings"]],
        )

    def test_rejects_unsupported_draft_claim(self):
        statement = "Example Corp has a severe operational bottleneck."
        draft = {
            "subject": "A thought on your operations",
            "body": statement,
            "claims": [{"statement": statement, "source_ids": ["S01"]}],
        }

        result = validate_outreach_draft(draft, [self.candidate], self.sources)

        self.assertFalse(result["valid"])
        self.assertIn(
            "claim_0_unsupported",
            [item["code"] for item in result["findings"]],
        )

    def test_rejects_claim_not_present_in_email_body(self):
        draft = {
            "subject": "A thought on your new platform",
            "body": "Hello team. I would welcome a conversation.",
            "claims": [
                {
                    "statement": self.candidate["trigger"],
                    "source_ids": ["S01"],
                }
            ],
        }

        result = validate_outreach_draft(draft, [self.candidate], self.sources)

        self.assertFalse(result["valid"])
        self.assertIn(
            "claim_0_not_in_body",
            [item["code"] for item in result["findings"]],
        )

    def test_rejects_unresolved_template_placeholder(self):
        draft = {
            "subject": "A thought on your new platform",
            "body": (
                "Hi Example Corp team. " + self.candidate["trigger"]
                + " Best regards, [Your Name]"
            ),
            "claims": [{
                "statement": self.candidate["trigger"],
                "source_ids": ["S01"],
            }],
        }

        result = validate_outreach_draft(draft, [self.candidate], self.sources)

        self.assertFalse(result["valid"])
        self.assertIn(
            "unresolved_template_placeholder",
            [item["code"] for item in result["findings"]],
        )

    def test_rejects_mojibake_in_subject_or_body(self):
        statement = self.candidate["trigger"]
        draft = {
            "subject": "A thought about Example Corpâs platform",
            "body": "Hi Example Corp team. Iâm reaching out. " + statement,
            "claims": [{"statement": statement, "source_ids": ["S01"]}],
        }

        result = validate_outreach_draft(draft, [self.candidate], self.sources)

        self.assertFalse(result["valid"])
        codes = [item["code"] for item in result["findings"]]
        self.assertIn("subject_text_not_normalized", codes)
        self.assertIn("body_text_not_normalized", codes)

    def test_rejects_incomplete_email_signoff(self):
        statement = self.candidate["trigger"]
        draft = {
            "subject": "A thought on your new platform",
            "body": (
                "Hi Example Corp team. " + statement
                + "\nWould you be open to a brief conversation?\n\nBest regards,"
            ),
            "claims": [{"statement": statement, "source_ids": ["S01"]}],
        }

        result = validate_outreach_draft(draft, [self.candidate], self.sources)

        self.assertFalse(result["valid"])
        self.assertIn(
            "incomplete_email_signoff",
            [item["code"] for item in result["findings"]],
        )

    def test_rejects_malformed_congratulatory_construction(self):
        draft = {
            "subject": "Strong first-quarter results",
            "body": (
                "Congratulations on Example Corp's revenue rose 19% this quarter. "
                + self.candidate["trigger"]
            ),
            "claims": [{
                "statement": self.candidate["trigger"],
                "source_ids": ["S01"],
            }],
        }

        result = validate_outreach_draft(draft, [self.candidate], self.sources)

        self.assertFalse(result["valid"])
        self.assertIn(
            "awkward_congratulatory_construction",
            [item["code"] for item in result["findings"]],
        )

    def test_rejects_inferred_budget_availability_from_revenue_growth(self):
        financial_source = {
            **self.sources[0],
            "category": "financials",
            "title": "Example Corp reports revenue growth",
            "snippet": "Example Corp fiscal first-quarter revenue rose 19% to $92.28 billion.",
        }
        candidate = {
            **self.candidate,
            "trigger": financial_source["snippet"],
            "why_relevant": (
                "Strong top-line growth indicates healthy cash flow and potential "
                "budget availability for further technology investments."
            ),
        }

        result = validate_opportunities([candidate], [financial_source])

        self.assertEqual(result["accepted"], [])
        self.assertIn(
            "unsupported_commercial_inference",
            result["rejected"][0]["reasons"],
        )

    def test_rejects_inferred_coproduction_or_gotomarket_access_from_partnership(self):
        strategy_source = {
            **self.sources[0],
            "snippet": (
                "Example Corp and Acme launched a partnership to accelerate "
                "enterprise AI adoption."
            ),
        }
        candidate = {
            **self.candidate,
            "trigger": strategy_source["snippet"],
            "why_relevant": (
                "The sizable joint investment creates a platform for co-selling "
                "AI solutions and services."
            ),
            "conversation_angle": (
                "Could we access joint go-to-market resources through this initiative?"
            ),
        }

        result = validate_opportunities([candidate], [strategy_source])

        self.assertEqual(result["accepted"], [])
        self.assertIn(
            "unsupported_commercial_inference",
            result["rejected"][0]["reasons"],
        )

    def test_rejects_opportunity_that_assumes_additional_expertise_is_wanted(self):
        strategy_source = {
            **self.sources[0],
            "snippet": (
                "Example Corp and Acme launched a global initiative to accelerate "
                "AI adoption across enterprise customers."
            ),
        }
        candidate = {
            **self.candidate,
            "trigger": strategy_source["snippet"],
            "why_relevant": (
                "The initiative creates potential collaboration points for "
                "technology and consulting firms."
            ),
            "conversation_angle": (
                "Ask where additional expertise might be valuable."
            ),
        }

        result = validate_opportunities([candidate], [strategy_source])

        self.assertEqual(result["accepted"], [])
        self.assertIn(
            "unsupported_commercial_inference",
            result["rejected"][0]["reasons"],
        )

    def test_rejects_outreach_that_implies_demand_for_additional_expertise(self):
        statement = self.candidate["trigger"]
        draft = {
            "subject": "Exploring your AI initiative",
            "body": (
                "Hi Example Corp team. " + statement
                + " Where might additional expertise add value as you scale AI?"
            ),
            "claims": [{"statement": statement, "source_ids": ["S01"]}],
        }

        result = validate_outreach_draft(draft, [self.candidate], self.sources)

        self.assertFalse(result["valid"])
        self.assertIn(
            "unsupported_commercial_inference",
            [item["code"] for item in result["findings"]],
        )

    def test_rejects_outreach_that_assumes_access_to_partnership_resources(self):
        statement = self.candidate["trigger"]
        draft = {
            "subject": "Exploring your AI initiative",
            "body": (
                "Hi Example Corp team. " + statement
                + " Could we explore how this initiative could be leveraged to "
                "accelerate our own AI roadmap or access joint go-to-market resources?"
            ),
            "claims": [{"statement": statement, "source_ids": ["S01"]}],
        }

        result = validate_outreach_draft(draft, [self.candidate], self.sources)

        self.assertFalse(result["valid"])
        self.assertIn(
            "unsupported_commercial_inference",
            [item["code"] for item in result["findings"]],
        )



    def test_rejects_budgeting_space_and_resource_allocation_inference(self):
        financial_source = {
            **self.sources[0],
            "category": "financials",
            "title": "Example Corp reports revenue growth",
            "snippet": "Example Corp fiscal first-quarter revenue rose 19% to $92.28 billion.",
        }
        candidate = {
            **self.candidate,
            "trigger": financial_source["snippet"],
            "why_relevant": (
                "Strong top-line growth may create budgeting space for complementary solutions."
            ),
            "conversation_angle": (
                "How are you planning to allocate resources to leverage the company's offerings?"
            ),
        }

        result = validate_opportunities([candidate], [financial_source])

        self.assertEqual(result["accepted"], [])
        self.assertIn(
            "unsupported_commercial_inference",
            result["rejected"][0]["reasons"],
        )

    def test_rejects_inferred_consulting_demand_and_partnership_resource_benefit(self):
        strategy_source = {
            **self.sources[0],
            "snippet": (
                "Example Corp and Acme launched a global initiative to accelerate "
                "AI adoption across enterprise customers."
            ),
        }
        statement = strategy_source["snippet"]
        draft = {
            "subject": "Discussing your AI initiative",
            "body": (
                "Hi Example Corp team. " + statement
                + " This could drive demand for consulting, implementation, or "
                "data-centric solutions. Would your team benefit from the "
                "partnership's resources?"
            ),
            "claims": [{"statement": statement, "source_ids": ["S01"]}],
        }

        result = validate_outreach_draft(draft, [self.candidate], [strategy_source])

        self.assertFalse(result["valid"])
        self.assertIn(
            "unsupported_commercial_inference",
            [item["code"] for item in result["findings"]],
        )
