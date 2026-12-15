# MARITERA final blocker resolution

Review date: 2026-12-15 (Asia/Calcutta). Scope: this repository only; Portline was **not** modified.
Evidence was produced in a Linux sandbox with real PostgreSQL 16.15 and moto-simulated S3. **No real S3 provider, no real Portline staging and no Render deployment were available, so nothing below is claimed as verified against them.**

Labels: RESOLVED = implemented + verified; PARTIALLY RESOLVED = implemented, verification/requirements remain; BLOCKED = external dependency; NOT STARTED.

## Summary

| # | Blocker | Status |
|---|---|---|
| 1 | S3 document storage: code correctness, error handling, key validation, orphan cleanup | RESOLVED (code + moto tests) |
| 1b | S3 against a real bucket (private bucket, restart, outage, backup/restore) | BLOCKED (no credentials) |
| 2 | Durable polling: resume, outage, invalid cursor, concurrency, restart | RESOLVED (tests on SQLite and PostgreSQL) |
| 2b | Pagination > 500 against Portline | PARTIALLY RESOLVED: Portline now has opt-in keyset pagination (separate repo change, see §2); verified in a LOCAL two-process simulation, not on a deployed Portline |
| 3 | Fresh PostgreSQL: migrations from scratch + full suite | RESOLVED for upgrade, drift, rollback to 005 and the suite; rollback below 005 unsupported |
| 4 | Real Maritera–Portline staging lifecycle | BLOCKED (no staging) |
| 5 | SPA token storage / refresh cookies / rotation / revocation | NOT STARTED (recommended pre-launch for a public launch) |
| 6 | Rate limiting multi-instance | PARTIALLY RESOLVED (safe for single instance only) |
| 7 | Documentation consistency | PARTIALLY RESOLVED |

## 1. S3 storage (RESOLVED in code; real provider BLOCKED)

Defects found by reading the code, and what was changed:

| Defect | Fix |
|---|---|
| `read()` turned **every** provider error into `FileNotFoundError`, `exists()` returned False on any error. An outage looked like "file missing" (404) and worker jobs could fail permanently. | Only `NoSuchKey/NotFound/404` mean missing. Everything else raises `StorageUnavailable` (HTTP 503 `storage_unavailable`). |
| No key validation. | `validate_key`: rejects empty, leading `/`, `..`, `.`, `//`, backslash, control characters, > 1024 chars. Applied to put/read/delete/exists. |
| No boto timeouts; `/health` (Render health check) could hang for 60 s+ during an outage. | `connect_timeout=3`, `read_timeout=10`, standard retries (3), `s3v4`. |
| New boto3 client per call. | One cached client per settings fingerprint. |
| SSE hard-coded to `AES256`. | `DOCUMENT_STORAGE_SSE` (`AES256` default, `aws:kms`, or `none`). |
| Object written before commit: failed enqueue/commit left an orphan object. | `on_rollback` hook deletes the uploaded object. |
| Object deleted before commit: failed commit left a DB row pointing at nothing. | `after_commit` hook deletes the object only after the row deletion commits. |
| `/health`, `/ready` returned raw exception text, bucket name, filesystem root; `/ready` returned 200 when not ready; `/health` hit the provider on each probe. | Only `{backend,status}` returned, 10 s cache, `/ready` returns 503 when storage is down, worker-status error text generic. |
| `Content-Disposition` filename not RFC 6266-encoded. | ASCII fallback + `filename*=UTF-8''...`. |
| Redundant `exists()` before `read()` on download. | Removed (one provider call, correct error mapping). |
| Test isolation bug (cached settings) made the S3 test fail on PostgreSQL. | Autouse fixture clears settings and storage caches. |

Authorization boundaries reviewed and unchanged: downloads need a valid user and shipment access; viewers are limited to assigned shipments; upload needs admin/analyst + shipment access; delete is admin only; keys are server-generated (`uuid/uuid.ext`), never from user input.

Tests added: `tests/unit/test_s3_storage.py` (26: moto round-trip, SSE header, no public ACL grants, outage ≠ missing for 4 provider error codes, not-found mapping, 10 bad keys, fail-closed production config for 4 missing settings, rollback/commit hooks) and `tests/test_documents_s3_api.py` (5: upload→download→delete cycle with object checks, unauthenticated download rejected, outage = 503, missing object = 404, failed enqueue leaves no orphan, health does not leak bucket).

Remaining (BLOCKED): see the manual checklist in `MARITERA_FINAL_RELEASE_CHECKLIST.md` §A. Known limits: the whole object is read into memory on download (bounded by `MAX_UPLOAD_BYTES`); a crash between object write and commit can still leave an orphan (the rollback hook cannot run), so a periodic orphan sweep/bucket lifecycle rule is recommended; failure of the post-commit delete leaves an orphan object (logged), never a dangling row.

