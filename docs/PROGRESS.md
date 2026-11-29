# Fortline Project Progress & Integration Tracking

## Status
- **Current Branch**: `feature/portline-integration`
- **Active Task**: Portline Parent System Integration & Verification

## Deployment Notes & Risks
- **Deployment risk**: SQLite file storage on ephemeral hosts; decide the database for the deploy phase.
- While local development and quick tests use SQLite (`nexus.db` / `tmp_path`), production and Compose stacks run PostgreSQL 16 (`psycopg` 3.2+).
- System-to-system webhook and contract test suites are verified to pass identically on both SQLite and PostgreSQL.

## Milestone Progress
- [x] **Step 1: Contract Sync & Verification** (Commit `c2910cd`)
  - Pinned OpenAPI 3.1.0 contract and all 18 event schemas from Portline.
  - Added `scripts/sync-portline-contract.py` with `--check` CI support.
  - Contract schema validation tests in `tests/contract/test_portline_contract.py`.
- [x] **Step 2: Database Migration (005)** (Commit `7edcbd5`)
  - Added `jobs`, `legs`, `road_leg_snapshot`, `outbox_events`, `inbound_events` tables.
  - Extended `shipments` with ocean carrier fields (`job_ref`, `container_no`, `booking_no`, cutoffs).
  - Renamed previous document queue table to `document_jobs` to free `jobs` namespace.
  - Tested reversible downgrade and upgrade.
- [x] **Step 3: Webhook Receiver & Verification** (Commit `8b90056` & `test(webhook): close gaps`)
  - Implemented `POST /api/integrations/portline/events` and `/api/v1/...` alias.
  - Mutual HMAC-SHA256 signature verification over raw request body bytes with `PORTLINE_TO_FORTLINE_SECRET`.
  - Replay protection with strict $\pm 300\text{s}$ tolerance window.
  - Idempotency-Key matching check against payload `event_id` (400 if mismatched).
  - Deduplication via `inbound_events.event_id` unique constraint.
  - Non-regressive state machine: older out-of-order events never move leg or snapshot status backwards.
  - Verified against live Portline Docker stack in Compose with 5/5 outbox events delivered.
- [x] **Step 4: PortlineClient + Outbox Dispatcher + Poll Repair** (Commit `feat(client): PortlineClient, outbox dispatcher and poll repair`)
  - Typed `PortlineClient` with HMAC request signing, circuit breaker (CLOSED/OPEN/HALF_OPEN), exponential backoff & jitter.
  - Atomic transactional outbox enqueueing (`enqueue_outbound_event`) ensuring zero events on rolled-back transactions.
  - Outbox dispatcher with dead-letter queue after 5 attempts, replay endpoint `POST /api/integrations/portline/outbox/{event_id}/replay`.
  - Poll repair `POST /api/integrations/portline/poll-repair` reconciling jobs via `GET /api/jobs?updated_since=`.
  - Live verified: dispatched `shipment.held` and `document.approved` to live Portline API and verified receipt in Portline's `inbound_events` table.
- [x] **Step 5: Cross-System Rules & Playbooks** (Commit `1a88f57`)
  - Added eight deterministic cross-system rules with configurable thresholds, per-rule enable flags, both-system evidence, suggested actions, unit boundary coverage, and playbooks under `docs/playbooks/`.
- [/] **Step 6: Journey Endpoint & UI Integration** (Commits `5095b37`, `f6a6f57`, current)
  - Added authenticated `GET /api/jobs/{job_ref}/journey` with ordered legs, source badges, UTC times, Portline road snapshot, and Fortline ocean fields.
  - Added Portline parent-system health, contract version, key status, outbox counts, dead-letter count, circuit state, and offline/retry UI.
  - Added the `/journey` shipment-detail view with source badges, ordered multimodal legs, last-event times rendered in IST, loading/empty/error states, and the exact stack start command on Portline failures.
- [/] **Step 7: Scenario Runner & Stack Scripts** (Commit `e15577d`)
  - Added real-Portline scenario runner for happy export, late truck, import pickup, and customs hold; added webhook fault injector, combined dev-stack scripts, and root `.dockerignore`. Admin UI buttons and the full `sahyadri` scenario remain next.
- [/] **Step 8: Regression & Final Verification**
  - Step A completed: migration `006_portline_jobs_name` separates the Portline table as `portline_jobs` and preserves the legacy document queue as `document_jobs`.
  - The document worker now logs startup/claim failures loudly and records a heartbeat exposed by `/health` and `/ready`.
  - Docker evidence: `nexus_fde-worker-1 Up`; sample Intake document transitioned from `uploaded / parse queued` to `parsed / parse succeeded`.

NEXT STEP: prove the Sahyadri scenario, reverse event delivery, and fail-closed webhook facts in Step B.

## Step B evidence (2026-11-29)
- Fortline received the real Portline event stream: `job.created` (3), `truck.assigned` (1), and `truck.departed_pickup` (1), all `processed`; projections exist in `portline_jobs`, `legs`, and `road_leg_snapshot`.
- Reverse direction verified for `JOB-2026-000047`: Fortline outbox `shipment.held` is `delivered`, `attempts=1`, empty error; Portline `inbound_events` records the same event as `processed`.
- Fail-closed webhook verified inside the API container: empty inbound configuration returns HTTP 401 `inbound_auth_unconfigured`, including when the obsolete `outbound` value is presented.
- Sahyadri scenario is blocked by a Portline-side database error during its public `POST /api/jobs`: `StringDataRightTruncation`, default `truck_type='Container truck'` into `varchar(16)`. Portline was not edited, per scope.

## Step C progress
- Added admin-only Portline scenario endpoint and Integrations buttons for happy export, late truck, import pickup, and customs hold.
- Added the labelled `Test tool` fault-injector panel with the exact CLI entrypoint and fail-safe secret handling.
- Added the Settings Portline connection panel with base URL, key status, last sync, health, and unreachable/start-command state.
- Frontend build evidence: `npm run build` passed.

## Step D progress
- Added `docker-compose.stack.yml` with Portline Postgres/API/web and Fortline DB/API/web/document-worker services, healthchecks, preserved named volumes, and service DNS wiring.
- `scripts/dev-stack.ps1` now starts the combined stack and waits for Fortline `/health` and `/ready` plus Portline `/health`.
- `scripts/demo-run.ps1` starts the stack, calls all four admin scenario endpoints, prints real failures, URLs, and the click checklist.
- Combined-stack evidence: all seven services `Up`; Fortline `/health` reports document worker `running`; Portline `/health` returns `{"status":"ok"}`; frontend returns HTTP 200.
- Demo limitation: all four scenario calls returned HTTP 502 because Portline's public job creation still fails on its existing `varchar(16)`/`Container truck` database mismatch. Portline was not edited.
