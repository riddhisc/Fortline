# MARITERA final blocker resolution

Date: 2026-12-14  
Repository: MARITERA/Fortline only; Portline was not modified.

## Status summary

| Item | Status |
|---|---|
| Persistent document storage implementation | PARTIALLY RESOLVED |
| Persistent storage real-provider verification | BLOCKED |
| Durable Portline polling and pagination | RESOLVED locally |
| Real Maritera–Portline lifecycle verification | BLOCKED |
| SPA cookie migration | NOT STARTED (documented non-breaking plan only) |
| Distributed rate limiting | PARTIALLY RESOLVED (single-instance limitation documented) |
| Local automated verification | RESOLVED |

## 1. Persistent document storage

Original blocker: documents were written only to local disk, which is ephemeral on Render Free.

Root cause: `LocalStorage` was the only `Storage` implementation, and document download assumed a local file path.

Implementation completed:

- Added `S3Storage` for AWS S3 and S3-compatible providers.
- Added environment configuration for backend, bucket, endpoint, region, access key, and secret key.
- Production fails closed unless the backend is S3 and all required storage credentials are present.
- Upload validation remains signature/MIME/size/page constrained.
- Authenticated downloads stream private objects after existing shipment authorization checks.
- Object operations include put/read/head/delete and a health probe; uploads use server-side AES256 encryption.
- `/health` and `/ready` expose backend/status only, never credentials.
- Existing local storage remains available for development/tests.

Files changed: `app/storage/s3.py`, `app/storage/base.py`, `app/storage/local.py`, `app/api/v1/router.py`, `app/main.py`, `app/core/config.py`, `pyproject.toml`, `render.yaml`, `docs/DEPLOY_RENDER.md`, `docs/ARCHITECTURE.md`.

Database migration: no document schema change was required; existing `storage_key` remains the provider key. Existing local records require an explicit reviewed copy/verification operation before switching a live deployment to S3. The repository does not silently copy or delete live user files.

Tests: `tests/unit/test_s3_storage.py`, existing document upload/private-access/duplicate/missing-file tests, and production-config tests.

External configuration required:

1. Create a private S3-compatible bucket.
2. Create a least-privilege service credential limited to that bucket.
3. Enable provider versioning/encryption and define retention/lifecycle rules.
4. Set `DOCUMENT_STORAGE_BACKEND=s3`, `DOCUMENT_STORAGE_BUCKET`, `DOCUMENT_STORAGE_ENDPOINT` if needed, `DOCUMENT_STORAGE_REGION`, `DOCUMENT_STORAGE_ACCESS_KEY`, and `DOCUMENT_STORAGE_SECRET_KEY` in Render secrets.
5. Run upload, authenticated download, delete, restart, outage, and restore checks before release.

Real provider verification is BLOCKED because no provider account or credentials were supplied. The fake S3 contract test is not reported as a real-provider pass.

## 2. Durable Portline polling and pagination

Original blocker: `_POLL_STATE` kept the watermark in memory and a single request was limited to 500 jobs.

Root cause: no durable cursor table and no page loop.

Implementation completed:

- Added `IntegrationCursor` and Alembic migration `007_durable_integration_cursor`.
- Stores `watermark`, `query_started_at`, `next_cursor`, `poll_count`, and update time.
- Loops through `next_cursor`/`nextCursor` pages.
- Commits a page boundary only after every job and event in that page is processed.
- Repeated deterministic event IDs remain idempotent.
- A partial-page failure leaves the last durable boundary; an invalid cursor is reset once and then errors propagate.
- A compatibility path remains only for callers that intentionally pass no database session; production workers pass a session.

Files changed: `app/models/entities.py`, `app/services/portline_outbox.py`, `alembic/versions/007_durable_integration_cursor.py`, `tests/integration/test_portline_poll_cursor.py`.

Evidence:

- `test_poll_paginates_501_jobs_and_persists_cursor`: 501 jobs, two pages, durable cursor cleared after completion.
- `test_duplicate_page_is_idempotent`: second run creates zero duplicate jobs.
- Existing incremental poll and Portline integration tests pass.

## 3. Real Portline integration

Contract/security code remains in place for API keys, HMAC v1/v2, timestamp tolerance, idempotency, schema validation, outbox retry/backoff, inbound persistence, and unavailable-service handling. No Portline source was edited.

Status: **BLOCKED** for final real-service verification. No credential values were printed or added. Required manual evidence is the complete real lifecycle: job creation, truck assignment, pickup/departure, gate-in, delay, exception open/resolve, customs clearance, delivery, POD, duplicate webhook, invalid signature, outage/restart, recovery, and replay. Record only redacted response/status evidence.

## 4. Authentication security improvement

Current SPA access/refresh tokens remain in the existing client-side storage model. This is a known XSS exposure compared with an HttpOnly refresh cookie. No breaking migration was made.

Recommended migration: HttpOnly + Secure + SameSite refresh cookie, short-lived in-memory access token, refresh-token rotation with server-side token-family revocation, explicit logout revocation, and CSRF token/origin checks on cookie-authenticated state-changing requests. Roll out dual refresh endpoints, migrate clients, then retire the local-storage refresh token only after compatibility tests. Status: NOT STARTED.

## 5. Distributed rate limiting

The existing failed-login and API limiter is process-local. It is appropriate only for the documented one-instance Render Free deployment. Multi-instance deployment requires a shared Redis/Valkey-compatible limiter for login, refresh, webhook, and upload buckets, with fail-closed behavior for authentication/webhooks and bounded degradation for ordinary reads. No new paid service was introduced. Status: PARTIALLY RESOLVED/documented limitation.

## 6. Exact commands and results

```text
.venv\Scripts\python.exe -m pytest -q --timeout=60
145 passed, 1 warning in 156.84s (0:02:36)

.venv\Scripts\python.exe -m pytest -q tests/unit/test_production_config.py tests/unit/test_s3_storage.py tests/integration/test_portline_poll_cursor.py tests/test_poll_incremental.py tests/test_phase3_documents.py tests/api/test_api_endpoints.py --timeout=60
22 passed, 1 warning in 34.99s

cd frontend
npm test -- --run
6 test files passed, 11 tests passed
npm run build
passed; Vite emitted only the existing large-chunk advisory
npx tsc --noEmit
passed

docker build -t maritera-api-blocker-check .
passed; boto3 included in image

alembic upgrade head
alembic downgrade 006_portline_jobs_name
alembic upgrade head
MIGRATION_UP=0 DOWN=0 REUP=0
```

The PostgreSQL full suite and real provider/Portline checks are BLOCKED until fresh external test services and credentials are supplied. They are not counted as passed.

## 7. Final recommendation

**NO-GO for production at this time.** The code-level persistent storage and durable polling blockers are implemented and locally tested. Release requires real private-bucket verification, restore/recovery evidence, a fresh PostgreSQL run, and the complete credentialed Maritera–Portline lifecycle test.