## 2. Durable polling (RESOLVED locally)

Review of `007_durable_integration_cursor` and `poll_repair_portline_jobs` found:

1. **Resume used the wrong query.** A resumed poll used `updated_since = query_started_at` instead of the original `updated_since`, silently changing an incremental/full query. Fixed: migration `008_cursor_query_since` adds `query_since`; resume reuses it.
2. **Watermark** was set to the resumed run's start. Fixed: it is the original query's start.
3. **Any `AppError` (including an outage / open circuit breaker) discarded the durable cursor.** Fixed: only an explicit partner rejection (HTTP 400/404/410/422, carried in `AppError.details["upstream_status"]`) restarts the query once; outages keep the cursor and re-raise.
4. **No concurrency control** between the worker poll and manual `POST /poll-repair`. Fixed: atomic lease (`locked_until`, 10 min, refreshed per page, released in `finally`; a crashed holder's lease expires). A second poll returns `{"skipped":"poll_in_progress"}`. Works on SQLite and PostgreSQL.
5. **Truncation.** Portline returns a bare list capped at 500. A full page with no cursor now sets `truncated: true` and does **not** advance the watermark, so changes beyond the cap are not permanently skipped.

Tests: `tests/integration/test_portline_poll_cursor.py` now 10 tests (501-job pagination, duplicate page idempotency, outage keeps cursor + resume uses original `updated_since` + watermark, circuit-open keeps cursor, invalid cursor restarts once, mid-run failure does not advance the watermark, truncation, short list advances, lease skip/takeover, cursor survives engine reset = restart). They pass on SQLite and, with `POLL_TEST_DATABASE_URL`, on PostgreSQL 16.

**Portline pagination (PARTIALLY RESOLVED).** Portline's `GET /api/jobs` previously returned a plain list capped at 500 with no cursor. In the Portline repo I added opt-in keyset pagination: `?sort=updated_asc&cursor=...` orders by `(updated_at, job_ref)`, returns the next cursor in an `X-Next-Cursor` header and always sends `X-Pagination: keyset`. The body is still a plain list and the default order is unchanged, so existing callers are unaffected. Maritera's client requests `sort=updated_asc` and turns the headers into `{items, next_cursor}`; an older Portline that ignores `sort` still hits the truncation guard. Portline tests: 7 new, 146 passed / 1 skipped in total, plus the new tests on PostgreSQL.

**LOCAL two-process simulation (not staging).** Real Portline API process (SQLite, 1,200 seeded jobs) and the real Maritera client/poller (SQLite), run on one machine:
* With Portline's per-key limit raised: a full poll read all 1,200 jobs in 12 pages (about 26 s), Maritera stored 1,200, the cursor ended empty, the next poll inspected 0, and a wrong HMAC secret was rejected with 401 `signature_mismatch`.
* With Portline's **default limit (120 requests/min per API key)**: each job costs one extra events call, so a backfill is rate-limited. Observed: the poll aborted with 429 after about 118 calls, kept the durable cursor, and each later poll (one per minute) added about 100 jobs (119, then 219, then 319). It resumes correctly, but a 1,200-job backfill needs about 12 minutes of polls, and outbound traffic shares the same 120/min budget. Maritera's page size is now 100 so a page fits in the budget. **Recommended follow-up:** a bulk events endpoint in Portline (or a higher limit for the Maritera client) before production volumes.

## 3. PostgreSQL (PARTIALLY RESOLVED)

Server: PostgreSQL 16.15, UTF-8 cluster, fresh databases. Commands and results are in `MARITERA_RELEASE_READINESS.md`.

* `alembic upgrade head` on an empty DB → head `008_cursor_query_since`, `integration_cursors` has the 8 expected columns.
* Downgrade 008→007→006→005 and re-upgrade to head: OK.
* **Downgrade below 005 FAILS** (`DROP INDEX ix_jobs_status ... does not exist`; earlier `ix_legs_job_seq`). Root cause: migration `001_initial` builds the *current* ORM schema with `create_all`, so on a fresh database later migrations are no-ops on upgrade but their downgrades assume incremental history. I made the `ix_legs_job_seq` drop idempotent but did not rewrite 005's destructive downgrade. **Supported rollback range: head → 005. For anything lower, restore from backup.**
* Drift: three indexes (`ix_exceptions_shipment_detected`, `ix_exceptions_status_severity`, `uq_exceptions_active_fingerprint`) existed only in migration 003. They are now declared on the ORM model, migration 003 skips any index that already exists, and `compare_metadata` reports **0 differences** on a freshly migrated PostgreSQL database. The PostgreSQL test run therefore now exercises the partial unique fingerprint index.
* New `scripts/check_migrations.py` (fresh DB: upgrade, drift check, downgrade to 005, re-upgrade; passed). `.github/workflows/ci.yml` now runs it and runs pytest with `TEST_DATABASE_URL`. **Found: the old CI step set only `DATABASE_URL`, which the test fixtures ignore, so CI was effectively running the suite on SQLite.** The PostgreSQL suite still builds tables with `create_all`; the migration path is covered by the separate script.
* Full suite on fresh PostgreSQL: **183 passed, 0 failed** (re-run after the index and migration 003 changes).

## 4. Real Maritera–Portline integration (BLOCKED)

No staging endpoints or credentials were provided, so there is **no staging evidence**. A LOCAL two-process simulation (real Portline process, real Maritera client; see §2) covered job listing, pagination, HMAC rejection and rate-limit behaviour only; it did not cover the lifecycle events, webhooks or outage tests, and it is not staging. Contract facts verified by reading code: 9 event types each way; HMAC header `t=<unix>,v1=<hex>,v2=<hex>` (v2 binds timestamp, method and path); `HMAC_REQUIRE_V2` still to be switched on after both sides are deployed; outbox with retries/backoff and circuit breaker; inbound idempotency by event id. Manual staging procedure: `MARITERA_FINAL_RELEASE_CHECKLIST.md` §B.

## 5. Authentication (NOT STARTED)

Current state: access and refresh JWTs are returned in the JSON body and stored in `localStorage` (`nexus.access_token`, `nexus.refresh_token`). Refresh tokens are **stateless**: no rotation, no server-side revocation, no token family, no server logout. `POST /auth/refresh` only checks the user is active. CORS has `allow_credentials=true` with explicit origins.

Risk: any XSS can exfiltrate a long-lived refresh token; a stolen token cannot be revoked except by deactivating the user or rotating the JWT secret.

Recommendation: **pre-launch requirement if real customer users will sign in; later hardening if the first release is an internal/demo pilot.** Migration plan (not implemented, to avoid a breaking change): (1) add `refresh_tokens(id, family_id, user_id, token_hash, expires_at, used_at, revoked_at)`; (2) `/auth/login` also sets an `HttpOnly; Secure; SameSite=Lax; Path=/api/v1/auth` cookie; keep returning the body token during a deprecation window; (3) `/auth/refresh` accepts cookie or body, rotates, and revokes the whole family on reuse of a used token; (4) `/auth/logout` revokes the family; (5) SPA keeps the access token in memory and calls refresh on load; (6) CSRF: `SameSite` + `Origin` check against `CORS_ORIGINS` on cookie-authenticated POSTs. If the SPA (`maritera-web`) and API are on different registrable domains, `SameSite=None; Secure` plus the Origin check is required; same-site custom domains avoid that. Compatibility tests: body-token clients still work during the window; reuse detection; logout; origin rejection.

## 6. Rate limiting (PARTIALLY RESOLVED)

The limiter is a per-process sliding window (`LocalLimiter`, 10,000 keys) plus an optional Gatekeeper call. `render.yaml` runs one Render web instance on the free plan with in-process workers, so **the intended deployment is single-instance** and the limiter is adequate there. It is not correct for multi-instance: each instance counts separately (limit × N) and counters reset on every deploy/restart. Fail-safe behaviour verified in code: a Gatekeeper outage falls back to the local limiter (it never disables limiting); webhook authentication (API key + HMAC + timestamp) does not depend on the limiter. Client IP comes from `CLIENT_IP_HEADER` if set, which is trustworthy only if the proxy overwrites it. **I did not implement Redis/Valkey.** If a second instance is planned: use Render Key Value (Valkey) or any Redis (a paid or limited-free dependency; document the cost) with an atomic `INCR`+`EXPIRE`/sliding-window script, falling back to the local limiter if Valkey is unreachable. This is a pre-requirement for scaling out, not for the single-instance launch.

## 7. Documentation (PARTIALLY RESOLVED)

Done: `render.yaml` no longer declares `DOCUMENT_STORAGE_PATH` and now declares `DOCUMENT_STORAGE_SSE`; `docs/DEPLOY_RENDER.md` and `.env.example` document the S3 variables and SSE; health/readiness behaviour updated; `docs/repo-map.md` labels the local path as development-only. `docker-compose*.yml` intentionally keep `DOCUMENT_STORAGE_PATH` (local backend). Not done: `build/lib/` contains a stale committed copy of old code (add `build/` to `.gitignore` and remove it); several older docs (for example `integration/portline.md`) still use Fortline/NEXUS names; `RATE_LIMITING.md` should state the single-instance limit.
