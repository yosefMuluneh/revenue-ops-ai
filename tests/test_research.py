from datetime import datetime, timezone
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock
from types import SimpleNamespace

from app.schemas.research import (
    ResearchClaim,
    ResearchQueryResult,
    ResearchSource,
    ResearchSynthesis,
)
from app.services.researcher import (
    ResearchGenerationError,
    ResearchService,
    ResearchUnavailableError,
)


def make_source(source_id="S01"):
    return ResearchSource(
        source_id=source_id,
        category="financials",
        title="Funding announcement",
        url="https://example.com/news",
        snippet="Example Co announced a funding round of $10 million.",
        published_at="Nov 20, 2026",
        retrieved_at=datetime.now(timezone.utc),
    )


def make_evidence_source(source_id, category, snippet, published_at="Nov 20, 2026"):
    return ResearchSource(
        source_id=source_id,
        category=category,
        title="Evidence record",
        url=f"https://example.com/{source_id.lower()}",
        snippet=snippet,
        published_at=published_at,
        retrieved_at=datetime.now(timezone.utc),
    )


class ResearchServiceTests(IsolatedAsyncioTestCase):
    def test_parse_sources_preserves_title_url_snippet_and_date(self):
        sources = ResearchService._parse_sources(
            "financials",
            {
                "organic": [
                    {
                        "title": "Company raises funding",
                        "link": "https://example.com/funding",
                        "snippet": "The company announced a funding round.",
                        "date": "Nov 20, 2026",
                    },
                    {"title": "Incomplete result", "link": "https://example.com"},
                ]
            },
        )

        self.assertEqual(len(sources), 1)
        self.assertEqual(sources[0].title, "Company raises funding")
        self.assertEqual(sources[0].url, "https://example.com/funding")
        self.assertEqual(sources[0].snippet, "The company announced a funding round.")
        self.assertEqual(sources[0].published_at, "Nov 20, 2026")
        self.assertIsNotNone(sources[0].retrieved_at.tzinfo)

    def test_parse_sources_normalizes_mojibake_in_source_metadata(self):
        sources = ResearchService._parse_sources(
            "strategy",
            {
                "organic": [
                    {
                        "title": "Fiveâyear partnership",
                        "link": "https://example.com/partnership",
                        "snippet": "The agreement includes a 24âhour support window Â· Details.",
                        "date": "Nov 20, 2026",
                    }
                ]
            },
        )

        self.assertEqual(sources[0].title, "Five-year partnership")
        self.assertEqual(
            sources[0].snippet,
            "The agreement includes a 24-hour support window · Details.",
        )
        self.assertNotIn("â", sources[0].snippet)
        self.assertNotIn("Â", sources[0].snippet)

    def test_structured_synthesis_renders_ascii_citations_deterministically(self):
        synthesis = ResearchSynthesis(
            financial_news_triggers=[
                ResearchClaim(
                    statement="Example Co announced a $10 million funding round.",
                    source_ids=["S01"],
                )
            ]
        )
        rendered = ResearchService._render_synthesis(synthesis)

        self.assertIn(
            "- Example Co announced a $10 million funding round. [S01]",
            rendered,
        )
        self.assertEqual(rendered.count("[S01]"), 1)
        self.assertIn("### Concise Summary", rendered)
        self.assertNotIn("ã", rendered)

    def test_statement_normalization_repairs_mojibake_and_typography(self):
        normalized = ResearchService._normalize_statement(
            "Revenue was $10â\u0080¯billion; the 24â\u0080\u0091hour outage "
            "affected cafÃ© operations."
        )

        self.assertEqual(
            normalized,
            "Revenue was $10 billion; the 24-hour outage affected café operations.",
        )
        self.assertTrue(normalized.isprintable())

    def test_statement_normalization_repairs_truncated_dash_mojibake(self):
        normalized = ResearchService._normalize_statement("Fiveâyear agreement")

        self.assertEqual(normalized, "Five-year agreement")

    def test_renderer_normalizes_model_text_before_returning_report(self):
        synthesis = ResearchSynthesis(
            financial_news_triggers=[
                ResearchClaim(
                    statement="Revenue was $10â\u0080¯billion.",
                    source_ids=["S01"],
                )
            ]
        )

        rendered = ResearchService._render_synthesis(synthesis)

        self.assertIn("- Revenue was $10 billion. [S01]", rendered)
        self.assertNotIn("â", rendered)
        self.assertNotIn("\u0080", rendered)

    def test_claim_support_requires_all_numeric_values_in_the_snippet(self):
        source = make_evidence_source(
            "S01",
            "financials",
            "Microsoft reported revenue of $92.28 billion for its first quarter "
            "of fiscal year 2027.",
        )

        self.assertTrue(
            ResearchService._claim_source_supports(
                "Microsoft reported revenue of $92.28 billion in Q1 FY2027.",
                source,
            )
        )
        self.assertFalse(
            ResearchService._claim_source_supports(
                "Microsoft reported revenue of $99.00 billion in Q1 FY2027.",
                source,
            )
        )

    def test_filter_rejects_quarter_attribution_found_only_in_source_title(self):
        source = ResearchSource(
            source_id="S03",
            category="financials",
            title="FY26 Q4 - Press Releases - Investor Relations",
            url="https://example.com/fy26-q4",
            snippet=(
                "Revenue was $331.8 billion and increased 18% "
                "(up 16% in constant currency)."
            ),
            published_at=None,
            retrieved_at=datetime.now(timezone.utc),
        )
        synthesis = ResearchSynthesis(
            financial_news_triggers=[
                ResearchClaim(
                    statement=(
                        "Microsoft's FY26 Q4 revenue was $331.8 billion, "
                        "an 18% increase."
                    ),
                    source_ids=["S03"],
                )
            ]
        )

        filtered = ResearchService._filter_synthesis(synthesis, [source])

        self.assertEqual(filtered.financial_news_triggers, [])

    def test_filter_rejects_annual_metric_mislabeled_as_quarterly_from_release_heading(self):
        source = ResearchSource(
            source_id="S01",
            category="financials",
            title="FY26 Q4 - Press Releases - Investor Relations",
            url="https://example.com/fy26-q4",
            snippet=(
                "Earnings Release FY26 Q4 · Revenue was $331.8 billion and increased "
                "18% · Operating income was $155.2 billion and increased 21%"
            ),
            published_at=None,
            retrieved_at=datetime.now(timezone.utc),
        )
        synthesis = ResearchSynthesis(
            financial_news_triggers=[
                ResearchClaim(
                    statement="Revenue was $331.8 billion in FY26 Q4, up 18% year-over-year.",
                    source_ids=["S01"],
                ),
                ResearchClaim(
                    statement="Operating income was $155.2 billion in FY26 Q4, up 21%.",
                    source_ids=["S01"],
                ),
            ]
        )

        filtered = ResearchService._filter_synthesis(synthesis, [source])

        self.assertEqual(filtered.financial_news_triggers, [])

    def test_filter_keeps_quarterly_metric_when_period_is_in_same_metric_clause(self):
        source = make_evidence_source(
            "S04",
            "financials",
            "The company reported revenue of $92.3 billion during Q1 and net income of $33.6 billion during Q1.",
        )
        synthesis = ResearchSynthesis(
            financial_news_triggers=[
                ResearchClaim(
                    statement="The company reported revenue of $92.3 billion during Q1.",
                    source_ids=["S04"],
                )
            ]
        )

        filtered = ResearchService._filter_synthesis(synthesis, [source])

        self.assertEqual(len(filtered.financial_news_triggers), 1)

    def test_filter_rejects_fiscal_year_inferred_only_from_source_title(self):
        source = ResearchSource(
            source_id="S05",
            category="financials",
            title="Microsoft 2026 Annual Report",
            url="https://example.com/annual-report",
            snippet="Revenue was $331.8 billion, up 18 percent year-over-year.",
            published_at=None,
            retrieved_at=datetime.now(timezone.utc),
        )
        synthesis = ResearchSynthesis(
            financial_news_triggers=[
                ResearchClaim(
                    statement="Microsoft revenue was $331.8 billion in FY26.",
                    source_ids=["S05"],
                )
            ]
        )

        filtered = ResearchService._filter_synthesis(synthesis, [source])

        self.assertEqual(filtered.financial_news_triggers, [])

    def test_filter_removes_historical_acquisitions_from_strategic_shifts(self):
        source = make_evidence_source(
            "S08",
            "strategy",
            "Microsoft announced in January 2022 that it would acquire "
            "Activision Blizzard for $68.7 billion.",
            published_at="November 2026",
        )
        synthesis = ResearchSynthesis(
            strategic_shifts=[
                ResearchClaim(
                    statement=(
                        "Microsoft announced in January 2022 that it would "
                        "acquire Activision Blizzard for $68.7 billion."
                    ),
                    source_ids=["S08"],
                )
            ]
        )

        filtered = ResearchService._filter_synthesis(synthesis, [source])

        self.assertEqual(filtered.strategic_shifts, [])

    def test_filter_removes_stock_valuation_multiples_from_financial_triggers(self):
        source = make_evidence_source(
            "S05",
            "financials",
            "Microsoft shares were trading at approximately 20 times earnings in July 2026.",
        )
        synthesis = ResearchSynthesis(
            financial_news_triggers=[
                ResearchClaim(
                    statement="Microsoft shares were trading at approximately 20 times earnings.",
                    source_ids=["S05"],
                )
            ]
        )

        filtered = ResearchService._filter_synthesis(synthesis, [source])

        self.assertEqual(filtered.financial_news_triggers, [])

    def test_filter_rejects_financial_source_older_than_365_days(self):
        source = make_evidence_source(
            "S04",
            "financials",
            "Microsoft revenue grew 12% in the fourth quarter of 2024.",
            published_at="Jan 29, 2025",
        )
        synthesis = ResearchSynthesis(
            financial_news_triggers=[
                ResearchClaim(
                    statement="Microsoft revenue grew 12% in the fourth quarter of 2024.",
                    source_ids=["S04"],
                )
            ]
        )

        filtered = ResearchService._filter_synthesis(synthesis, [source])

        self.assertEqual(filtered.financial_news_triggers, [])

    def test_filter_rejects_undated_financial_source(self):
        source = make_evidence_source(
            "S04",
            "financials",
            "Microsoft generated $100 billion in revenue over the full 2026 fiscal year.",
            published_at=None,
        )
        synthesis = ResearchSynthesis(
            financial_news_triggers=[
                ResearchClaim(
                    statement="Microsoft generated $100 billion in revenue over the full 2026 fiscal year.",
                    source_ids=["S04"],
                )
            ]
        )

        filtered = ResearchService._filter_synthesis(synthesis, [source])

        self.assertEqual(filtered.financial_news_triggers, [])

    def test_filter_rejects_share_price_and_all_time_high_commentary(self):
        source = make_evidence_source(
            "S02",
            "financials",
            "Microsoft's stock is close to its all-time high of $549.20, "
            "driven by strong revenue growth from Azure and AI partnerships.",
        )
        synthesis = ResearchSynthesis(
            financial_news_triggers=[
                ResearchClaim(
                    statement="Microsoft's stock is close to its all-time high of $549.20.",
                    source_ids=["S02"],
                ),
                ResearchClaim(
                    statement="The stock rise is driven by strong revenue growth from Azure and AI partnerships.",
                    source_ids=["S02"],
                ),
            ]
        )

        filtered = ResearchService._filter_synthesis(synthesis, [source])

        self.assertEqual(filtered.financial_news_triggers, [])
        self.assertEqual(filtered.concise_summary, [])

    def test_concise_summary_is_derived_only_from_accepted_claims(self):
        financial_source = make_evidence_source(
            "S01",
            "financials",
            "Microsoft reported revenue of $92.28 billion in Q1 FY2027.",
        )
        leadership_source = ResearchSource(
            source_id="S02",
            category="leadership",
            title="Leadership",
            url="https://www.microsoft.com/en-us/about/leadership",
            snippet="Satya Nadella. Chairman and Chief Executive Officer of Microsoft.",
            published_at=None,
            retrieved_at=datetime.now(timezone.utc),
        )
        rejected_source = make_evidence_source(
            "S03",
            "leadership",
            "Microsoft declared a Code Red initiative after a 24-hour outage.",
        )
        synthesis = ResearchSynthesis(
            financial_news_triggers=[
                ResearchClaim(
                    statement="Microsoft reported revenue of $92.28 billion in Q1 FY2027.",
                    source_ids=["S01"],
                )
            ],
            personalization_hooks=[
                ResearchClaim(
                    statement="Satya Nadella is Chairman and Chief Executive Officer of Microsoft.",
                    source_ids=["S02"],
                ),
                ResearchClaim(
                    statement="Microsoft declared a Code Red initiative after a 24-hour outage.",
                    source_ids=["S03"],
                ),
            ],
            concise_summary=[
                ResearchClaim(
                    statement="Microsoft declared a Code Red initiative after a 24-hour outage.",
                    source_ids=["S03"],
                )
            ],
        )

        filtered = ResearchService._filter_synthesis(
            synthesis,
            [financial_source, leadership_source, rejected_source],
        )

        summary_statements = [claim.statement for claim in filtered.concise_summary]
        self.assertEqual(len(summary_statements), 2)
        self.assertNotIn(
            "Microsoft declared a Code Red initiative after a 24-hour outage.",
            summary_statements,
        )
        self.assertEqual(
            summary_statements,
            [
                "Microsoft reported revenue of $92.28 billion in Q1 FY2027.",
                "Satya Nadella is Chairman and Chief Executive Officer of Microsoft.",
            ],
        )

    def test_filter_rejects_completed_wording_for_future_announcement(self):
        source = make_evidence_source(
            "S09",
            "strategy",
            "Microsoft Azure will become the first hyperscale cloud provider to deploy the technology.",
        )
        synthesis = ResearchSynthesis(
            strategic_shifts=[
                ResearchClaim(
                    statement="Microsoft Azure became the first hyperscale cloud provider to deploy the technology.",
                    source_ids=["S09"],
                )
            ]
        )

        filtered = ResearchService._filter_synthesis(synthesis, [source])

        self.assertEqual(filtered.strategic_shifts, [])

    def test_renderer_deduplicates_citations_embedded_in_model_statement(self):
        synthesis = ResearchSynthesis(
            concise_summary=[
                ResearchClaim(
                    statement="Microsoft revenue grew 12% in Q4 2024 (S01) [S01]",
                    source_ids=["S01"],
                )
            ]
        )

        rendered = ResearchService._render_synthesis(synthesis)

        self.assertIn("- Microsoft revenue grew 12% in Q4 2024 [S01]", rendered)
        self.assertEqual(rendered.count("[S01]"), 1)

    def test_filter_removes_stale_financial_publications(self):
        source = make_evidence_source(
            "S04",
            "financials",
            "Example Co reported revenue of $10 billion for the year.",
            published_at="December 2023",
        )
        synthesis = ResearchSynthesis(
            financial_news_triggers=[
                ResearchClaim(
                    statement="Example Co reported revenue of $10 billion for the year.",
                    source_ids=["S04"],
                )
            ]
        )

        filtered = ResearchService._filter_synthesis(synthesis, [source])

        self.assertEqual(filtered.financial_news_triggers, [])

    def test_filter_removes_stale_strategic_publications(self):
        source = make_evidence_source(
            "S05",
            "strategy",
            "Microsoft will upgrade its four datacenters near Zurich and Geneva with advanced AI infrastructure.",
            published_at="June 2, 2025",
        )
        synthesis = ResearchSynthesis(
            strategic_shifts=[
                ResearchClaim(
                    statement=(
                        "Microsoft will upgrade its four datacenters near Zurich "
                        "and Geneva with advanced AI infrastructure."
                    ),
                    source_ids=["S05"],
                )
            ]
        )

        filtered = ResearchService._filter_synthesis(synthesis, [source])

        self.assertEqual(filtered.strategic_shifts, [])

    def test_filter_keeps_recent_supported_partnership(self):
        source = make_evidence_source(
            "S06",
            "strategy",
            "Microsoft entered a strategic partnership with Commvault on June 24, 2026.",
        )
        synthesis = ResearchSynthesis(
            strategic_shifts=[
                ResearchClaim(
                    statement=(
                        "Microsoft entered a strategic partnership with "
                        "Commvault on June 24, 2026."
                    ),
                    source_ids=["S06"],
                )
            ]
        )

        filtered = ResearchService._filter_synthesis(synthesis, [source])

        self.assertEqual(len(filtered.strategic_shifts), 1)
        self.assertEqual(filtered.strategic_shifts[0].source_ids, ["S06"])

    def test_filter_removes_unrelated_personalization_hooks(self):
        source = make_evidence_source(
            "S15",
            "leadership",
            "Microsoft declared a Code Red initiative after a 24-hour outage.",
        )
        synthesis = ResearchSynthesis(
            personalization_hooks=[
                ResearchClaim(
                    statement=(
                        'Microsoft declared a "Code Red" initiative after '
                        "a 24-hour outage."
                    ),
                    source_ids=["S15"],
                )
            ]
        )

        filtered = ResearchService._filter_synthesis(synthesis, [source])

        self.assertEqual(filtered.personalization_hooks, [])

    def test_filter_rejects_signed_agreement_claim_when_source_only_says_will_adopt(self):
        source = make_evidence_source(
            "S09",
            "strategy",
            "Five-year agreement advances Manulife's priority; Manulife will adopt "
            "Microsoft's Frontier Suite and deploy AI tools.",
        )
        synthesis = ResearchSynthesis(
            strategic_shifts=[
                ResearchClaim(
                    statement=(
                        "Manulife signed a five-year agreement to adopt Microsoft's "
                        "Frontier Suite as part of its AI transformation."
                    ),
                    source_ids=["S09"],
                )
            ]
        )

        filtered = ResearchService._filter_synthesis(synthesis, [source])

        self.assertEqual(filtered.strategic_shifts, [])

    def test_filter_keeps_future_commitment_in_future_tense(self):
        source = make_evidence_source(
            "S09",
            "strategy",
            "Manulife will adopt Microsoft's Frontier Suite and deploy AI tools.",
        )
        synthesis = ResearchSynthesis(
            strategic_shifts=[
                ResearchClaim(
                    statement="Manulife will adopt Microsoft's Frontier Suite.",
                    source_ids=["S09"],
                )
            ]
        )

        filtered = ResearchService._filter_synthesis(synthesis, [source])

        self.assertEqual(len(filtered.strategic_shifts), 1)

    def test_filter_keeps_directly_supported_executive_role(self):
        source = make_evidence_source(
            "S11",
            "leadership",
            "Satya Nadella is Chairman and Chief Executive Officer of Microsoft.",
        )
        synthesis = ResearchSynthesis(
            personalization_hooks=[
                ResearchClaim(
                    statement=(
                        "Satya Nadella is Chairman and Chief Executive "
                        "Officer of Microsoft."
                    ),
                    source_ids=["S11"],
                )
            ]
        )

        filtered = ResearchService._filter_synthesis(synthesis, [source])

        self.assertEqual(len(filtered.personalization_hooks), 1)

    def test_filter_allows_undated_official_microsoft_leadership_directory(self):
        source = ResearchSource(
            source_id="S11",
            category="leadership",
            title="Leadership",
            url="https://www.microsoft.com/en-us/about/leadership",
            snippet=(
                "Satya Nadella. Chairman and Chief Executive Officer; "
                "Brad Smith. Vice Chair and President."
            ),
            published_at=None,
            retrieved_at=datetime.now(timezone.utc),
        )
        synthesis = ResearchSynthesis(
            personalization_hooks=[
                ResearchClaim(
                    statement=(
                        "Satya Nadella is Chairman and Chief Executive Officer "
                        "of Microsoft."
                    ),
                    source_ids=["S11"],
                )
            ]
        )

        filtered = ResearchService._filter_synthesis(synthesis, [source])

        self.assertEqual(len(filtered.personalization_hooks), 1)

    def test_filter_rejects_undated_unofficial_leadership_source(self):
        source = make_evidence_source(
            "S12",
            "leadership",
            "Satya Nadella is Chairman and Chief Executive Officer of Microsoft.",
            published_at=None,
        )
        synthesis = ResearchSynthesis(
            personalization_hooks=[
                ResearchClaim(
                    statement=(
                        "Satya Nadella is Chairman and Chief Executive Officer "
                        "of Microsoft."
                    ),
                    source_ids=["S12"],
                )
            ]
        )

        filtered = ResearchService._filter_synthesis(synthesis, [source])

        self.assertEqual(filtered.personalization_hooks, [])

    def test_filter_rejects_claim_when_cited_source_category_is_wrong(self):
        source = make_evidence_source(
            "S01",
            "financials",
            "Microsoft reported revenue of $92.28 billion in its first quarter.",
        )
        synthesis = ResearchSynthesis(
            strategic_shifts=[
                ResearchClaim(
                    statement="Microsoft reported revenue of $92.28 billion.",
                    source_ids=["S01"],
                )
            ]
        )

        filtered = ResearchService._filter_synthesis(synthesis, [source])

        self.assertEqual(filtered.strategic_shifts, [])

    def test_structured_synthesis_rejects_unknown_source_ids(self):
        content = (
            '{"financial_news_triggers": ['
            '{"statement": "Unsupported claim.", "source_ids": ["S99"]}]}'
        )
        with self.assertRaises(ResearchGenerationError):
            ResearchService._parse_synthesis(content, [make_source()])

    def test_structured_synthesis_rejects_malformed_json(self):
        with self.assertRaises(ResearchGenerationError):
            ResearchService._parse_synthesis("{not valid json", [make_source()])

    def test_structured_synthesis_rejects_claims_without_sources(self):
        content = (
            '{"financial_news_triggers": ['
            '{"statement": "Claim without evidence.", "source_ids": []}]}'
        )
        with self.assertRaises(ResearchGenerationError):
            ResearchService._parse_synthesis(content, [make_source()])

    async def test_partial_search_results_are_synthesized_and_preserved(self):
        service = ResearchService()
        source = make_source()
        service._search_google = AsyncMock(
            side_effect=[
                ResearchQueryResult(
                    category="financials",
                    query="company funding",
                    sources=[source],
                ),
                ResearchQueryResult(
                    category="strategy",
                    query="company strategy",
                    error="Search provider request failed after retries.",
                ),
                ResearchQueryResult(
                    category="leadership",
                    query="company leadership",
                    sources=[],
                    error="Search returned no usable organic results.",
                ),
            ]
        )
        service._synthesize = AsyncMock(return_value="Evidence-based summary")

        result = await service.perform_company_research("Example Co", "Software")

        self.assertEqual(result.summary, "Evidence-based summary")
        self.assertEqual(len(result.sources), 1)
        self.assertEqual(result.sources[0].url, "https://example.com/news")
        self.assertEqual(result.sources[0].source_id, "S01")
        service._synthesize.assert_awaited_once()

    async def test_all_searches_failing_does_not_call_llm(self):
        service = ResearchService()
        service._search_google = AsyncMock(
            side_effect=[
                ResearchQueryResult(
                    category=category,
                    query=f"Example Co {category}",
                    sources=[],
                    error="Search provider request failed.",
                )
                for category in ("financials", "strategy", "leadership")
            ]
        )
        service._synthesize = AsyncMock()

        with self.assertRaises(ResearchUnavailableError):
            await service.perform_company_research("Example Co", "Software")

        service._synthesize.assert_not_awaited()


    def test_filter_rejects_vague_latest_quarter_without_reporting_period(self):
        source = make_evidence_source(
            "S20",
            "financials",
            "The company's latest quarterly revenue rose 18.8% to $92.28 billion.",
        )
        synthesis = ResearchSynthesis(
            financial_news_triggers=[
                ResearchClaim(
                    statement="Revenue rose 18.8% to $92.28 billion in the latest quarter.",
                    source_ids=["S20"],
                )
            ]
        )

        filtered = ResearchService._filter_synthesis(synthesis, [source])

        self.assertEqual(filtered.financial_news_triggers, [])

    def test_filter_requires_period_to_be_explicit_in_claim_and_metric_clause(self):
        source = make_evidence_source(
            "S21",
            "financials",
            "Microsoft reported revenue of $92.28 billion in Q1 FY2027.",
        )
        vague_claim = ResearchSynthesis(
            financial_news_triggers=[
                ResearchClaim(
                    statement="Microsoft reported revenue of $92.28 billion.",
                    source_ids=["S21"],
                )
            ]
        )
        mismatched_claim = ResearchSynthesis(
            financial_news_triggers=[
                ResearchClaim(
                    statement="Microsoft reported revenue of $92.28 billion in Q2 FY2027.",
                    source_ids=["S21"],
                )
            ]
        )

        self.assertEqual(
            ResearchService._filter_synthesis(vague_claim, [source]).financial_news_triggers,
            [],
        )
        self.assertEqual(
            ResearchService._filter_synthesis(mismatched_claim, [source]).financial_news_triggers,
            [],
        )

    def test_filter_accepts_fiscal_year_context_from_preceding_snippet_sentence(self):
        source = make_evidence_source(
            "S25",
            "financials",
            "Microsoft's fiscal 2026 ended on June 30, 2026. "
            "Its annual report puts revenue at $331.8 billion, up 18%, "
            "and operating income at $155.2 billion.",
        )
        synthesis = ResearchSynthesis(
            financial_news_triggers=[
                ResearchClaim(
                    statement="Microsoft's FY2026 revenue was $331.8 billion, up 18%.",
                    source_ids=["S25"],
                )
            ]
        )

        filtered = ResearchService._filter_synthesis(synthesis, [source])

        self.assertEqual(len(filtered.financial_news_triggers), 1)

    def test_filter_accepts_explicit_fiscal_year_written_out_in_source(self):
        source = make_evidence_source(
            "S22",
            "financials",
            "Microsoft reported revenue of $92.28 billion in the first quarter of fiscal year 2027.",
        )
        synthesis = ResearchSynthesis(
            financial_news_triggers=[
                ResearchClaim(
                    statement="Microsoft reported revenue of $92.28 billion in Q1 FY2027.",
                    source_ids=["S22"],
                )
            ]
        )

        filtered = ResearchService._filter_synthesis(synthesis, [source])

        self.assertEqual(len(filtered.financial_news_triggers), 1)

    def test_filter_rejects_generic_internal_ai_framework_as_strategic_shift(self):
        source = make_evidence_source(
            "S23",
            "strategy",
            "Microsoft Digital is using a practical framework to measure the business value of its AI investments in the company's IT organization.",
        )
        synthesis = ResearchSynthesis(
            strategic_shifts=[
                ResearchClaim(
                    statement="Microsoft is using a practical framework to measure the business value of its AI investments in its IT organization.",
                    source_ids=["S23"],
                )
            ]
        )

        filtered = ResearchService._filter_synthesis(synthesis, [source])

        self.assertEqual(filtered.strategic_shifts, [])

    def test_filter_keeps_external_infrastructure_investment_as_strategic_shift(self):
        source = make_evidence_source(
            "S24",
            "strategy",
            "Microsoft will upgrade its four datacenters near Zurich and Geneva with advanced AI infrastructure.",
        )
        synthesis = ResearchSynthesis(
            strategic_shifts=[
                ResearchClaim(
                    statement="Microsoft will upgrade four datacenters near Zurich and Geneva with advanced AI infrastructure.",
                    source_ids=["S24"],
                )
            ]
        )

        filtered = ResearchService._filter_synthesis(synthesis, [source])

        self.assertEqual(len(filtered.strategic_shifts), 1)

    async def test_focused_strategy_fallback_recovers_material_partnership(self):
        source = make_evidence_source(
            "S06",
            "strategy",
            "EY and Microsoft expanded their partnership, pledging more than "
            "$1 billion over five years to help organizations scale AI.",
        )
        service = ResearchService()
        response = SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        content=(
                            '{"strategic_shifts": ['
                            '{"statement": "EY and Microsoft expanded their partnership, '
                            'pledging more than $1 billion over five years to help '
                            'organizations scale AI.", "source_ids": ["S06"]}]}'
                        )
                    )
                )
            ]
        )
        service.client.chat.completions.create = AsyncMock(return_value=response)

        claims = await service._synthesize_strategic_fallback(
            "Microsoft",
            "Technology",
            [source],
        )

        self.assertEqual(len(claims), 1)
        self.assertEqual(claims[0].source_ids, ["S06"])
        call_prompt = service.client.chat.completions.create.await_args.kwargs[
            "messages"
        ][0]["content"]
        self.assertIn("Review EVERY supplied strategy source", call_prompt)
        self.assertIn("more than $1 billion over five years", call_prompt)

    async def test_focused_strategy_fallback_returns_empty_without_strategy_sources(self):
        service = ResearchService()
        service.client.chat.completions.create = AsyncMock()

        claims = await service._synthesize_strategic_fallback(
            "Microsoft",
            "Technology",
            [make_source()],
        )

        self.assertEqual(claims, [])
        service.client.chat.completions.create.assert_not_awaited()

