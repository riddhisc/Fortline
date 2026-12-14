# MARITERA release-readiness audit

Audit date: 2026-12-14 (Asia/Calcutta)  
Repository: Fortline/MARITERA, branch `main`  
Scope: this repository only. The separate Portline repository was not modified.

## Executive summary

MARITERA is functionally healthy as a local Docker/demo deployment, but it is **not approved for production release**. A private S3-compatible provider and durable Portline cursor/pagination are now implemented. Production release is still blocked because no real bucket credentials/provider account or independently runnable credentialed Portline lifecycle was available for final verification.

The audit also found and fixed stale active branding in API/bootstrap/report paths, and production configuration now rejects demo mode, the simulator, demo login, SQLite, and `/tmp` document storage. Existing APIs, internal identifiers, and the separate Portline project were preserved.

## Findings

| Severity | Finding | Status / evidence |
|---|---|---|
| Critical | Uploaded document bytes use local filesystem storage only. Render Free disk is ephemeral. | PARTIALLY RESOLVED. `S3Storage` is implemented with private object reads/writes/deletes, server-side encryption, health checks, authenticated streaming downloads, and fail-closed production settings. Real bucket upload/download/restart/recovery verification is BLOCKED pending provider credentials. |
| High | Portline poll watermark is in process memory and each poll asks for at most 500 jobs. | RESOLVED locally. `integration_cursors` persists watermark, query start, page cursor, and poll count; pages are processed and committed before cursor advancement; 501-job/two-page and duplicate tests pass. Real Portline cursor semantics remain externally BLOCKED. |
| High | External Portline and provider credentials were not independently verified in this audit. | BLOCKED. No secret values were printed or added. Run the external integration checklist after credentials are available. |
| Medium | Browser tokens are held by the existing SPA token client rather than an HttpOnly cookie session. | PARTIAL. Existing authentication remains protected by JWT/RBAC; a cookie-session migration would be a separate compatibility change. |
| Medium | In-memory rate limits are process-local. | PARTIAL. Safe for the documented single-instance deployment, insufficient as a multi-instance global limiter. |
| Low | Historical evidence files and some technical comments retain Fortline/NEXUS names. | ACCEPTED / historical. Active API labels, bootstrap names, user-facing templates, README sections, and deployment guidance were updated; internal env/API identifiers remain unchanged intentionally. |

## Changes made

- `app/core/config.py`: default active app name is MARITERA; production rejects default/empty secrets, demo mode, simulator mode, demo login, SQLite, non-S3 storage, `/tmp` storage, and missing S3 credentials.
- `app/main.py`: FastAPI title, root response, and bootstrap display names are MARITERA.
- `scripts/start_api.py`: production startup log identifies MARITERA and still runs Alembic before binding `$PORT`.
- `render.yaml`: service names are MARITERA, demo flags are false, and the document path is an explicit deployment value instead of `/tmp`.
- Active README, architecture, and Render deployment documentation now describe MARITERA and the persistent-storage release gate.
- Added `tests/unit/test_production_config.py` covering safe production configuration and each fail-closed unsafe setting.
- Added `app/storage/s3.py`, storage health output, authenticated object streaming, migration `007_durable_integration_cursor`, and pagination/restart regression tests.
- Updated user-facing generated mapping, draft, investigation, journey, and scenario labels to MARITERA without renaming integration identifiers such as `fortline`, `portline`, or the existing environment variables.

## Authentication and security

Verified in code and tests: Argon2 password hashing, short-lived access JWT plus refresh token, admin/analyst/viewer RBAC, public health/readiness and login/refresh allow-list, signed Portline webhook with API key, timestamp and HMAC validation, idempotency validation, upload magic-byte/type/size checks, path traversal rejection, and production secret validation. The existing route-enumeration and role matrix tests remain in the suite.

Production secrets must be supplied through the runtime secret store and rotated using the deployment provider. Never place database passwords, JWT/HMAC/API keys, or LLM keys in static-site variables or Git.

## Database and migrations

Alembic migrations are checked in and the Render entrypoint runs `alembic upgrade head` with bounded retries before Uvicorn. Migration `007_durable_integration_cursor` adds durable Portline progress and has a working downgrade. Fresh SQLite upgrade → downgrade to `006_portline_jobs_name` → upgrade passed. The Portline job table is `portline_jobs`; the legacy document worker table is `document_jobs`. SQLite is retained for tests only; production configuration now refuses SQLite.

