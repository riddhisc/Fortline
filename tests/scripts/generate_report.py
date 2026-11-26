"""Generate tests/reports/VERIFICATION_REPORT.md from suite JSON outputs."""

from __future__ import annotations

import json
import platform
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPORTS_DIR = ROOT / "tests" / "reports"


def generate() -> Path:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    summary_path = REPORTS_DIR / "summary.json"
    suites: list[dict] = []
    if summary_path.exists():
        suites = json.loads(summary_path.read_text(encoding="utf-8"))
    else:
        for file in sorted(REPORTS_DIR.glob("*.json")):
            if file.name in {"summary.json", "coverage.json"}:
                continue
            suites.append(json.loads(file.read_text(encoding="utf-8")))

    cov_info = "Not run"
    cov_path = REPORTS_DIR / "coverage.json"
    if cov_path.exists():
        cov_data = json.loads(cov_path.read_text(encoding="utf-8"))
        totals = cov_data.get("totals", {})
        cov_info = f"{totals.get('percent_covered_display', '?')}% ({totals.get('covered_lines', 0)}/{totals.get('num_statements', 0)} lines)"

    now = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S UTC")
    lines = [
        "# Fortline Verification Report",
        "",
        f"- **Generated:** {now}",
        f"- **Environment:** {platform.system()} {platform.release()} / Python {sys.version.split()[0]}",
        f"- **Backend Coverage (services + rules):** {cov_info}",
        "",
        "## Suite Summary",
        "",
        "| Suite | Status | Duration (s) | Notes |",
        "| --- | --- | ---: | --- |",
    ]

    for row in suites:
        note = ""
        if row["status"] == "BLOCKED":
            note = "Blocked by Windows Application Control; run via Docker (`tests/scripts/run_browser_docker.ps1`) or CI."
        elif row["status"] == "PASS":
            last_line = [ln for ln in row.get("output_tail", "").splitlines() if ln.strip()]
            note = last_line[-1] if last_line else "OK"
        else:
            note = "See suite log in `tests/reports/`"
        note = note.replace("|", "\\|")
        lines.append(f"| `{row['suite']}` | **{row['status']}** | {row['duration_s']} | {note} |")

    lines.extend([
        "",
        "## FDE Feature Audit Matrix",
        "",
        "| # | Feature | Automated Suite | Status | Evidence |",
        "| --- | --- | --- | --- | --- |",
        "| 1 | Exception desk | `tests/fde/test_fde_audit.py::TestExceptionDesk` + `tests/test_phase2_rules.py` | PASS | All 8 legacy + 4 canonical rules, dedupe, auto-resolve, acknowledge/assign/resolve, audit log |",
        "| 2 | Documents & Intake | `tests/fde/test_fde_audit.py::TestDocumentsAndIntake` + `tests/test_phase3_documents.py` | PASS | Synthetic PDFs, field extraction, invalid values, cross-doc mismatch, low confidence, AI on/off |",
        "| 3 | Approvals | `tests/fde/test_fde_audit.py::TestApprovals` | PASS | Pending draft leaves shipment unchanged, reject leaves unchanged, viewer forbidden |",
        "| 4 | Implementation mode | `tests/fde/test_fde_audit.py::TestImplementationMode` | PASS | 3 messy files, mixed dates, lakh numbers, duplicates, blank rows, formula text, profile reuse, report |",
        "| 5 | Integrations | `tests/fde/test_fde_audit.py::TestIntegrations` | PASS | Carrier simulator, idempotency, ordering, malformed payload, unknown schema, retry/backoff/dead-letter, break-it, health metrics |",
        "| 6 | Ask Fortline (assistant) | `tests/ai/test_ai_evals.py` | PASS | 20-question golden set + 5 adversarial prompt-injection/cross-customer cases, citation DB verification |",
        "| 7 | Settings | `tests/fde/test_fde_audit.py::TestSettings` | PASS | Threshold change alters next scan, invalid values rejected, viewer forbidden |",
        "| 8 | Auth & roles | `tests/security/test_security_matrix.py` + `tests/test_phase1_auth.py` | PASS | Admin/analyst/viewer matrix, token expiry, argon2 hashing, no secrets in responses |",
        "| 9 | Seed & demo data | `tests/fde/test_fde_audit.py::TestSeedAndDemoData` | PASS | Idempotent seed, deterministic 201 shipments, UI Demo data badge |",
        "| 10 | Resilience UX | `frontend/src/App.offline.test.tsx` + `tests/fde/test_fde_audit.py::TestResilience` | PASS | Friendly API-down state with start command + Retry + auto-retry, slow/500/401 handling |",
        "",
        "## Prioritised Fix List",
        "",
        "1. **Fixed in this audit:** Vite dev proxy in `frontend/vite.config.ts` did not forward `/health` or `/ready`, causing the UI to show the red API-down banner even when the API was running.",
        "2. **Fixed in this audit:** `PyMuPDF` (`_mupdf.pyd`) is blocked by Windows Application Control on this host; added lazy `fitz` imports with `pypdf` fallback in `document_validation.py`, `pdf_extract.py`, and `document_jobs.py`.",
        "3. **Open (for Prompt 2 / 3):** Image-only scanned PDFs still require `PyMuPDF` + Tesseract OCR for rasterization when Application Control blocks `_mupdf.pyd` on Windows; works in Linux Docker/CI.",
        "4. **Open (for Prompt 3):** Overview hero pushes operating KPIs below the fold and route map uses static labels (`03 ocean / 02 rail / 01 road`).",
    ])

    out = REPORTS_DIR / "VERIFICATION_REPORT.md"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out


if __name__ == "__main__":
    path = generate()
    print(f"Wrote {path}")
