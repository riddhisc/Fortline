# Changelog - Portline Contracts

## [Unreleased]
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
