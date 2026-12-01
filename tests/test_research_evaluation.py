import unittest
from datetime import datetime, timezone

from app.schemas.research import CompanyResearchResult, ResearchSource
from app.evaluation.research import ExpectedFact, evaluate_research_result


def source(source_id, category, snippet):
    return ResearchSource(
        source_id=source_id,
        category=category,
        title="Benchmark evidence",
        url=f"https://example.com/{source_id.lower()}",
        snippet=snippet,
        published_at="Nov 20, 2026",
        retrieved_at=datetime.now(timezone.utc),
    )


class ResearchEvaluationTests(unittest.TestCase):
    def test_scores_supported_claims_citations_and_expected_facts(self):
        result = CompanyResearchResult(
            summary=(
                "### Financial & News Triggers\n"
                "- Acme reported revenue of $20 million in Q1 FY2026. [S01]\n\n"
                "### Strategic Shifts\n"
                "- Acme announced a partnership with Beta to launch a cloud product. [S02]\n\n"
                "### Personalization Hooks\n"
                "- Insufficient evidence in the retrieved snippets.\n\n"
                "### Concise Summary\n"
                "- Acme reported revenue of $20 million in Q1 FY2026. [S01]\n"
            ),
            sources=[
                source("S01", "financials", "Acme reported revenue of $20 million in Q1 FY2026."),
                source("S02", "strategy", "Acme announced a partnership with Beta to launch a cloud product."),
            ],
            query_results=[],
        )

        metrics = evaluate_research_result(
            result,
            case_id="supported-company",
            expected_facts=[
                ExpectedFact(
                    fact_id="revenue-q1",
                    section="Financial & News Triggers",
                    required_terms=("Acme", "revenue", "20 million", "Q1 FY2026"),
                ),
                ExpectedFact(
                    fact_id="beta-partnership",
                    section="Strategic Shifts",
                    required_terms=("Acme", "partnership", "Beta"),
                ),
            ],
        )

        self.assertEqual(metrics.claim_count, 2)
        self.assertEqual(metrics.cited_claim_count, 2)
        self.assertEqual(metrics.valid_citation_count, 2)
        self.assertEqual(metrics.grounded_claim_count, 2)
        self.assertEqual(metrics.matched_fact_count, 2)
        self.assertEqual(metrics.citation_coverage, 1.0)
        self.assertEqual(metrics.citation_validity, 1.0)
        self.assertEqual(metrics.claim_grounding_precision, 1.0)
        self.assertEqual(metrics.expected_fact_recall, 1.0)

    def test_detects_missing_invalid_and_unsupported_citations(self):
        result = CompanyResearchResult(
            summary=(
                "### Financial & News Triggers\n"
                "- Acme reported revenue of $99 million in Q1 FY2026. [S99]\n"
                "- Acme reported revenue of $20 million in Q1 FY2026.\n"
            ),
            sources=[
                source("S01", "financials", "Acme reported revenue of $20 million in Q1 FY2026.")
            ],
            query_results=[],
        )

        metrics = evaluate_research_result(result, case_id="citation-failures")

        self.assertEqual(metrics.claim_count, 2)
        self.assertEqual(metrics.cited_claim_count, 1)
        self.assertEqual(metrics.valid_citation_count, 0)
        self.assertEqual(metrics.grounded_claim_count, 0)
        self.assertEqual(metrics.citation_coverage, 0.5)
        self.assertEqual(metrics.citation_validity, 0.0)
        self.assertEqual(metrics.claim_grounding_precision, 0.0)

    def test_scores_expected_insufficient_evidence_behavior(self):
        result = CompanyResearchResult(
            summary=(
                "### Financial & News Triggers\n"
                "- Insufficient evidence in the retrieved snippets.\n\n"
                "### Strategic Shifts\n"
                "- Insufficient evidence in the retrieved snippets.\n"
            ),
            sources=[],
            query_results=[],
        )

        metrics = evaluate_research_result(
            result,
            case_id="empty-evidence",
            expect_insufficient_evidence=True,
        )

        self.assertEqual(metrics.claim_count, 0)
        self.assertTrue(metrics.insufficient_evidence_correct)
        self.assertEqual(metrics.claim_grounding_precision, 1.0)

    def test_rejects_wrong_category_as_grounding(self):
        result = CompanyResearchResult(
            summary=(
                "### Strategic Shifts\n"
                "- Acme announced a partnership with Beta. [S01]\n"
            ),
            sources=[
                source("S01", "financials", "Acme announced a partnership with Beta.")
            ],
            query_results=[],
        )

        metrics = evaluate_research_result(result, case_id="wrong-category")

        self.assertEqual(metrics.valid_citation_count, 1)
        self.assertEqual(metrics.grounded_claim_count, 0)


if __name__ == "__main__":
    unittest.main()
