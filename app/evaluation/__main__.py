"""Command-line entry point for the research benchmark."""
import argparse
import json
import sys
from pathlib import Path

from app.evaluation.runner import DEFAULT_DATASET, run_benchmark


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the offline research benchmark.")
    parser.add_argument(
        "--dataset",
        type=Path,
        default=DEFAULT_DATASET,
        help="Path to a benchmark JSON file.",
    )
    args = parser.parse_args()

    try:
        report = run_benchmark(args.dataset)
    except (ValueError, TypeError) as exc:
        print(json.dumps({"passed": False, "error": str(exc)}, indent=2))
        return 2

    print(json.dumps(report, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
