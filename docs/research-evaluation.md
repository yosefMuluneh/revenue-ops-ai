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

The current dataset (version 1.1.0) contains eight **synthetic regression
fixtures**: supported financial and strategic claims, an insufficient-evidence
case, a supported paraphrase, and adversarial cases for an incorrect financial
amount, an incorrect reporting period, future intent misrepresented as a
completed event, stale strategic evidence, and a wrong-category citation.

Each case can declare exact `expected_metrics`. The runner compares actual
per-case results with those expectations and fails if a regression occurs.
Expected facts can also identify their supporting source IDs; fact matching
requires each configured phrase to appear contiguously in the report claim and
the expected source IDs to be cited.

Aggregate thresholds are configured on a 0–1 scale. The grounding-precision
threshold of 0.375 reflects the deliberately mixed positive/adversarial fixture
set; it is not a target for production research quality. The exact per-case
expectations are the primary regression gates. Do not treat aggregate fixture
scores as calibrated production metrics or lower thresholds simply to make a
failing run pass.

## Tests

```powershell
uv run python -m unittest tests.test_research_evaluation tests.test_research_evaluation_runner -v
uv run python -m unittest discover -s tests -t . -v
```

The tests use fixed synthetic evidence and are reproducible without provider
credentials or network access.

## Limitations and next steps

These are engineering metrics, not proof that automated checks establish
truth. Claim grounding reuses the research service's conservative lexical and
numeric support check, plus financial-period, source-freshness, strategic event
status, and report-section/category checks. This remains heuristic validation,
not semantic entailment. Phrase-based expected-fact matching can still miss
valid paraphrases and should be reviewed when benchmark cases are authored.

The fixtures use controlled synthetic evidence and `example.com` URLs; they do
not claim to be externally verified company research. They test deterministic
failure modes without network access. A subsequent benchmark increment should
add human-reviewed public-source examples with archived source snippets,
publication dates, expected claims, source provenance, and reviewer notes.
Human review remains necessary for semantic quality.
