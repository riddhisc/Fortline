"""Add Portline integration: jobs, legs, ocean fields, road_leg_snapshot, outbox_events, inbound_events."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "005_portline_integration"
down_revision = "004_phase3_documents_jobs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    uuid_type = postgresql.UUID(as_uuid=True) if bind.dialect.name == "postgresql" else sa.String(36)
    json_type = postgresql.JSONB() if bind.dialect.name == "postgresql" else sa.JSON()

    # 1. Rename document queue table `jobs` -> `document_jobs` if it exists
    tables = sa.inspect(bind).get_table_names()
    if "jobs" in tables and "document_jobs" not in tables:
        for old_idx in ["ix_jobs_status", "ix_jobs_stage", "ix_jobs_document_id", "ix_jobs_run_after", "ix_jobs_status_run_after"]:
            try:
                op.drop_index(old_idx, table_name="jobs")
            except Exception:
                pass
        op.rename_table("jobs", "document_jobs")
        for col in ["document_id", "stage", "status", "run_after"]:
            try:
                op.create_index(f"ix_document_jobs_{col}", "document_jobs", [col])
            except Exception:
                pass

    # Drop old index if orphaned on SQLite
    for old_idx in ["ix_jobs_status", "ix_jobs_stage", "ix_jobs_document_id", "ix_jobs_run_after", "ix_jobs_status_run_after", "ix_jobs_job_ref", "ix_jobs_customer_id"]:
        try:
            bind.execute(sa.text(f"DROP INDEX IF EXISTS {old_idx}"))
        except Exception:
            pass

    # The initial migration intentionally uses current metadata create_all for
    # compatibility with the prototype. On a fresh database that means the
    # current Portline tables already exist before this historical migration is
    # replayed. Preserve them instead of attempting to create legs twice.
    existing = set(sa.inspect(bind).get_table_names())
    if {"portline_jobs", "legs", "road_leg_snapshot", "outbox_events", "inbound_events"}.issubset(existing):
        return

    # 2. Create logistics `jobs` table
    op.create_table(
        "jobs",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column("job_ref", sa.String(64), nullable=False),
        sa.Column("customer_id", sa.String(64), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="created"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("job_ref", name="uq_jobs_job_ref"),
        sa.CheckConstraint("kind IN ('export', 'import')", name="ck_jobs_kind"),
    )
    op.create_index("ix_jobs_job_ref", "jobs", ["job_ref"])
    op.create_index("ix_jobs_customer_id", "jobs", ["customer_id"])
    op.create_index("ix_jobs_status", "jobs", ["status"])

    # 3. Create `legs` table (journey legs)
    op.create_table(
        "legs",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column("job_id", uuid_type, sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("mode", sa.String(16), nullable=False),
        sa.Column("from_node", sa.String(120), nullable=False),
        sa.Column("to_node", sa.String(120), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="pending"),
        sa.Column("planned_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("planned_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column("actual_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("actual_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column("source_system", sa.String(16), nullable=False, server_default="manual"),
        sa.Column("details", json_type, nullable=False, server_default=sa.text("'{}'")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("mode IN ('road', 'rail', 'ocean')", name="ck_legs_mode"),
        sa.CheckConstraint("source_system IN ('portline', 'fortline', 'manual')", name="ck_legs_source_system"),
    )
    op.create_index("ix_legs_job_id", "legs", ["job_id"])
    op.create_index("ix_legs_job_seq", "legs", ["job_id", "seq"])

    # 4. Add ocean fields & job_ref to `shipments`
    shipment_cols = {c["name"] for c in sa.inspect(bind).get_columns("shipments")}
    ocean_cols = [
        ("job_ref", sa.String(64), True),
        ("booking_no", sa.String(120), True),
        ("pol", sa.String(80), True),
        ("pod", sa.String(80), True),
        ("etd", sa.DateTime(timezone=True), True),
        ("gate_cutoff_at", sa.DateTime(timezone=True), True),
        ("doc_cutoff_at", sa.DateTime(timezone=True), True),
        ("container_no", sa.String(40), True),
        ("seal_no", sa.String(40), True),
        ("free_days_end", sa.DateTime(timezone=True), True),
    ]
    for col_name, col_type, nullable in ocean_cols:
        if col_name not in shipment_cols:
            op.add_column("shipments", sa.Column(col_name, col_type, nullable=nullable))
    op.create_index("ix_shipments_job_ref", "shipments", ["job_ref"])

    # 5. Create `road_leg_snapshot` table
    op.create_table(
        "road_leg_snapshot",
        sa.Column("job_ref", sa.String(64), primary_key=True),
        sa.Column("truck_reg_no", sa.String(64), nullable=True),
        sa.Column("driver_name", sa.String(120), nullable=True),
        sa.Column("eta_port", sa.DateTime(timezone=True), nullable=True),
        sa.Column("eta_consignee", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(32), nullable=True),
        sa.Column("last_event_type", sa.String(64), nullable=True),
        sa.Column("last_event_time", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    # 6. Create `outbox_events` table (transactional outbox)
    op.create_table(
        "outbox_events",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column("event_id", uuid_type, nullable=False),
        sa.Column("job_ref", sa.String(64), nullable=False),
        sa.Column("event_type", sa.String(64), nullable=False),
        sa.Column("payload", json_type, nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="pending"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("next_retry_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("event_id", name="uq_outbox_events_event_id"),
    )
    op.create_index("ix_outbox_events_event_id", "outbox_events", ["event_id"])
    op.create_index("ix_outbox_events_job_ref", "outbox_events", ["job_ref"])
    op.create_index("ix_outbox_events_status", "outbox_events", ["status"])

    # 7. Create `inbound_events` table (idempotency enforcement)
    op.create_table(
        "inbound_events",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column("event_id", uuid_type, nullable=False),
        sa.Column("job_ref", sa.String(64), nullable=False),
        sa.Column("event_type", sa.String(64), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source", sa.String(32), nullable=False, server_default="portline"),
        sa.Column("payload", json_type, nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="processed"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("event_id", name="uq_inbound_events_event_id"),
    )
    op.create_index("ix_inbound_events_event_id", "inbound_events", ["event_id"])
    op.create_index("ix_inbound_events_job_ref", "inbound_events", ["job_ref"])


def downgrade() -> None:
    bind = op.get_bind()

    # Drop inbound_events
    op.drop_index("ix_inbound_events_job_ref", table_name="inbound_events")
    op.drop_index("ix_inbound_events_event_id", table_name="inbound_events")
    op.drop_table("inbound_events")

    # Drop outbox_events
    op.drop_index("ix_outbox_events_status", table_name="outbox_events")
    op.drop_index("ix_outbox_events_job_ref", table_name="outbox_events")
    op.drop_index("ix_outbox_events_event_id", table_name="outbox_events")
    op.drop_table("outbox_events")

    # Drop road_leg_snapshot
    op.drop_table("road_leg_snapshot")

    # Drop ocean fields from shipments
    op.drop_index("ix_shipments_job_ref", table_name="shipments")
    for col_name in [
        "free_days_end", "seal_no", "container_no", "doc_cutoff_at", "gate_cutoff_at",
        "etd", "pod", "pol", "booking_no", "job_ref"
    ]:
        op.drop_column("shipments", col_name)

    # Drop legs
    # On a fresh database migration 001 already built the current schema and upgrade() returned
    # early, so this index may never have been created.
    if "ix_legs_job_seq" in {i["name"] for i in sa.inspect(op.get_bind()).get_indexes("legs")}:
        op.drop_index("ix_legs_job_seq", table_name="legs")
    op.drop_index("ix_legs_job_id", table_name="legs")
    op.drop_table("legs")

    # Drop jobs
    op.drop_index("ix_jobs_status", table_name="jobs")
    op.drop_index("ix_jobs_customer_id", table_name="jobs")
    op.drop_index("ix_jobs_job_ref", table_name="jobs")
    op.drop_table("jobs")

    # Rename document_jobs back to jobs
    tables = sa.inspect(bind).get_table_names()
    if "document_jobs" in tables and "jobs" not in tables:
        op.rename_table("document_jobs", "jobs")
