# MARITERA release readiness

Review date: 2026-12-15 (Asia/Calcutta). Repository: MARITERA (formerly Fortline). Portline was not modified.
Environment: Linux sandbox, Python 3.13, PostgreSQL 16.15, moto 5.2.7 (simulated S3). Not Windows, not Render.

## Recommendation: **NO-GO** for a public production launch

A restricted staging/pilot deployment is reasonable once the P1 items below are done. Production is not approved because real-provider storage, real Portline integration and real-deployment behaviour have **not** been verified.

## Prioritised remaining blockers

| Priority | Blocker | Status | Needs |
|---|---|---|---|
| P0 | Real S3 bucket verification (upload, authed/unauthed download, delete, restart, outage/recovery, backup/restore) | BLOCKED | Provider account, private bucket, scoped credentials (checklist §A) |
| P0 | Real Maritera–Portline staging lifecycle incl. HMAC v2 and replay | BLOCKED | Deployed Portline staging URL, keys and secrets (checklist §B) |
| P0 | Portline pagination shipped in the Portline repo (opt-in keyset) but not deployed or tested on staging | PARTIALLY RESOLVED | Deploy the Portline change; test on staging |
| P0 | Portline limits Maritera to 120 requests/min per key; backfill is about 100 jobs/min because each job needs an events call | NOT STARTED | Bulk events endpoint or higher limit for the Maritera key |
| P1 | SPA still keeps tokens in `localStorage` (backend rotation/revocation/cookie done) | PARTIALLY RESOLVED | Hosting on one parent domain, then switch the SPA (`docs/AUTH_HARDENING.md`) |
| P1 | Downgrade below 005 unsupported; CI migration job added but not yet run on GitHub | PARTIALLY RESOLVED | Confirm the first green CI run |
| P1 | Render free tier: cold starts, in-process workers, single instance | Accepted risk | Paid always-on instance for real use |
| P2 | Rate limiter process-local | PARTIALLY RESOLVED | Valkey/Redis only if scaling beyond one instance |
| P2 | `HMAC_REQUIRE_V2` not yet enforced | NOT STARTED | Set `true` after both services deploy v2 |
| P2 | Stale `build/lib/` copy and legacy Fortline/NEXUS names in older docs | PARTIALLY RESOLVED | Cleanup |
| P2 | Orphan-object sweep / bucket lifecycle rule | NOT STARTED | Ops task |

## Evidence

All commands run from the repository root with a virtualenv that has `pip install -e ".[dev]"`.

| Check | Command | Result |
|---|---|---|
| Lint | `ruff check app tests` | All checks passed |
| Backend, SQLite | `python -m pytest -q -p no:cacheprovider --timeout=120` | **195 passed, 0 failed** (baseline before changes: 145) |
| Backend, PostgreSQL 16.15, fresh DB | `TEST_DATABASE_URL=postgresql+psycopg://postgres@127.0.0.1:5544/maritera_test2 python -m pytest -q -p no:cacheprovider --timeout=180` | **195 passed, 0 failed** (first run with the old code: 144 passed, 1 failed, caused by a settings-cache test-isolation bug, fixed) |
| Polling page size | POLL_PAGE_LIMIT is now 100 (was 500) | see blocker doc §2 |
| Polling tests on PostgreSQL | `POLL_TEST_DATABASE_URL=<disposable pg url> python -m pytest -q tests/integration/test_portline_poll_cursor.py` | 10 passed |
| Frontend (baseline, unchanged code) | `npm run typecheck`/`tsc --noEmit`, `vitest run`, `npm run build` | tsc clean; 6 files / 11 tests passed; build OK |
| Migrations, fresh PG | `alembic upgrade head` | head `009_refresh_tokens`; `integration_cursors` columns: name, watermark, query_started_at, next_cursor, poll_count, updated_at, query_since, locked_until |
| Downgrade/re-upgrade | `alembic downgrade 007_durable_integration_cursor`, `...006_portline_jobs_name`, `...005_portline_integration`, `alembic upgrade head` | all rc 0 |
| Migration script | `DATABASE_URL=<disposable pg url> python scripts/check_migrations.py` | upgrade, 0 drift, downgrade to 005, re-upgrade: OK |
| Downgrade below 005 | `alembic downgrade 004_phase3_documents_jobs` | **FAILS**: `index "ix_jobs_status" does not exist`. Unsupported; restore from backup |

Note: `alembic` must be run so that the repository's own `app/` is imported (use `python -m alembic` from the repo root). The suite runs on PostgreSQL via `create_all`, so PostgreSQL test results do not prove the migration path; the migration path was verified separately (table above).

## What is simulated

moto is an S3 *simulator*. The Portline poll tests use fake clients. The carrier/customs/AIS/LLM features are simulations as before. None of these are real-provider evidence.

## Operator notes

* Production env: `DOCUMENT_STORAGE_BACKEND=s3`, `DOCUMENT_STORAGE_BUCKET`, `DOCUMENT_STORAGE_ACCESS_KEY`, `DOCUMENT_STORAGE_SECRET_KEY`, optional `DOCUMENT_STORAGE_ENDPOINT`, `DOCUMENT_STORAGE_REGION`, `DOCUMENT_STORAGE_SSE`. Do not set `DOCUMENT_STORAGE_PATH`. The app refuses to start in production with incomplete S3 settings.
* Probes: `GET /health` (200, `status` ok/degraded) and `GET /ready` (200 ready / 503 not ready). Bodies expose only backend and status.
* Manual reconcile: `POST /api/v1/portline/poll-repair` (admin); a concurrent poll returns `skipped: poll_in_progress`. A stuck lease clears itself after 10 minutes.
* Migrations: `python -m alembic upgrade head`. Rollback supported only to `005_portline_integration`.
