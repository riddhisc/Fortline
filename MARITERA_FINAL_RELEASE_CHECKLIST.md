# MARITERA final release checklist

Status labels: RESOLVED / PARTIALLY RESOLVED / BLOCKED / NOT STARTED. Nothing is ticked that was not evidenced; details in `MARITERA_FINAL_BLOCKER_RESOLUTION.md` and `MARITERA_RELEASE_READINESS.md`.

## Automated

- [x] RESOLVED Lint clean (`ruff check app tests`)
- [x] RESOLVED Backend suite on SQLite: 195 passed
- [x] RESOLVED Backend suite on fresh PostgreSQL 16.15: 195 passed
- [x] RESOLVED Migrations upgrade from empty DB to `009_refresh_tokens`; downgrade/re-upgrade 009→005→009
- [x] RESOLVED Migration script and CI job added (`scripts/check_migrations.py`); first GitHub run still to be confirmed
- [x] RESOLVED S3 code paths (moto): privacy, SSE, error classification, key validation, orphan cleanup, fail-closed config
- [x] RESOLVED Polling: resume, outage, invalid cursor, lease, truncation, restart (SQLite + PostgreSQL)
- [x] RESOLVED Backend refresh rotation, reuse detection, logout revocation, cookie and origin checks (12 tests)
- [ ] NOT STARTED SPA switch to in-memory access token + cookie
- [ ] PARTIALLY RESOLVED Rate limiting (single instance only)

## A. Manual S3 verification (BLOCKED: needs a real bucket)

Prerequisites: private bucket, no public ACL/policy, Block Public Access on, a credential limited to `s3:GetObject/PutObject/DeleteObject` on `bucket/*` and `s3:ListBucket`/`HeadBucket` on the bucket; set the S3 variables in Render as secrets. Use test data only.

1. Upload: as analyst, `POST /api/v1/documents` with a small PDF → 202. Record the object key in the provider console. Expected: object exists, encryption shown as SSE, no public URL works (`curl` the object URL → 403).
2. Authenticated download: `GET /api/v1/documents/{id}/file` with a valid token → 200, bytes match (compare SHA-256).
3. Unauthorized download: no token → 401; viewer not assigned to the shipment → 403/404; tampered id → 404.
4. Deletion: admin `DELETE /api/v1/documents/{id}` → 204; object gone from the bucket; analyst/viewer → 403.
5. Restart: redeploy/restart the API; download an old document → 200 (proves data is off the instance disk).
6. Outage: revoke the key (or block egress) → download returns **503 `storage_unavailable`** (not 404), `/ready` returns 503 within ~10 s, `/health` returns degraded within the probe timeout. Restore → both return to normal without restart; re-download works.
7. Failed upload: during the outage upload → error and no new `documents` row / object after recovery.
8. Backup/restore: enable bucket versioning or provider backup; delete an object by hand, restore the previous version, download succeeds; restore a database backup and confirm every `storage_key` resolves (list keys vs. table).
9. Sign-off: record date, provider, region, tester, results. Do not paste secrets.

## B. Manual Maritera–Portline staging test (BLOCKED: needs Portline staging)

Prerequisites: Portline staging URL; `PORTLINE_BASE_URL`, `PORTLINE_API_KEY`, `PORTLINE_INBOUND_API_KEY`, both HMAC secrets set identically on both sides; both services on the same code level (v2 header support); clocks within tolerance (NTP).

Run in order and record request ids, event ids and timestamps for each:

1. Job creation in Maritera → Portline job exists (`job_ref` matches); outbox event `delivered`.
2. Truck assignment → event arrives in Maritera; journey shows the leg.
3. Pickup, departure, 4. gate-in → each event once, in order; timeline order matches Portline timestamps.
5. Delay → exception created in Maritera with evidence; 6. resolve exception → Portline receives the resolution event.
7. Customs clearance, 8. delivery, 9. proof of delivery → statuses and POD reference visible.
10. Duplicate webhook: replay the same signed event id → 2xx idempotent, no duplicate event row.
11. Invalid HMAC: alter one byte of the body or signature → 401/403, nothing stored.
12. Stale timestamp (older than tolerance) → rejected; v1-only header accepted only while `HMAC_REQUIRE_V2=false`; then set `HMAC_REQUIRE_V2=true` and confirm v1-only is rejected.
13. Outage/recovery: stop Portline, create/update jobs in Maritera → outbox retries with backoff, circuit opens; restart Portline → events deliver, no duplicates, order preserved per job.
14. Replay/reconciliation: delete one event on the Maritera side, run `POST /api/v1/portline/poll-repair` → event re-ingested once. With more than 500 jobs, confirm `truncated` handling (Portline pagination required, see blocker P0).
15. Sign-off with evidence links.

## C. Pre-launch gates

- [ ] BLOCKED A and B signed off
- [ ] PARTIALLY RESOLVED Portline keyset pagination written and tested; deploy Portline and re-test on staging
- [ ] NOT STARTED Portline rate limit / bulk events for backfill
- [ ] NOT STARTED Decide and schedule auth hardening (pre-launch if real customers)
- [ ] NOT STARTED `HMAC_REQUIRE_V2=true`
- [ ] NOT STARTED Paid always-on Render instance; keep exactly 1 instance unless Valkey rate limiting is added
- [ ] NOT STARTED Remove `build/` from the repo, add to `.gitignore`

**Current decision: NO-GO.**
