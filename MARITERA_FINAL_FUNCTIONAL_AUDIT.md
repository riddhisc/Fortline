# MARITERA — Final Functional Audit

Date of work: 18 December 2026; release-blocker follow-up 19 December 2026 (section 16). Scope: the MARITERA/Fortline repository. The separate Portline repository was
**not modified**; it was only run (its own migrations and seed, in its own database) as the integration partner.
Approved branding is untouched: against the original tree, the only frontend files that differ are
`frontend/src/api.ts` (session handling) and `frontend/src/components/UsersPanel.tsx` (one `minLength` attribute, 8 to 10,
to match the backend password rule). No CSS, logo, favicon, icon, colour, font or HTML file changed (0 differing assets).

## 1. Recommendation: **NO-GO** for production today

Everything that can be verified locally passes. The blockers are external, and each is listed in section 14: no real
S3 bucket, no real LLM call, no ClamAV with its real signature database, no hosted Portline staging run, the official
Docker base images were not used, and the shared-rate-limit and cookie-domain decisions are open. None of those has
been tested against the real thing, and none has been marked as passed.

## 2. Evidence at a glance

| Area | Result | What it is, and its limits |
|---|---|---|
| Backend tests, fresh PostgreSQL 16 | **240 passed, 0 failed, 0 skipped** | After the follow-up (section 16); Redis tests ran against a real local server. Log: `docs/verification/logs/pgtests_followup.out` (earlier: 234, `pgtests.out`) |
| Backend tests, SQLite | **234 passed, 0 failed, 0 skipped** | Final code. Log: `docs/verification/logs/sqlite.out` |
| Frontend tests / type-check / build | 11 passed (6 files) / clean / built | `npm test`, `npm run build` (`tsc --noEmit && vite build`) |
| Migrations (`scripts/verify_migration_010.py`) | **10 / 10** | Real previous schema with data; PostgreSQL |
| Portline polling, 532 jobs | **532 / 532, 0 duplicates**, three runs | Real Portline and Fortline processes, local |
| Same, killed mid-sync with SIGKILL and restarted | **532 / 532, 0 duplicates**; resumed after about 90 s | Local |
| Same, plus Portline outage | **532 / 532, 0 duplicates** | Run with the earlier 3-minute lock |
| Two-app lifecycle and security | **23 / 23** | Local; log `docs/verification/logs/sync.out` |
| Storage, malware, backup, outage | **24 / 24** | S3 simulated (moto); real `clamd` with a **test** signature |
| Browser (real Chromium, production-mode API) | **27 / 27** | Local; no 5xx responses |
| Docker images | API, worker and frontend images **built** | Stand-in base images (see section 8) |
| Docker Compose | **passed** (section 8) | Stand-in base images |
| Real S3, real LLM, real ClamAV DB, live staging | **NOT TESTED** | Credentials and infrastructure not available |

Reproducibility: the harness scripts are in `docs/verification/scripts/` and the raw logs in `docs/verification/logs/`.
The scripts contain absolute sandbox paths and are a reference, not a turnkey runner. Some logs come from earlier
code revisions than the final one, as noted per section.

## 3. Portline polling investigation (highest priority)

**Symptom:** an earlier end-to-end run processed 476 of 532 jobs before timing out.

**Reproduction:** 532 jobs in Portline (12 seeded plus 520 created), Portline's rate limiter on, its webhooks off so that
polling is the only path, Fortline in `APP_ENV=production` against PostgreSQL.

**Exact cause.** There was no stall, loop or exception. Three effects combined:
1. A full reconcile makes one `GET /events` request per job, and Portline allows 600 requests per minute per client IP
   (`Rule("api", 600, 60)`). My test's own bulk job creation used part of the same allowance.
2. Fortline treated a 429 like an outage.
3. The test stopped waiting after 150–235 seconds. The poller was still working: the log showed it at job 477 of 532.
   (The second run produced identical numbers, which suggests the limiter was never actually off in that run.)

**Other defects found while inspecting workers, locks and transactions, all fixed:**