The application is explicitly single-tenant: tables do not have a tenant discriminator and production deployment must not be presented as multi-tenant isolation.

## Documents and AI evidence

Uploads are private behind authenticated routes and shipment access checks. Files are validated by signature, size, page count/pixel limits, and duplicate digest; document jobs have attempts, locks, status, and dead-letter failure states. PDFs with text are parsed; OCR is attempted for low-text pages. Structured invoice extraction is not claimed as complete.

The deterministic rules, evidence citations, idempotent scans, fake-provider behavior, and prompt-injection regression coverage remain in place. Imported text is treated as data, not instructions. The assistant does not get write tools from the read-only investigation path.

## Portline reliability

MARITERA uses a transactional outbox, retry/backoff, circuit breaker, signed v1/v2 envelopes, inbound idempotency, schema validation, and on-demand/poll repair. The durable cursor is advanced only after a complete page; partial failures leave the last committed page boundary for retry, and an invalid cursor is restarted once before the error is raised. A real credentialed Portline lifecycle remains BLOCKED in this environment.

## Simulated or unavailable capabilities

The carrier simulator, customs/vessel/AIS evidence, seeded scenarios, fake LLM provider, simulated email approval, and demo data are explicitly simulations. They must not be described as live carrier, customs, AIS, email, or AI-provider integrations. If Portline is unavailable, the UI reports unavailable and does not fabricate a journey.

## Fresh verification evidence

### Backend

Command:

```text
.venv\Scripts\python.exe -m pytest -q --timeout=60
```

Result:

```text
145 passed, 1 warning in 156.84s (0:02:36)
```

The warning is the existing Starlette/httpx deprecation warning. The first sandboxed attempt produced Windows `WinError 10013` loopback permission errors; rerunning with loopback permission produced the result above. No application failure was hidden.

Focused post-cleanup command:

```text
.venv\Scripts\python.exe -m pytest -q tests/ai tests/test_phase3_documents.py tests/contract/test_portline_webhook.py tests/unit/test_production_config.py --timeout=60
```

Result: `22 passed, 1 warning in 34.99s`; the earlier focused run before the final cursor/provider adjustments was `12 passed`.

### Frontend

Commands:

```text
npm test -- --run
npm run build
npx tsc --noEmit
```

Results: `6 test files passed, 11 tests passed`; Vite build passed; TypeScript passed. Vite emitted only the existing large-chunk advisory (`index` approximately 689 kB minified).

### Local Docker/runtime

`docker build -t maritera-api-blocker-check .` passed and installed `boto3`. Existing local Docker Compose health evidence remains valid: Postgres, MARITERA API, web, document worker, and Portline services were running; the API and databases were healthy. Direct checks returned:

```text
GET http://localhost:8000/health -> 200
{"status":"ok","document_worker":{"status":"running",...}}
GET http://localhost:8000/ready -> 200
{"status":"ready","database":"ok","document_worker":{"status":"running",...}}
```

Production configuration checks returned:

```text
SAFE_PRODUCTION_CONFIG MARITERA
EPHEMERAL_STORAGE_REJECTED True
```

### CI / external deployment

Not re-run against a remote provider in this audit. Render/Neon, a private S3-compatible bucket, and external Portline credentials require manual deployment verification. This is BLOCKED evidence, not a pass.

## Release recommendation

**NO-GO for production.** Local readiness is PASS and the code blockers are implemented. Before release: configure and verify a private S3-compatible bucket and restore drill, run the full PostgreSQL suite against a fresh database, and complete a real Render/Neon/Portline smoke test without exposing secrets.

## Windows operator commands

```cmd
cd /d C:\Users\riddh\OneDrive\Desktop\Projects\Nexus_fde
.venv\Scripts\activate.bat
python -m pytest -q --timeout=60
cd frontend
npm ci
npm test -- --run
npx tsc --noEmit
npm run build
cd ..
docker compose up --build
```

For a production-style local run, set `APP_ENV=production`, a Neon-style `DATABASE_URL`, non-default secrets, `DEMO_MODE=false`, `ENABLE_SIMULATOR=false`, `DEMO_LOGIN_ENABLED=false`, and a persistent `DOCUMENT_STORAGE_PATH`. The API binds `0.0.0.0` and uses `$PORT` through `scripts/start_api.py`.
