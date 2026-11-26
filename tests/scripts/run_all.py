"""Run all Fortline verification suites and generate VERIFICATION_REPORT.md."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from generate_report import generate
from run_suite import REPORTS_DIR, run_suite

FAST_SUITES = [
    "lint",
    "typecheck",
    "frontend-unit",
    "unit",
    "api",
    "contract",
    "fde",
    "ai",
    "integration",
    "security",
    "perf",
    "existing",
]

BROWSER_SUITES = ["e2e", "a11y", "visual"]


def main() -> int:
    parser = argparse.ArgumentParser(description="Run all Fortline verification suites.")
    parser.add_argument("--skip-browser", action="store_true")
    parser.add_argument("--quick", action="store_true", default=True)
    args = parser.parse_args()

    results = []
    any_fail = False
    suites = FAST_SUITES + ([] if args.skip_browser else BROWSER_SUITES)
    for suite in suites:
        res = run_suite(suite, quick=args.quick)
        results.append(res)
        print(f"[{res['status']}] {res['suite']} ({res['duration_s']}s)")
        if res["status"] == "FAIL":
            any_fail = True

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    (REPORTS_DIR / "summary.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    report = generate()
    print(f"Report written to {report}")
    return 1 if any_fail else 0


if __name__ == "__main__":
    raise SystemExit(main())
