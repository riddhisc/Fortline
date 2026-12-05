"""Run a single Fortline test suite and record JSON results."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPORTS_DIR = ROOT / "tests" / "reports"


def _python_bin() -> str:
    win = ROOT / ".venv" / "Scripts" / "python.exe"
    if win.exists():
        return str(win)
    nix = ROOT / ".venv" / "bin" / "python"
    if nix.exists():
        return str(nix)
    return sys.executable


def run_suite(suite: str, quick: bool = False) -> dict:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    py = _python_bin()
    start = time.perf_counter()

    if suite == "lint":
        cmd = [py, "-m", "ruff", "check", "app", "tests"]
        cwd = ROOT
    elif suite == "typecheck":
        cmd = ["npm", "--prefix", str(ROOT / "frontend"), "run", "build"]
        cwd = ROOT
    elif suite == "frontend-unit":
        cmd = ["npm", "--prefix", str(ROOT / "frontend"), "test"]
        cwd = ROOT
    elif suite == "existing":
        cmd = [
            py, "-m", "pytest", "-q",
            "tests/test_api.py", "tests/test_phase1_auth.py", "tests/test_phase2_api.py",
            "tests/test_phase2_rules.py", "tests/test_phase3_documents.py",
            "tests/test_remaining.py", "tests/test_rules.py", "tests/test_verifier.py",
        ]
        cwd = ROOT
    elif suite in {"unit", "api", "fde", "ai", "contract", "integration", "security", "perf"}:
        target = str(ROOT / "tests" / suite)
        cmd = [py, "-m", "pytest", "-q", target]
        if suite == "perf" and quick:
            cmd.extend(["-k", "quick or smoke or bulk"])
        cwd = ROOT
    elif suite in {"e2e", "a11y", "visual"}:
        cmd = ["npx", "playwright", "test", f"../tests/{suite}"]
        cwd = ROOT / "frontend"
    else:
        raise ValueError(f"Unknown suite: {suite}")

    try:
        proc = subprocess.run(
            cmd,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=90 if suite in {"lint", "typecheck", "frontend-unit"} else 180,
            shell=(sys.platform == "win32" and cmd[0] in {"npm", "npx"}),
        )
        output = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
        returncode = proc.returncode
    except subprocess.TimeoutExpired as exc:
        parts = []
        for part in (exc.stdout, exc.stderr):
            if part:
                parts.append(part.decode("utf-8", errors="replace") if isinstance(part, bytes) else part)
        output = "\n".join(parts) + f"\nTIMEOUT: {suite} exceeded its verification timeout"
        returncode = 124
    duration = round(time.perf_counter() - start, 2)
    blocked = "Application Control policy has blocked" in output or "EPERM" in output

    result = {
        "suite": suite,
        "status": "BLOCKED" if blocked else ("PASS" if returncode == 0 else "FAIL"),
        "returncode": returncode,
        "duration_s": duration,
        "output_tail": "\n".join(output.strip().splitlines()[-25:]),
    }
    (REPORTS_DIR / f"{suite}.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a single Fortline verification suite.")
    parser.add_argument("suite")
    parser.add_argument("--quick", action="store_true")
    args = parser.parse_args()
    res = run_suite(args.suite, quick=args.quick)
    print(f"[{res['status']}] {res['suite']} ({res['duration_s']}s)")
    if res["status"] == "FAIL":
        print(res["output_tail"])
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
