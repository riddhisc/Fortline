# Changelog - Portline Contracts

## [Unreleased]
### Added
- `GET /api/auth/options` and `POST /api/auth/demo-login`: optional one-click read-only demo sign-in, off unless `DEMO_LOGIN_ENABLED=true`.
- `GET /api/jobs` accepts opt-in `sort=updated_asc` and `cursor` for keyset pagination over `(updated_at, job_ref)`. The next cursor is returned in the `X-Next-Cursor` response header and `X-Pagination: keyset` is always sent in this mode. The response body and the default ordering are unchanged; an invalid cursor returns 422 `invalid_cursor`.

### Changed
- OpenAPI freshness checks now compare API paths and schema properties, ignoring FastAPI patch-version metadata.

## [1.0.0] - 2026-11-26
### Added
- Standardized event envelope schema (`schema_version: "1"`).
- Outbound event schemas: `job.created`, `truck.assigned`, `truck.departed_pickup`, `container.gated_in_port`, `road_leg.delayed`, `truck.arrived_consignee`, `delivery.completed`, `pod.uploaded`, `truck.compliance_issue`.
- Inbound event schemas: `shipment.customs_cleared`, `container.released`, `shipment.held`, `vessel.departed`, `cutoff.at_risk`, `free_days.running_out`, `exception.opened`, `exception.resolved`, `document.approved`.
- REST API contracts for jobs, pickup requests, available trucks, and events.
- HMAC-SHA256 request signing protocol with replay prevention.
- Transactional outbox pattern specification.
