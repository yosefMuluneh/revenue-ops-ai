import json
import tempfile
import unittest
from pathlib import Path

from app.evaluation.runner import DEFAULT_DATASET, load_benchmark, run_benchmark


class ResearchBenchmarkRunnerTests(unittest.TestCase):
    def test_versioned_benchmark_passes_all_regression_thresholds(self):
        report = run_benchmark()

        self.assertEqual(report["dataset_version"], "1.0.0")
        self.assertEqual(report["case_count"], 2)
        self.assertTrue(report["passed"])
        self.assertEqual(report["violations"], [])
        self.assertEqual(report["aggregate"]["citation_coverage"], 1.0)
        self.assertEqual(report["aggregate"]["citation_validity"], 1.0)
        self.assertEqual(report["aggregate"]["claim_grounding_precision"], 1.0)
        self.assertEqual(report["aggregate"]["expected_fact_recall"], 1.0)
        self.assertTrue(report["cases"][1]["insufficient_evidence_correct"])

    def test_threshold_failure_is_reported_without_raising(self):
        payload = load_benchmark(DEFAULT_DATASET)
        payload["thresholds"] = {"citation_coverage": 1.0}
        payload["cases"][0]["summary"] = payload["cases"][0]["summary"].replace("[S01]", "")

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "benchmark.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            report = run_benchmark(path)

        self.assertFalse(report["passed"])
        self.assertEqual(report["violations"][0]["metric"], "citation_coverage")
        self.assertEqual(report["violations"][0]["actual"], 0.5)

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


if __name__ == "__main__":
    unittest.main()
