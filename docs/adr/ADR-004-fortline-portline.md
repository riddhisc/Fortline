# ADR-004: Fortline and Portline boundary

Portline owns operational road jobs and truck events. Fortline owns shipments, deterministic exception evaluation, documents, approvals, and the outbound transactional outbox. Cross-system state is projected into `portline_jobs`, `legs`, and `road_leg_snapshot`; Fortline never writes directly to Portline tables.
