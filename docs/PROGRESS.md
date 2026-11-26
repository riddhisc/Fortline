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
- [ ] **Step 4: PortlineClient + Outbox Dispatcher + Poll Repair**
- [ ] **Step 5: Cross-System Rules & Playbooks**
- [ ] **Step 6: Journey Endpoint & UI Integration**
- [ ] **Step 7: Scenario Runner & Stack Scripts**
- [ ] **Step 8: Final Verification & Audit**
