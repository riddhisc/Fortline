# Phase 3 data migration check

Migration `004_phase3_documents_jobs` upgraded the restored Phase 2 PostgreSQL schema successfully. The downgrade was then tested against the scratch database and returned it to `003_phase2_exceptions`; `shipments=1` remained and the three Phase 3 tables were absent.

For the live database, all pre-existing shipment/business tables retained their baseline row counts and checksums. The `shipments` checksum remained:

`a683e9ad246f316bcf7f6b2f0dc0dcfb090225ef7dd1cdaeaf0ff736445cb9ed`

New Phase 3 rows are expected: `documents=1`, `document_pages=1`, and `jobs=1`, created by the local upload verification. The user checksum differs from the baseline only because the verification login updates `users.last_login_at`; no user identity, role, or password data was migrated or changed.

No shipment data was lost or altered unexpectedly.
