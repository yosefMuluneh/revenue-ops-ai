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

From the repository root in Windows PowerShell, run the complete canonical
regression benchmark:

```powershell
uv run python -m app.evaluation
```

The command prints a JSON report containing per-case results, aggregate
metrics, configured thresholds, and any violations. It exits with:

- `0` when all regression thresholds pass.
- `1` when a metric or insufficient-evidence regression fails.
- `2` when the dataset or its configuration is invalid.

## Canonical regression dataset

The canonical dataset is `evals/research/benchmark.json` (version 1.2.0).
It contains eight **synthetic regression fixtures** and two **human-reviewed
public-source cases**. The synthetic cases cover supported financial and
strategic claims, insufficient evidence, a supported paraphrase, and
adversarial cases for an incorrect financial amount, an incorrect reporting
period, future intent misrepresented as a completed event, stale strategic
evidence, and a wrong-category citation. The public-source cases cover
Microsoft FY27 Q1 financial results and NVIDIA Q3 FY27 financial results plus
its strategic collaboration with Meta on AI agent Muse.

Each case can declare exact `expected_metrics`. The runner compares actual
per-case results with those expectations and fails if a regression occurs.
Expected facts can also identify their supporting source IDs; fact matching
requires each configured phrase to appear contiguously in the report claim and
the expected source IDs to be cited.

Aggregate thresholds are configured on a 0–1 scale. The grounding-precision
threshold of 0.5 is a regression floor for this combined fixture set, not a
target for production research quality. The current aggregate is 6/11
(approximately 0.545): three supported synthetic claims, three deliberately
unsupported synthetic claims, and three supported public-source claims are
grounded. The exact per-case expectations remain the primary regression
gates. Do not treat aggregate fixture scores as calibrated production metrics
or lower thresholds simply to make a failing run pass.

## Public-source cases

The two public-source cases were promoted from the candidate register after
human review of their official primary sources, reporting periods, figures,
claim wording, and source provenance. Their source URLs, publication and
retrieval dates, normalized evidence excerpts, expected claims, and reviewer
notes are retained in the canonical benchmark. The excerpts are compact
normalized renderings of the cited release content; they preserve the relevant
figures, periods, and event wording but are not represented as verbatim
quotations.

The former candidate register remains at
`evals/research/public-source-candidates.json` as a promotion record. Its
`review_status` fields record that both cases were human-signed-off and
promoted into canonical benchmark version 1.2.0. Automated scores are
regression evidence, not proof of general real-world research accuracy.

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
company research. The public-source cases improve provenance realism and have
been reviewed against their cited primary releases. Human review remains
necessary when adding or revising cases and for evaluating semantic quality.
