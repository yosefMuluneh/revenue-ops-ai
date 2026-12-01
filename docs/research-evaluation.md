# Research evaluation

Stage 4 introduces a deterministic, offline evaluator for the company research
reports returned by `ResearchService`. It does not call an LLM, web search
provider, LangSmith, or PostgreSQL.

## What it measures

The evaluator is available from `app.evaluation.research`:

- **Citation coverage:** proportion of extracted factual claims with at least
  one citation.
- **Citation validity:** proportion of citation references that resolve to a
  source record included in the research result.
- **Claim grounding precision:** proportion of claims with at least one cited
  source in the expected category whose snippet passes the research service's
  conservative lexical and numeric support check.
- **Expected-fact recall:** proportion of benchmark facts whose required terms
  appear in a claim in the expected report section.
- **Insufficient-evidence behavior:** for a benchmark case expected to have no
  usable evidence, confirms that no factual bullet claims were emitted.

The evaluator intentionally excludes the concise-summary section from claim
counts because it repeats claims from the three evidence sections.

## Example

```python
from app.evaluation.research import ExpectedFact, evaluate_research_result

metrics = evaluate_research_result(
    research_result,
    case_id="acme-q1",
    expected_facts=[
        ExpectedFact(
            fact_id="q1-revenue",
            section="Financial & News Triggers",
            required_terms=("Acme", "revenue", "20 million", "Q1 FY2026"),
        )
    ],
)
print(metrics.to_dict())
```

`research_result` is the `CompanyResearchResult` returned by
`ResearchService.perform_company_research()`.

## Run the evaluation tests

From the repository root in Windows PowerShell:

```powershell
uv run python -m unittest tests.test_research_evaluation -v
uv run python -m unittest discover -s tests -t . -v
```

These tests use synthetic, fixed evidence and are reproducible without provider
credentials or network access.

## Interpreting results and limitations

These are engineering metrics, not a claim that automated checks establish
truth. Lexical overlap can miss paraphrases and can occasionally accept a
claim that is semantically wrong. Expected-fact term matching is deliberately
simple and should use distinctive terms. A high score does not replace source
inspection or human review.

Use a fixed, version-controlled set of benchmark cases and compare metric
changes across code/model/prompt revisions. Do not tune production filters only
to maximize this benchmark. Future evaluation work should add a curated
real-world benchmark, regression thresholds, and optional human-reviewed
semantic judgments while keeping deterministic checks as the baseline.
