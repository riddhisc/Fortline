# ADR 0001: Transactional Outbox Pattern vs Integration Sync Runs

## Status
Accepted

## Context
In Fortline, we connect to Portline (our parent road-logistics system) via an event-driven JSON API and webhooks. When Fortline actions occur (such as customs clearance, container release, holds, exceptions, approvals), Fortline must notify Portline reliably without distributed transactions (2PC).

Historically, the Fortline codebase had an existing `sync_runs` table that recorded batch synchronization and health audits across external integrations. During the integration with Portline, a new table `outbox_events` was introduced. We must clarify why `outbox_events` exists alongside `SyncRun` and why they serve fundamentally distinct architectural purposes.

## Decision
We retain `outbox_events` as the dedicated transactional message outbox and continue using `SyncRun` as an operational audit and telemetry log:

1. **Transactional Guarantee (Dual-Write Problem)**:
   - `outbox_events` rows are written in the exact same relational database transaction as the domain model updates (e.g. updating a shipment leg or customs status).
   - If the database transaction rolls back, the outbox event rolls back. If it commits, the event is guaranteed to be saved.
   - `outbox_events` requires strict delivery semantics: pending status, event envelope JSON payload, monotonic retry counters (`attempts`), exponential backoff timestamping (`next_retry_at`), idempotency keys (`event_id`), and terminal states (`delivered`, `dead_letter`).

2. **Operational Telemetry & Observability (`SyncRun`)**:
   - `sync_runs` is designed for run-level audit trails, batch tracking, historical HTTP response codes, latency profiling, and cross-connector metrics (e.g., ICEGATE, FASTag, Portline).
   - Whenever the outbox background worker attempts to dispatch an event, it logs a `SyncRun` entry recording the HTTP outcome, latency, batch ID, and connector name.
   - Using `SyncRun` as a transactional message queue would couple external message sequencing and payload delivery state with telemetry auditing, leading to concurrency contention and schema pollution.

## Consequences
- **Positive**: Clean separation of concerns. `outbox_events` guarantees at-least-once transactional message dispatch without risking phantom events or missed deliveries. `SyncRun` provides clear operational observability in the UI and health dashboards.
- **Positive**: Zero coupling to external network availability during the core request transaction.
- **Maintenance**: The background outbox dispatcher queries `outbox_events` and records telemetry in `SyncRun`.