| Defect | Fix |
|---|---|
| A long throttled poll blocked outbox delivery (one shared loop) | Separate outbox and poll loops, each with its own client |
| A poll killed by restart or deploy left the poll lease held for 10 minutes | Lease is 90 s, renewed after every job and before every rate-limit wait |
| 429 counted as a partner failure and could trip the circuit breaker | 429 honours `Retry-After`, never trips the breaker, and the poller waits (bounded) |
| A partner outage made the poller fail every remaining job in turn | Outage, auth failure or rate limit aborts the pass; only job-specific errors (400/404/409/422 or a local error) are isolated and skipped |
| One bad job could block all jobs behind it | Per-job isolation, recorded as a failed sync run; the watermark is held back so it is retried |
| The same milestone arrived by webhook and by poll under different ids and was stored twice | Cross-channel duplicate detection (one-time milestones match regardless of time; repeatable ones by reason or a 5-second window); each copy can match once |
| `job.created` made by the poller and again by the webhook was stored twice | Poller marks its channel; `job.created` and `truck.assigned` are one-time milestones |
| Two concurrent events creating the same job: the loser was reported "already processed" and **lost** | Conflict is re-checked: only reported as processed if that exact event id is stored, otherwise retried |
| Concurrent updates to a job's state could interleave | Row lock on the job while an event is applied |
| A missed `truck.assigned` could never be recovered (Portline's event list does not include it) | Recovered from the job record during the poll |
| Outbox events could be sent by two dispatchers, out of order, or dead-lettered by age alone during an outage | `FOR UPDATE SKIP LOCKED`, per-job ordering, dead-letter only after `OUTBOX_MAX_ATTEMPTS` (backoff capped at 5 min, 20 attempts is about an hour) |
| Fortline reported "job does not exist in Portline" when Portline was merely unreachable | Only a real upstream 404 means "not found"; otherwise 503 `portline_unavailable` |

**Final results (all on real processes with PostgreSQL, Portline's limiter on, Portline webhooks off):**

| Run | Outcome |
|---|---|
| Baseline | 532 / 532 processed, 0 duplicate events |
| Fortline SIGKILLed mid-poll, restarted, then Portline stopped 70 s and restarted (3-minute lease) | Poll resumed only after the old lease expired, then 532 / 532, 0 duplicates; Fortline stayed ready during the partner outage |
| Fortline SIGKILLed mid-poll, restarted (final 90-second lease) | Resumed after about 90 s (119 to 212 jobs); finished 532 / 532, 0 duplicates (`scenario2.out`) |

Throughput under Portline's limiter was roughly 100 jobs per minute, so a first sync of 532 jobs takes about 5–10 minutes.
That is expected behaviour (waiting on 429), not a fault. It is a design cost (one request per job) worth reducing in
future, for example by skipping jobs whose Portline `updated_at` has not changed.

## 4. PostgreSQL testing

```
export TEST_DATABASE_URL=postgresql+psycopg://nexus:nexus@localhost/t1
export POLL_TEST_DATABASE_URL=$TEST_DATABASE_URL
python -m pytest -p no:cacheprovider -ra -q
```
Result on a freshly created database with the final code: **234 passed, 0 failed, 0 skipped** (3 min 32 s).
Earlier in the work the same suite ran 195 passed (baseline), 226, 229 and 232 passed as tests were added. One run showed
1 failure (a test fake that could not tell "missing" from "unreachable"); the test was corrected to match the real
client's contract and the suite then passed. Total new regression tests: `tests/test_hardening.py` (39).

## 5. Migrations

`python scripts/verify_migration_010.py <previous_repo> postgresql://…/postgres mig` — **10 / 10 passed**:
- the original repository (alembic head 009) upgrades a fresh database; it has no `deleted_at`
- a user and a document row (real NOT NULL columns, check constraints) are inserted
- upgrade 009 to 010 keeps the row; version becomes `010_document_soft_delete`
- downgrade is **refused** while a soft-deleted document exists (so deleted state is never silently lost)
- downgrade 010 to 009 succeeds after restore, and re-upgrade to 010 succeeds with the data intact
- on a fresh database: upgrade, no drift from the ORM models (`scripts/check_migrations.py`), downgrade to 005, re-upgrade
- 33 foreign keys exist and are validated, with 0 orphaned rows in any foreign-keyed column

Document delete, recovery and purge are covered by the API tests on PostgreSQL (`tests/test_documents_s3_api.py`) and by
the browser run (delete hides it; restore returns it downloadable; purge removes it and a second purge is 404).

**Finding, now fixed (section 16):** 14 foreign-key columns had no index, including `shipments.assigned_to` (used by the viewer filter) and
`shipments.supplier_id`. Migration 011 adds them. Downgrades below 005 are not supported (`create_all` in 001).

## 6. Backend and database fixes (beyond polling)

- **Authorisation:** viewers could read every shipment, exception, investigation, action and dashboard number. They now see only
  shipments assigned to them; a hidden record is a 404, not a 403. See section 9.
- **Audit integrity:** the audit actor came from a client-supplied `X-Actor` header (spoofable); it now comes from the verified token.
- **Documents:** crashed jobs retried forever (now dead-lettered after `max_attempts`); a stale worker could overwrite a reclaimed
  job (ownership is re-checked under a row lock); soft delete and restore; upload MIME must match the extension; scans run before storage.
- **Shipments:** manual status changes follow allowed transitions (no going backwards, delivered and cancelled are terminal) and write a shipment
  event and an audit entry; `customs_cleared` enqueues `shipment.customs_cleared` to Portline and requires a bill of entry number; a duplicate
  shipment reference now returns 409 instead of a 500; bad `eta` values return 422.
- **Road legs:** a late `truck.departed_pickup` can no longer reopen a completed leg; shipment matching prefers the job reference over a reusable container number.
- **Readiness:** `/ready` returned 500 when the database was down; it now returns 503 and recovers without a restart.
- **Config:** production now rejects `*` in CORS, an unknown `LLM_PROVIDER`, and `groq` without a key. `OUTBOX_RETRY_WINDOW_SECONDS` was removed.
- **Docker Compose:** the worker started before migrations finished, hit a missing table, exited and never restarted. Added healthchecks, health-gated
  `depends_on` and restart policies.

## 7. Test commands and results (exact)

| Command | Result |
|---|---|
| `python -m pytest -p no:cacheprovider -ra -q` (PostgreSQL env above) | 234 passed, 0 failed, 0 skipped |
| `python -m pytest -p no:cacheprovider -ra -q` (SQLite default) | 234 passed, 0 failed, 0 skipped (2 min 6 s) |
| `ruff check app tests scripts` | All checks passed |
| `cd frontend && npm test` | 6 files, 11 tests passed |
| `cd frontend && npm run build` | type-check clean, built |
| `python scripts/verify_migration_010.py …` | 10 / 10 |
| `python scripts/check_migrations.py` (via the script above) | upgrade, no drift, downgrade to 005, re-upgrade OK |
| `docs/verification/scripts/two_app_e2e.py sync` | 23 PASS, 0 FAIL |
| `docs/verification/scripts/two_app_e2e.py storage` | 24 PASS, 0 FAIL |
| `scenario2.sh` (polling, kill, resume) | 532 / 532, 0 duplicates |
| `compose_verify.sh` | passed (section 8) |
| `node docs/verification/scripts/browser_test.mjs` | 27 / 27 |

The playwright end-to-end specs in `frontend/e2e` were not run (browser downloads are blocked here); the browser suite above used a
Chromium binary from an npm package and Puppeteer instead.

## 8. Docker verification

Docker Hub is unreachable from the build sandbox, so the four base images (`python:3.12-slim`, `node:20-alpine`, `nginx:1.27-alpine`,
`postgres:16-alpine`) were replaced by **stand-in images built from Ubuntu packages under the same tags** (`docs/verification/scripts/build_bases.sh`).
This verifies the repository's Dockerfiles, entrypoints, healthchecks, networking and compose wiring. It does **not** verify the official
images (stand-ins have Node 18 not 20, Ubuntu's Python 3.12, and glibc not musl). Repeat on a machine with registry access before go-live.

Results (`docker compose -f docker-compose.yml -f docs/verification/scripts/docker-compose.verify.yml`, which adds only build networking and a stand-in db entrypoint):
- API, worker and frontend images built from the repository Dockerfiles.
- All four containers up; API and db **healthy**; the worker started only after the API was healthy.
- `/ready` 200 with `database: ok` and a running document worker; `/health` ok; frontend 200; nginx proxies `/ready` to the API.
- Login works; a PDF uploaded through the API container was **parsed by the separate worker container**; download returned identical bytes (827 / 827).
- Journey for a real Portline job returned its legs through the container (Portline running on the host); an unknown job returned `job_not_found`.
- The poller in the container synced all 13 Portline jobs.
- After `docker compose restart api worker`: ready again, document still downloadable.
- Database container killed: `/ready` returned **503**; started again: **200 without restarting the API**; the document remained listed; a new upload was parsed by the worker.
- API and worker logs contained errors only of the type "failed to resolve host db" (while the db was killed). No other error type.
Note: in compose the document store is local disk on a volume, not S3.

## 9. Security and access control

**Verified (code, tests and browser):**
- Passwords hashed (existing); unknown-email logins now spend the same hashing time (no email enumeration by timing); minimum length 10 for new users.
- Access tokens expire (`ACCESS_TOKEN_MINUTES`, default 30); refresh tokens rotate, replay of a rotated token is rejected, logout revokes server-side. In the browser run, a revoked refresh token replayed against the API returned 401.
- Roles: admin (everything), analyst (team-wide read and operate), viewer (assigned shipments only; no create, scan, users, audit; investigations, actions and source files empty or 404; Portline job journeys only for assigned shipments).
- Cookie sessions: HttpOnly, Secure, SameSite refresh cookie; the access token is held in memory only; no credential visible in `localStorage`, `sessionStorage` or `document.cookie`. Cookie-authenticated refresh is accepted only when `Sec-Fetch-Site` is `same-origin` or the `Origin` is in `CORS_ORIGINS` (cross-site returns 403).
- Webhook security: HMAC v2 (method, path, timestamp, body) verified; bad signatures, stale timestamps and (with `HMAC_REQUIRE_V2`) v1-only signatures rejected; replay is a no-op by event id.
- Logs redact bearer tokens, JWTs, DSN passwords, API keys and secrets; after a full run no configured secret appeared in the API log.
- Secret rotation without downtime: `JWT_SECRET_KEY_PREVIOUS`, `PORTLINE_TO_FORTLINE_SECRET_PREVIOUS`.
- Secret scan of the tree: none found (there is no git history in the archive to scan).

**Findings and limits (not all fixed):**
- Access tokens are stateless: after sign-out an already-issued access token works until it expires (up to 30 minutes). Lower `ACCESS_TOKEN_MINUTES` if that matters.
- Cookie sessions only work when the app and API share a registrable domain. The default Render layout (two `*.onrender.com` services) is cross-site, so it keeps `localStorage` tokens. That mode is readable by any script injected into the page.
- The built-in rate limiter keeps counters per process; with one API instance that is correct. A Redis-backed shared limiter is now implemented and tested locally (section 16); it is unverified on Render.
- Analysts can see all shipments by design (team-wide role). MARITERA is **single-tenant**; no tenant isolation exists or is claimed.
- No password-change or user-deactivation endpoint was added.
- A refresh request with no token returns 422 rather than 401 (harmless; the client treats any failure as signed out).
- The header badge always reads "Demo data" even in production (static text in the UI; not changed, to respect the design freeze). It is conservative, not harmful.
- The app issues several 401s before sign-in (cold-load probes). Noisy in the console, not a fault.
- The Google Fonts request fails in the sandbox (no internet); it works where the internet is available.

## 10. Document storage and malware scanning

Verified locally (`storage.out`, 24 / 24, S3 simulated by moto, API in `APP_ENV=production`):
- Upload to S3, byte-identical download, server-side encryption `AES256` on the stored object, viewer blocked.
- Download survives an API restart; a storage outage (S3 process frozen) returns **503**, not 500, and downloads recover afterwards.
- Real `clamd` process: an infected-signature file is rejected with 422; with `clamd` stopped, an upload is refused with 503 (fail closed).
- Backup and restore: `pg_dump` plus object copy, database dropped, restored, API started on restored data, row counts equal, restored document identical, `scripts/reconcile_storage.py` reports no missing objects.
- Database stopped: `/ready` 503; started: recovers without restart; the worker still processed a new upload.
- Soft delete, restore and purge (admin only); purge deletes the object only after the row deletion commits; orphan and missing-object reporting (`scripts/reconcile_storage.py`).
- Validation: file signature, extension, declared MIME, size limit.

Configuration and policies written: `docs/PRODUCTION_STORAGE.md` and `docs/storage/{iam-policy-app,bucket-policy,lifecycle}.json` (private bucket, versioning, SSE, TLS-only, least-privilege IAM, retention, backup and restore drill), and `docs/MALWARE_SCANNING.md` (`MALWARE_SCANNER=clamav`, `CLAMAV_HOST`, `CLAMAV_PORT`; a `clamav` compose profile).

**NOT verified:** a real S3-compatible provider (moto only); the real IAM and bucket policies; versioning and lifecycle on a real bucket; the ClamAV official signature database or the EICAR test string (the sandbox could not reach the signature servers, so a custom test signature was used); the `clamav/clamav` image. Malware scanning is **off by default** (`MALWARE_SCANNER=none`); `render.yaml` sets it to `clamav`, which fails closed until a clamd service exists.

## 11. AI provider and evidence

- The investigation pipeline retrieves evidence with deterministic tools; claims are labelled confirmed or hypothesis; confirmed claims must cite retrieved evidence rows (`step1:row0` style) and numbers must appear in that evidence; unsupported claims are downgraded or dropped. Hypotheses that contain numbers absent from the evidence are now dropped.
- In the browser run the AI answer was stored with confirmed and verified claims, tool steps and evidence references, and its statement about open exceptions matched the database.
- Viewers cannot read investigations (they aggregate across shipments).
- **A real LLM is now wired in**: when `LLM_PROVIDER` is not `fake`, the verified claims are sent to the model only to phrase the summary. The output is used only if it adds no number, shipment or job reference, or quantity word absent from the verified claims; the model is told the data is untrusted and not to follow instructions in it. Timeout (`LLM_TIMEOUT_SECONDS`), retry on 429, 5xx and transport errors, and fall-back to the deterministic summary on any failure are implemented and tested **with a stub model**. The provenance is recorded in the investigation (`provider`).
- Prompt injection: instructions inside imported or uploaded content cannot reach the model as instructions (delimited untrusted data), and the grounding check rejects invented content; this is tested with stubs, not with a live model.
- **NOT verified:** any call to a real provider (no key was available). `render.yaml` sets `LLM_PROVIDER=groq`, which makes the API refuse to start until `LLM_API_KEY` is set. Simulated integrations (carrier feed, customs, AIS, email) remain the existing simulator, enabled only when `ENABLE_SIMULATOR` is true, which production rejects.

## 12. Real integration status

**Done locally against the real Portline application** (its own code, PostgreSQL, HMAC v2, API-key and idempotency handling), 23 / 23:
creation, truck assignment, pickup, delay, gate-in, arrival, delivery and POD each recorded **exactly once** despite webhook plus poll; road leg completed with the truck recorded;
a customs clearance saved in Fortline reached Portline (status `delivered`, stored in its `inbound_events`); bad, stale and v1-only signatures rejected; replay is a no-op;
events created while Fortline was down were recovered once each after restart.

**NOT done:** a credentialed run against Portline **staging** (no credentials and no staging URL were available). Exception creation and resolution were verified inside Fortline (browser run, resolved through the UI and API), but an exception round trip through Portline was not exercised in the two-app run.

## 13. Worker reliability

Document worker: dead-lettering, lock-ownership checks, expired-lock recovery, restart and database-interruption recovery verified (tests plus the live run). Portline outbox: locked batches, ordering, backoff, dead-letter and manual replay verified in tests; polling verified live. A job that failed or was dead-lettered is never silently dropped: it is recorded with its error and can be retried (a manual retry resets its attempt budget).

## 14. Remaining external dependencies and blockers

1. **Real S3-compatible storage** with the policies in `docs/storage`, then repeat the upload, restart, outage and restore tests against it.
2. **ClamAV service** (private service, 2 GB RAM) with the official signature database; upload the EICAR string and confirm a 422.
3. **LLM API key**; run real questions, including prompt-injection attempts, and review the summaries.
4. **Portline staging credentials** and URL; run the full lifecycle, exception and customs flow there.
5. **Official Docker base images**: rebuild and rerun `compose_verify.sh` on a machine with registry access.
6. **Render environment**: set `JWT_SECRET_KEY`, bootstrap passwords, database URL, S3, LLM, ClamAV, Portline keys and secrets. Confirm `HMAC_REQUIRE_V2=true` against Portline staging before enabling.
7. **Cookie sessions** need the app and API on one registrable domain (`VITE_COOKIE_AUTH=true`); otherwise tokens stay in `localStorage`.
8. **Single API instance**, or set up Redis and `RATE_LIMIT_REDIS_URL` (section 16; Render Key Value not verified).
9. ~~Missing foreign-key indexes~~ — done (migration 011).
10. A restore drill on real infrastructure (`docs/PRODUCTION_STORAGE.md`, section 6).

## 15. Final production decision

**NO-GO.** The application behaves correctly in every local test, including 532-job polling, restarts and outages, access control, document
handling, migrations, containers and the browser. Production readiness additionally requires items 1 to 6 above, none of which could be tested
without external credentials or infrastructure. Nothing in this document is marked as passed unless it ran; the items above are explicitly *not tested*.

## 16. Release-blocker follow-up (19 December 2026)

Scope: only the outstanding items. Frontend files were **not** changed in this round (no rebuild needed); Portline was not modified.

### 16.1 Code and configuration changes
| Area | Change |
|---|---|
| Database performance | 14 foreign-key indexes (`shipments.assigned_to`, `shipments.supplier_id`, `exceptions.assigned_to/document_id/resolved_by`, `proposed_actions.exception_id/investigation_id`, `audit_log.actor_id`, `exception_events.actor_id`, `import_batches.user_id`, `rule_configs.updated_by`, `invoices/packing_lists/tracking_events.source_file_id`). Models updated and migration **011** added (required, because existing databases do not get new indexes from the models). |
| Rate limiting | Optional Redis backend (`RATE_LIMIT_REDIS_URL`): atomic Lua sliding window on the Redis clock, shared by every API instance; any Redis failure degrades to per-process counters (circuit breaker), never to an error. `/health` reports `features.rate_limit`; production logs a warning when neither Redis nor Gatekeeper is configured. New dependency `redis>=5`. Off by default. |
| Session configuration | No code change. Profiles A/B/C documented with exact settings (`docs/DEPLOY_RENDER.md`, checklist section 2); `render.yaml` gained `VITE_COOKIE_AUTH`, `REFRESH_COOKIE_SAMESITE`, `REFRESH_COOKIE_SECURE`, `RATE_LIMIT_REDIS_URL` and a commented-out Key Value block. |
| Portline contract | Vendored contract refreshed from the supplied Portline checkout with the repository's own `scripts/sync-portline-contract.py` (2 files, checksums regenerated). |
| Readiness tooling | `scripts/staging_preflight.py` (PASS/FAIL/BLOCKED/WARN/LOCAL, never reports a missing or local service as a pass) and `scripts/backup_restore_drill.sh`. |
| Documents | `MARITERA_FINAL_STAGING_CHECKLIST.md` (new), `docs/DEPLOY_RENDER.md` (sessions, scaling, preflight, variables). |

### 16.2 Verification of only the affected parts
| Check | Result |
|---|---|
| `scripts/verify_migration_011.py` (real pre-010 schema, 50,000 shipments) | **13 / 13**: upgrade 010 to 011 creates all 14 indexes; no rows lost or changed; downgrade drops them with data intact; re-upgrade to head; fresh database has all 14 and no ORM drift. Query plan for the viewer filter: sequential scan (cost 1445) before, `Index Scan using ix_shipments_assigned_to` (cost 11) after. Log: `docs/verification/logs/migration_011.out` |
| Rate limiting, real `redis-server` 7.0 (local) | 5 Redis tests plus the fallback test pass: window blocks and releases; peek does not count and clear resets; **two separate processes share one limit (8 attempts, 5 allowed)**; 16-way concurrency never exceeds the limit; enforce keeps limiting after the in-process state is reset (a second instance); (the fallback test: unreachable Redis falls back to local limits with no error). The existing 18 rate-limit tests still pass. |
| Without a Redis server | the 5 Redis-only tests are reported as **SKIPPED** (not passed); the fallback test runs |
| Full backend suite, fresh PostgreSQL (schema changed, so run once) | **240 passed, 0 failed, 0 skipped** (with `REDIS_TEST_URL` set) |
| Session modes in real Chromium (local) | A same-site, cookie mode: reload keeps the session, refresh cookie HttpOnly and SameSite=Lax, no keys in `localStorage`. B cross-site, stored-token mode: works, two token keys in `localStorage`. C cross-site, cookie mode: **session lost on reload**. This is why profile A needs stored tokens. (`localhost` and `127.0.0.1` stand in for same-site and cross-site.) |
| Contract tests after refresh | 23 passed; `sync-portline-contract.py --check` passes |
| Pickup request (job creation) live against the local Portline | `POST /api/pickup-requests` created one request; the repeated call was idempotent (1 row) |
| Backup and restore drill (local PostgreSQL, real `pg_dump`/`pg_restore`) | DRILL PASSED: row counts of every table, alembic version and foreign keys identical |
| Preflight, no external credentials (today's reality) | 7 PASS, **0 FAIL, 8 BLOCKED**, 1 WARN, 1 LOCAL; exit code 2 |
| Preflight, local stand-ins | 9 PASS, **7 LOCAL**, 2 FAIL (clamd has no official signature database; LLM is the fake provider: both correct), 2 BLOCKED. LOCAL items are explicitly not real-provider verification. Log: `docs/verification/logs/preflight_local.out` |

### 16.3 Portline staging compatibility
Reviewed against the supplied Portline contract (changelog "Unreleased" after 1.0.0). **No genuine incompatibility.**
- 19 event schemas identical; envelope, event names, HMAC v2, `X-Api-Key` and `Idempotency-Key` unchanged.
- OpenAPI changes are additive only: demo-login endpoints (unused), `sort=updated_asc` and `cursor` on `GET /api/jobs` (already used by the poller), optional new fields on Shipment, Truck and Driver. No removed operations, no changed required fields.
- Job creation (`POST /api/pickup-requests`), assignment (`truck.assigned` inbound), delivery (`delivery.completed`, `pod.uploaded`) match.
- **Cancellation:** Portline's contract has no cancellation event or endpoint and job status is a free string, so a cancelled job cannot be mirrored in either direction. This is a missing capability in the contract, not an incompatibility. Fortline's `cancelled` status stays local. A draft contract is in `docs/PORTLINE_CANCELLATION_CONTRACT_PROPOSAL.md`: **pending joint approval, not agreed, not implemented**.
- Fortline does not emit six of the nine events Portline accepts (`container.released`, `shipment.held`, `vessel.departed`, `cutoff.at_risk`, `free_days.running_out`, `document.approved`); it emits `exception.opened`, `exception.resolved`, `shipment.customs_cleared`. Informational.
- The earlier local 23 / 23 integration suite was not repeated: no relevant behaviour changed.
- **BLOCKED:** the live staging run (no Portline staging URL or credentials). Steps: checklist section 7.

### 16.4 External services still requiring credentials (all BLOCKED, none claimed)
1. S3-compatible bucket and the app and admin credentials (policies ready in `docs/storage/`).
2. ClamAV private service with the official signature database.
3. LLM provider API key.
4. Render dashboard values for every `sync: false` variable.
5. Portline staging URL and credentials.
6. A domain you own, if profile B (recommended) is chosen.
7. Redis (Render Key Value), only if more than one API instance is wanted.
8. Production database access for the restore drill, and a machine with Docker registry access for the official-base-image rebuild.

### 16.5 Remaining production blockers
Items 1 to 5 above are required. Item 6 is required to remove stored tokens from the browser; without it profile A applies (tokens in `localStorage`, mitigated by a 15-minute access token). Items 7 and 8 are required only for scaling out and for the final image verification. Known limits that remain: no Portline cancellation in the contract (proposal pending joint approval); access tokens outlive sign-out until they expire; analysts see all shipments by design; single-tenant.

### 16.6 Recommendation
**NO-GO.** The remaining code work is complete and verified locally. What stands between this and production is the external verification listed in 16.4, which needs credentials and infrastructure that were not available. Closing `MARITERA_FINAL_STAGING_CHECKLIST.md` (all sections) with a clean `staging_preflight.py` run, no FAIL, BLOCKED or LOCAL, is the gate for a GO.

## 17. Final release consolidation (19 December 2026)

This is one consolidated release: the working tree contains **all** work from the first audit, from the earlier `Maritera-final.zip`, and from the follow-up. It is not a separate or partial release.

### 17.1 Consistency review of the latest changes
Reviewed: migration 011 and indexes, the Redis limiter and fallback, session configuration, Render variables, Portline contract, preflight, and the backup scripts. Defects found and fixed:
- **Redis client construction could fail a request.** `_redis()` ran outside the `try`, so a missing `redis` package or a bad URL would have raised from the rate limiter on every request. It is now inside the guarded block and degrades to per-process limits. Regression test added (`test_broken_redis_client_construction_never_fails_a_request`).
- **`.env.example` omitted the new settings** (malware scanner, ClamAV, Redis URL, HMAC v2, cookie, key rotation). Added, with safe defaults.
- **`.gitignore` would have kept the S3 policy files off GitHub.** The rule `storage/` also matched `docs/storage/` (`iam-policy-app.json`, `bucket-policy.json`, `lifecycle.json`). It is now `/storage/` (top-level runtime folder only). Verified: the three files and `app/storage/` are no longer ignored; `storage/` still is.
Checked and fine: migration 011 is idempotent on fresh databases (guards with the inspector) and matches the models; the Dockerfile installs from `pyproject.toml`, so `redis` is in the next image build (the Docker images tested earlier were built before this dependency was added); CI (`ruff`, `pytest`, `docker build`) needs no change, and the five Redis-only tests are reported as skipped when no server is present; `render.yaml` parses and every `sync: false` variable is listed in the checklist; the preflight and backup drill behave as documented.

### 17.2 Cancellation
`docs/PORTLINE_CANCELLATION_CONTRACT_PROPOSAL.md` specifies the proposed event(s), fields, authentication and signature, duplicate and retry behaviour, late-event handling, terminal-state rules, the work each side would need, and seven open decisions. **Pending joint approval. Not agreed with Portline, not implemented, Portline not modified.**

### 17.3 Local versus external verification
See the matrix at the top of `MARITERA_FINAL_STAGING_CHECKLIST.md`. Everything in the "verified locally" column proves the code path on this machine; every external service remains unverified and BLOCKED. Test-only throwaway credentials appear in `docs/verification/scripts/` (they exist only for local harness runs; see its README).

### 17.4 Latest relevant test results
| Check | Result |
|---|---|
| Rate-limit and hardening test files, real Redis server | 64 passed, 0 skipped |
| Same files, no Redis server | 59 passed, 5 skipped (Redis-only tests) |
| `ruff check app tests scripts` | passed |
| Last full backend suite on fresh PostgreSQL (before the final small fix) | 240 passed, 0 failed, 0 skipped |
| Migration 011 verification | 13 / 13 |
| `Publish-MariteraRelease.ps1`, real script, 14 scenarios (PowerShell 7.4.6 on Linux, local stand-in for GitHub) | 14 / 14 passed; not run on Windows PowerShell 5.1 or against real GitHub |

### 17.5 Publishing to GitHub
`docs/GITHUB_PUSH_INSTRUCTIONS.md` and `scripts/release/Publish-MariteraRelease.ps1` publish this single consolidated release to the existing `origin/main` without force, without touching the remote, and only after you type `PUSH`.
Verified by running the real script (PowerShell 7.4.6 on Linux) in 14 scenarios against a local stand-in for GitHub (all passed; details in the instructions). That run found and fixed two script defects (a one-line git result read as its first character; `git add` refusing paths excluded by `.gitignore`, which the script now skips and reports) and exposed the `.gitignore` repository defect in 17.1. **Not verified:** Windows PowerShell 5.1, your real remote and credentials. **Nothing has been pushed.**

### 17.6 Decision
**NO-GO.** Unchanged: production readiness requires the external verification listed in `MARITERA_FINAL_STAGING_CHECKLIST.md`.
