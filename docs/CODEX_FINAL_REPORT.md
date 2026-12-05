# Fortline final report

## Results

| Area | Result | Evidence |
|---|---|---|
| Step A worker/table regression | DONE | Commit `14c8ca1`; worker `Up`; Intake document uploaded→parsed; `/health` heartbeat running |
| Step B live integration | DONE | Five inbound events projected; reverse `shipment.held` processed by Portline; all eight Sahyadri rules fired |
| Step C screens/tools | DONE | Admin scenario controls, Test tool, Settings connection panel; frontend tests/build pass |
| Step D stack/demo | DONE | Seven-service combined stack healthy; demo output captured; preserved named volumes |
| LAST focused tests | DONE | Focused suites passed: 25; post-fix worker checks passed: 11 |
| LAST SQLite full suite | DONE | Post-fix Linux container run: `100 passed, 2 warnings in 88.77s (0:01:28)`; exit code 0 |
| LAST PostgreSQL full suite | DONE | Separate disposable PostgreSQL 16 container: 100 passed, 1 warning, 275.15s |

## Requested closeout items

| Item | Result | Real evidence |
|---|---|---|
| 1. SQLite full suite | DONE | One post-fix run: `100 passed, 2 warnings in 88.77s (0:01:28)`, exit code 0; no failures or timeouts |
| 2. README architecture/docs | DONE | README contains real-vs-simulated boundary, all 9 outbound events, export/import Mermaid sequences, Windows stack/test commands, and provider-neutral limitations |
| 3. ADRs | DONE | `docs/adr/ADR-004-fortline-portline.md`, `ADR-005-fail-closed-webhooks.md`, `ADR-006-outbox.md`, and `ADR-007-consumer-driven-contract.md` |
| 4. GitHub Actions CI | DONE | `.github/workflows/ci.yml` has PostgreSQL 16 backend tests, Ruff, Docker build, frontend Vitest/build/tsc, and `sync-portline-contract.py --check` |
| 5. Verification script/report | PARTIAL | `scripts/verify.ps1` emits PASS/FAIL/BLOCKED; `tests/reports/VERIFICATION_REPORT.md` records PASS for SQLite/PostgreSQL/focused/frontend/contract/Ruff checks and BLOCKED for browser (not run) |
| 6. Demo/free-tier notes | DONE | `docs/demo-script.md` has a timed 3-minute walkthrough and explicitly avoids hardcoded provider limits |
| 7. Mapping-profile regression | DONE | Partial-profile alias bug documented in `docs/phase3/mapping-profile-regression.md`; focused regression/API/FDE run: `3 passed, 2 warnings in 4.59s` |
| 8. Portline fix and real ETA scenarios | DONE | Running `portline-api` grep found `normalize_eta` at `/app/app/schemas/integration.py:110`; four live scenarios returned jobs `JOB-2026-000086`–`000089`, `created_through=portline_public_api`, `advanced=true`; Portline persisted ETA `2026-11-30` for each |

## SQLite evidence

The required post-fix full SQLite run was executed once in the Linux test container. Exact pytest summary: `100 passed, 2 warnings in 88.77s (0:01:28)`. The warnings were the Starlette/httpx deprecation warning and Python 3.12 SQLite datetime adapter deprecation; there were no failures or timeouts.

## Remaining limitations

Ruff passes in the Linux container (`All checks passed!`); the host Python environment does not have Ruff installed. Browser verification was not run in this evidence snapshot. The combined Docker stack and backend/frontend/contract evidence otherwise completed successfully. Portline remains a separate sibling repository and was not edited.

## Run

Use `scripts\dev-stack.ps1` or `scripts\demo-run.ps1` on Windows. Do not commit `.env`; configure the five Portline values there. Portline remains a separate sibling repository and was not edited.

## Render/Neon deployment evidence (2026-12-05)

| Check | Result | Real output |
|---|---|---|
| Focused deployment/reliability tests | PASS | `11 passed, 1 warning in 12.12s` |
| Ruff | PASS | `All checks passed!` |
| Full SQLite backend | PASS | `104 passed, 2 warnings in 100.98s (0:01:40)` |
| Full PostgreSQL backend | PASS | `104 passed, 1 warning in 231.65s (0:03:51)` against separate disposable `fortline_test` database |
| Frontend build | PASS | `npm run build` completed; Vite built in `26.66s` |
| Docker/Render startup | PASS | Migrations completed; API started on `0.0.0.0:8099`; `/health` HTTP `200`; document worker `running` |
| Worker ownership | PASS | Logs showed exactly one `Starting in-process workers: document=1 portline=1` and one in-process document-worker start; no standalone worker was launched |

The Docker proof initially exposed and fixed two real issues: fresh SQLite migration replay attempted to recreate `legs`, and the unconstrained FastAPI dependency resolved a telemetry-incompatible release. The final rebuilt image passed the health proof. Full suites were run once each as requested; focused checks were rerun after the final startup fixes.

## GitHub/Render closeout (2026-12-05)

| Part | Status | Evidence |
|---|---|---|
| 1. GitHub Actions | PARTIAL | Local reproduction: contract check originally failed with 21 stale files because the sibling Portline checkout is absent on runners; Ruff failed on `app/investigation/verifier.py:21`; frontend Vitest passed 9 tests and Vite build passed, while Windows `npm ci` hit an `EPERM` lock in `node_modules`. Commit `75be810` adds the vendored `SHA256SUMS` fallback, fixes Ruff, makes verification UTF-8/timeout-safe, and adds Postgres env plus contract freshness to `verify.yml`. Docker/Linux reproduction was blocked because the Docker API was inaccessible from this shell. |
| 2. Render Blueprint | DONE | `render` CLI was not installed (`render CLI: NOT INSTALLED`); manual review confirmed Docker API, `scripts/start_api.py` Docker CMD, `/health`, static build/publish paths, SPA rewrite, build-time `VITE_API_URL`, and all five Portline variables. `docs/DEPLOY_RENDER.md` now includes the remaining config variables and uses `main` in Windows commands. Commit `b45b3dc`. |
| 3. Production-style proof | PARTIAL | Neon-style normalization real output: `postgresql+psycopg://user:pass@ep-example.neon.tech/db?sslmode=require`; startup log real output: `Database migrations completed` and `Starting Fortline API on 0.0.0.0:8765`. Socket binding was blocked by the managed Windows environment (`An attempt was made to access a socket in a way forbidden by its access permissions`), and no local Postgres/Docker service was available, so `/health`, viewer login, and webhook 401 could not be completed here. |
| 4. Go-live docs | DONE | Added [`docs/GO_LIVE.md`](GO_LIVE.md) with click-by-click Render/Neon setup, Windows `cmd.exe` commands, blank paste sheet, Portline connection checklist, and honest free-tier limitations. Added placeholder Live demo URLs to README. |

No secrets were added to git and nothing was pushed. The exact Windows commands for a full proof after Docker Desktop is reachable are in `docs/DEPLOY_RENDER.md` and `docs/GO_LIVE.md`.
