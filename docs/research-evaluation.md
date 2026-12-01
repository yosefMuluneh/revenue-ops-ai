# Research evaluation

Stage 4 provides a deterministic, offline evaluation path for company research
reports. It does not call an LLM, web search provider, LangSmith, or PostgreSQL.

## Metrics

The evaluator is available from `app.evaluation.research`:

- **Citation coverage:** proportion of extracted factual claims with at least
  one citation.
- **Citation validity:** proportion of citation references that resolve to a
  source record included in the research result.
- **Claim-grounding precision:** proportion of claims with at least one cited
  source in the expected category whose snippet passes the research service's
  conservative lexical and numeric support check.
- **Expected-fact recall:** proportion of benchmark facts whose required terms
  appear in a claim in the expected report section.
- **Insufficient-evidence behavior:** confirms that a case expected to have no
  usable evidence emits no factual bullet claims.

The concise-summary section is excluded from claim counts because it repeats
claims from the three evidence sections. Benchmark aggregate metrics are
weighted by total claims, citations, or expected facts across cases; empty
evidence cases therefore do not inflate the averages.

## Run the version-controlled benchmark

From the repository root in Windows PowerShell:

```powershell
uv run python -m app.evaluation
```

The command prints a JSON report containing per-case results, aggregate
metrics, configured thresholds, and any violations. It exits with:

- `0` when all regression thresholds pass.
- `1` when a metric or insufficient-evidence regression fails.
- `2` when the dataset or its configuration is invalid.

To evaluate a separate dataset:

```powershell
uv run python -m app.evaluation --dataset evals/research/benchmark.json
```

## Benchmark dataset

The versioned dataset is `evals/research/benchmark.json`. Each case contains
a stable `case_id`, a rendered report, source records, optional expected facts,
and an optional insufficient-evidence expectation. Expected facts specify
distinctive required terms and the report section in which they must appear.

The current dataset contains two **synthetic smoke/regression cases**:
one with supported financial and strategic claims, and one with no usable
evidence. They validate evaluator mechanics and protect basic behavior; they
are not a representative measure of production research quality.

Thresholds are configured in the dataset on a 0–1 scale. The initial thresholds
are intentionally strict for this controlled synthetic fixture. Do not treat
them as calibrated production targets or lower them simply to make a failing
run pass.

## Tests

```powershell
uv run python -m unittest tests.test_research_evaluation tests.test_research_evaluation_runner -v
uv run python -m unittest discover -s tests -t . -v
```

The tests use fixed synthetic evidence and are reproducible without provider
credentials or network access.

## Limitations and next steps

These are engineering metrics, not proof that automated checks establish
truth. Lexical overlap can miss paraphrases and can occasionally accept a
semantically wrong claim. Expected-fact matching is exact normalized-term
coverage, not semantic equivalence. The benchmark currently has only two
synthetic cases and does not yet test live provider behavior, source freshness
across time, broad company/industry diversity, or nuanced semantic entailment.

The next evaluation increment should curate reviewed real-world examples,
include adversarial unsupported claims and paraphrases, document expected
answers with source provenance, and establish thresholds from measured
baseline performance. Human review remains necessary for semantic quality.
