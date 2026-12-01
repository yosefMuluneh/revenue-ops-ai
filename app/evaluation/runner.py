"""Load and run a version-controlled research evaluation benchmark."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.evaluation.research import ExpectedFact, evaluate_research_result
from app.schemas.research import CompanyResearchResult

DEFAULT_DATASET = Path(__file__).resolve().parents[2] / "evals" / "research" / "benchmark.json"


def load_benchmark(path: Path = DEFAULT_DATASET) -> dict[str, Any]:
    """Load and minimally validate a benchmark dataset."""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Unable to load evaluation dataset: {path}") from exc

    if not isinstance(payload, dict) or not isinstance(payload.get("cases"), list):
        raise ValueError("Benchmark must be an object containing a cases array.")
    if not payload["cases"]:
        raise ValueError("Benchmark must contain at least one case.")

    seen_ids: set[str] = set()
    for case in payload["cases"]:
        if not isinstance(case, dict):
            raise ValueError("Each benchmark case must be an object.")
        case_id = case.get("case_id")
        if not isinstance(case_id, str) or not case_id.strip():
            raise ValueError("Every benchmark case requires a non-empty case_id.")
        if case_id in seen_ids:
            raise ValueError(f"Duplicate benchmark case_id: {case_id}")
        seen_ids.add(case_id)
        if not isinstance(case.get("summary"), str):
            raise ValueError(f"Benchmark case {case_id} requires a summary string.")
        if not isinstance(case.get("sources"), list):
            raise ValueError(f"Benchmark case {case_id} requires a sources array.")
        facts = case.get("expected_facts", [])
        if not isinstance(facts, list):
            raise ValueError(f"Benchmark case {case_id} expected_facts must be an array.")
        fact_ids: set[str] = set()
        valid_sections = {
            "Financial & News Triggers",
            "Strategic Shifts",
            "Personalization Hooks",
        }
        for fact in facts:
            if not isinstance(fact, dict):
                raise ValueError(f"Benchmark case {case_id} facts must be objects.")
            fact_id = fact.get("fact_id")
            if not isinstance(fact_id, str) or not fact_id.strip():
                raise ValueError(f"Benchmark case {case_id} facts require fact_id.")
            if fact_id in fact_ids:
                raise ValueError(f"Duplicate expected fact ID in case {case_id}: {fact_id}")
            fact_ids.add(fact_id)
            if fact.get("section") not in valid_sections:
                raise ValueError(f"Expected fact {fact_id} has an unsupported report section.")
            terms = fact.get("required_terms")
            if (
                not isinstance(terms, list)
                or not terms
                or any(not isinstance(term, str) or not term.strip() for term in terms)
            ):
                raise ValueError(f"Expected fact {fact_id} requires non-empty string terms.")
            source_ids = fact.get("source_ids", [])
            if not isinstance(source_ids, list) or any(
                not isinstance(source_id, str) or not source_id.strip()
                for source_id in source_ids
            ):
                raise ValueError(f"Expected fact {fact_id} source_ids must be an array of non-empty strings.")
            available_source_ids = {
                source.get("source_id") for source in case["sources"]
                if isinstance(source, dict) and source.get("source_id")
            }
            if not set(source_ids).issubset(available_source_ids):
                raise ValueError(f"Expected fact {fact_id} references an unknown source ID.")
    return payload


def run_benchmark(path: Path = DEFAULT_DATASET) -> dict[str, Any]:
    """Evaluate all benchmark cases and report aggregate metrics and thresholds."""
    dataset = load_benchmark(path)
    results = []
    for case in dataset["cases"]:
        result = CompanyResearchResult(
            summary=case["summary"],
            sources=case["sources"],
            query_results=[],
        )
        expected_facts = [
            ExpectedFact(
                **{
                    **fact,
                    "required_terms": tuple(fact["required_terms"]),
                    "source_ids": tuple(fact.get("source_ids", [])),
                }
            )
            for fact in case.get("expected_facts", [])
        ]
        metrics = evaluate_research_result(
            result,
            case_id=case["case_id"],
            expected_facts=expected_facts,
            expect_insufficient_evidence=case.get(
                "expect_insufficient_evidence", False
            ),
        )
        results.append(metrics.to_dict())

    totals = {
        "claim_count": sum(item["claim_count"] for item in results),
        "cited_claim_count": sum(item["cited_claim_count"] for item in results),
        "citation_count": sum(item["citation_count"] for item in results),
        "valid_citation_count": sum(item["valid_citation_count"] for item in results),
        "grounded_claim_count": sum(item["grounded_claim_count"] for item in results),
        "expected_fact_count": sum(item["expected_fact_count"] for item in results),
        "matched_fact_count": sum(item["matched_fact_count"] for item in results),
    }
    aggregate = {
        "citation_coverage": round(
            totals["cited_claim_count"] / totals["claim_count"], 4
        ) if totals["claim_count"] else 1.0,
        "citation_validity": round(
            totals["valid_citation_count"] / totals["citation_count"], 4
        ) if totals["citation_count"] else 1.0,
        "claim_grounding_precision": round(
            totals["grounded_claim_count"] / totals["claim_count"], 4
        ) if totals["claim_count"] else 1.0,
        "expected_fact_recall": round(
            totals["matched_fact_count"] / totals["expected_fact_count"], 4
        ) if totals["expected_fact_count"] else 1.0,
    }
    violations = []
    # Adversarial cases carry explicit expected outcomes. These assertions test
    # the evaluator itself and are independent of aggregate score thresholds.
    expected_metric_names = {
        "claim_count", "cited_claim_count", "citation_count",
        "valid_citation_count", "grounded_claim_count",
        "expected_fact_count", "matched_fact_count",
        "citation_coverage", "citation_validity",
        "claim_grounding_precision", "expected_fact_recall",
    }
    for case, item in zip(dataset["cases"], results):
        expected = case.get("expected_metrics", {})
        if not isinstance(expected, dict):
            raise ValueError(f"Expected metrics for case {case['case_id']} must be an object.")
        for metric_name, expected_value in expected.items():
            if metric_name not in expected_metric_names:
                raise ValueError(f"Unknown expected metric for case {case['case_id']}: {metric_name}")
            if not isinstance(expected_value, (int, float)) or isinstance(expected_value, bool):
                raise ValueError(f"Expected metric {metric_name} for case {case['case_id']} must be numeric.")
            actual_value = item[metric_name]
            if actual_value != expected_value:
                violations.append({
                    "case_id": case["case_id"],
                    "metric": metric_name,
                    "expected": expected_value,
                    "actual": actual_value,
                })

    thresholds = dataset.get("thresholds", {})
    if not isinstance(thresholds, dict):
        raise ValueError("Benchmark thresholds must be an object.")
    for name, minimum in thresholds.items():
        if name not in aggregate:
            raise ValueError(f"Unknown benchmark threshold metric: {name}")
        try:
            numeric_minimum = float(minimum)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Threshold for {name} must be numeric.") from exc
        if not 0.0 <= numeric_minimum <= 1.0:
            raise ValueError(f"Threshold for {name} must be between 0 and 1.")
    for name, minimum in thresholds.items():
        if aggregate[name] < float(minimum):
            violations.append(
                {
                    "metric": name,
                    "minimum": float(minimum),
                    "actual": aggregate[name],
                }
            )

    for item in results:
        if (
            item["insufficient_evidence_expected"]
            and not item["insufficient_evidence_correct"]
        ):
            violations.append(
                {
                    "case_id": item["case_id"],
                    "metric": "insufficient_evidence_correct",
                    "minimum": True,
                    "actual": False,
                }
            )

    return {
        "dataset_version": dataset.get("version", "unversioned"),
        "case_count": len(results),
        "aggregate": aggregate,
        "totals": totals,
        "cases": results,
        "thresholds": thresholds,
        "passed": not violations,
        "violations": violations,
    }
