# Fortline verification report

Generated: 2026-11-30 evidence snapshot

| Feature | Status | Evidence |
|---|---|---|
| SQLite backend suite | PASS | `100 passed, 2 warnings in 88.77s (0:01:28)`; exit code 0 |
| PostgreSQL backend suite | PASS | `100 passed, 1 warning in 275.15s (0:04:35)`; exit code 0 |
| Focused integration/migration tests | PASS | `25 passed`; post-fix worker/API checks `11 passed` |
| Ruff | BLOCKED | Local evidence: `python -m ruff check app tests` returned `No module named ruff`; CI target is configured in `.github/workflows/ci.yml` |
| Frontend tests | PASS | Vitest: 2 tests passed |
| Frontend TypeScript/build | PASS | `tsc --noEmit` and `npm run build` passed |
| Portline contract freshness | PASS | CI runs `python scripts/sync-portline-contract.py --check` |
| Browser verification | BLOCKED | Not run in this evidence snapshot; use `scripts\verify.ps1` without `-SkipBrowser` |

The committed generator is `scripts/verify.ps1`. It writes one log per step and emits the same PASS/FAIL/BLOCKED feature matrix when run on Windows. No secret values are included in this report.
