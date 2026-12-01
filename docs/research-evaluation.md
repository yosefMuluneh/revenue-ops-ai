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

## Run the version-controlled benchmarks

From the repository root in Windows PowerShell, run the synthetic regression
suite:

```powershell
uv run python -m app.evaluation
```

Run the public-source candidate suite separately:

```powershell
uv run python -m app.evaluation --dataset evals/research/public-source-candidates.json
```

The command prints a JSON report containing per-case results, aggregate
metrics, configured thresholds, and any violations. It exits with:

- `0` when all regression thresholds pass.
- `1` when a metric or insufficient-evidence regression fails.
- `2` when the dataset or its configuration is invalid.

## Synthetic regression dataset

The canonical dataset is `evals/research/benchmark.json` (version 1.1.0).
It contains eight **synthetic regression fixtures**: supported financial and
strategic claims, an insufficient-evidence case, a supported paraphrase, and
adversarial cases for an incorrect financial amount, an incorrect reporting
period, future intent misrepresented as a completed event, stale strategic
evidence, and a wrong-category citation.

Each case can declare exact `expected_metrics`. The runner compares actual
per-case results with those expectations and fails if a regression occurs.
Expected facts can also identify their supporting source IDs; fact matching
requires each configured phrase to appear contiguously in the report claim and
the expected source IDs to be cited.

Aggregate thresholds are configured on a 0–1 scale. The grounding-precision
threshold of 0.375 reflects the deliberately mixed positive/adversarial
fixture set; it is not a target for production research quality. The exact
per-case expectations are the primary regression gates. Do not treat aggregate
fixture scores as calibrated production metrics or lower thresholds simply to
make a failing run pass.

## Public-source candidate dataset

`evals/research/public-source-candidates.json` (version 0.1.0) contains two
candidate cases based on official investor-relations releases:

- Microsoft FY27 Q1 results, published October 28, 2026.
- NVIDIA Q3 FY27 results, published November 17, 2026, covering both a
  financial result and a material strategic collaboration.

Each case records the primary-source URL, publication and retrieval dates,
evidence excerpt, expected report claims, expected source provenance, and
review notes. The excerpts are compact normalized renderings of the cited
release content; they preserve the relevant figures, periods, and event
wording but are not represented as verbatim quotations.

Both cases currently have `review_status: pending_human_signoff`. A passing
automated run means the deterministic evaluator accepts the supplied evidence
and expected outcomes; it does **not** constitute human approval of the source
interpretation. A maintainer must open each primary source, verify the excerpt,
period, figures, and claim wording, then explicitly approve the cases before
they are promoted into the canonical benchmark.

## Tests

```powershell
uv run python -m unittest tests.test_research_evaluation tests.test_research_evaluation_runner -v
uv run python -m unittest discover -s tests -t . -v
```

The tests use fixed evidence fixtures and are reproducible without provider
credentials or network access.

## Limitations

These are engineering metrics, not proof that automated checks establish
truth. Claim grounding reuses the research service's conservative lexical and
numeric support check, plus financial-period, source-freshness, strategic event
status, and report-section/category checks. This remains heuristic validation,
not semantic entailment. Phrase-based expected-fact matching can still miss
valid paraphrases and should be reviewed when benchmark cases are authored.

The synthetic fixtures use controlled evidence and `example.com` URLs; they
test deterministic failure modes without claiming to be externally verified
company research. Public-source candidates improve provenance realism, but
their normalized snippets and expected claims still require maintainer review.
Human review remains necessary for semantic quality.
