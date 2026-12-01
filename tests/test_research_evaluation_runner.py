import json
import tempfile
import unittest
from pathlib import Path

from app.evaluation.runner import DEFAULT_DATASET, load_benchmark, run_benchmark


class ResearchBenchmarkRunnerTests(unittest.TestCase):
    def test_versioned_benchmark_passes_all_regression_thresholds(self):
        report = run_benchmark()

        self.assertEqual(report["dataset_version"], "1.2.0")
        self.assertEqual(report["case_count"], 10)
        self.assertTrue(report["passed"])
        self.assertEqual(report["violations"], [])
        self.assertEqual(report["aggregate"]["citation_coverage"], 1.0)
        self.assertEqual(report["aggregate"]["citation_validity"], 1.0)
        self.assertAlmostEqual(report["aggregate"]["claim_grounding_precision"], 6 / 11, places=4)
        self.assertEqual(report["aggregate"]["expected_fact_recall"], 1.0)
        self.assertTrue(report["cases"][1]["insufficient_evidence_correct"])

    def test_promoted_public_source_cases_pass_canonical_benchmark(self):
        dataset = load_benchmark(DEFAULT_DATASET)
        report = run_benchmark(DEFAULT_DATASET)

        self.assertEqual(dataset["version"], "1.2.0")
        public_cases = [
            case for case in dataset["cases"]
            if case["case_id"] in {
                "microsoft-fy27-q1-public-source",
                "nvidia-fy27-q3-public-source",
            }
        ]
        self.assertEqual(len(public_cases), 2)
        self.assertTrue(all(
            any("Human review completed" in note for note in case.get("review_notes", []))
            for case in public_cases
        ))
        self.assertEqual(report["case_count"], 10)
        self.assertTrue(report["passed"], report["violations"])
        self.assertAlmostEqual(report["aggregate"]["claim_grounding_precision"], 6 / 11, places=4)
        self.assertEqual(report["aggregate"]["expected_fact_recall"], 1.0)
        self.assertEqual(
            {case["case_id"] for case in public_cases},
            {
                "microsoft-fy27-q1-public-source",
                "nvidia-fy27-q3-public-source",
            },
        )

    def test_threshold_failure_is_reported_without_raising(self):
        payload = load_benchmark(DEFAULT_DATASET)
        payload["thresholds"] = {"citation_coverage": 1.0}
        payload["cases"][0]["summary"] = payload["cases"][0]["summary"].replace("[S01]", "")
        payload["cases"][0]["expected_metrics"] = {}

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "benchmark.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            report = run_benchmark(path)

        self.assertFalse(report["passed"])
        self.assertEqual(report["violations"][0]["metric"], "citation_coverage")
        # The benchmark now contains eleven claims; removing one citation
        # leaves ten cited claims, so coverage is 10 / 11.
        self.assertAlmostEqual(report["violations"][0]["actual"], 10 / 11, places=4)

    def test_thresholds_outside_zero_to_one_are_rejected(self):
        payload = load_benchmark(DEFAULT_DATASET)
        payload["thresholds"] = {"citation_coverage": 1.01}

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "benchmark.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "between 0 and 1"):
                run_benchmark(path)

    def test_duplicate_case_ids_are_rejected(self):
        payload = load_benchmark(DEFAULT_DATASET)
        payload["cases"][1]["case_id"] = payload["cases"][0]["case_id"]

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "benchmark.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Duplicate benchmark case_id"):
                load_benchmark(path)

    def test_empty_expected_fact_terms_are_rejected(self):
        payload = load_benchmark(DEFAULT_DATASET)
        payload["cases"][0]["expected_facts"][0]["required_terms"] = []

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "benchmark.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "requires non-empty string terms"):
                load_benchmark(path)

    def test_empty_case_list_is_rejected(self):
        payload = load_benchmark(DEFAULT_DATASET)
        payload["cases"] = []

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "benchmark.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "at least one case"):
                load_benchmark(path)

    def test_adversarial_cases_match_their_expected_grounding_outcomes(self):
        report = run_benchmark()

        by_id = {case["case_id"]: case for case in report["cases"]}
        self.assertEqual(by_id["supported-paraphrase"]["grounded_claim_count"], 1)
        self.assertEqual(by_id["unsupported-financial-amount"]["grounded_claim_count"], 0)
        self.assertEqual(by_id["incorrect-financial-period"]["grounded_claim_count"], 0)
        self.assertEqual(by_id["future-commitment-misrepresented-as-complete"]["grounded_claim_count"], 0)
        self.assertEqual(by_id["stale-strategic-announcement"]["grounded_claim_count"], 0)
        self.assertEqual(by_id["wrong-category-citation"]["grounded_claim_count"], 0)

    def test_expected_metric_regression_fails_benchmark(self):
        payload = load_benchmark(DEFAULT_DATASET)
        payload["cases"][0]["expected_metrics"]["grounded_claim_count"] = 99

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "benchmark.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            report = run_benchmark(path)

        self.assertFalse(report["passed"])
        self.assertTrue(any(
            item.get("case_id") == "supported-financial-and-strategy"
            and item.get("metric") == "grounded_claim_count"
            for item in report["violations"]
        ))

    def test_expected_fact_cannot_reference_unknown_source(self):
        payload = load_benchmark(DEFAULT_DATASET)
        payload["cases"][0]["expected_facts"][0]["source_ids"] = ["S99"]

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "benchmark.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "unknown source ID"):
                load_benchmark(path)


if __name__ == "__main__":
    unittest.main()
