"""Add the canonical Phase 2 exception engine tables."""

from uuid import uuid4

from sqlalchemy import JSON, Column, DateTime, Integer, String, Text, inspect, text
from sqlalchemy.dialects.postgresql import JSONB

import app.models.entities  # noqa: F401
from alembic import op
from app.db.base import Base

revision = "003_phase2_exceptions"
down_revision = "002_phase1_canonical"
branch_labels = None
depends_on = None

JsonType = JSON().with_variant(JSONB, "postgresql")


def _add(table: str, column: Column) -> None:
    if column.name not in {c["name"] for c in inspect(op.get_bind()).get_columns(table)}:
        op.add_column(table, column)


def upgrade() -> None:
    columns = [
        Column("document_id", String(36), nullable=True),
        Column("scope", String(24), nullable=True),
        Column("title", String(240), nullable=True),
        Column("summary", Text, nullable=True),
        Column("fingerprint", String(128), nullable=True),
        Column("assigned_to", String(36), nullable=True),
        Column("resolved_at", DateTime(timezone=True), nullable=True),
        Column("resolved_by", String(36), nullable=True),
        Column("resolution_note", Text, nullable=True),
        Column("version", Integer, nullable=True),
    ]
    for column in columns:
        _add("exceptions", column)
    bind = op.get_bind()
    for name in ("exception_events", "required_documents"):
        Base.metadata.tables[name].create(bind=bind, checkfirst=True)
    rule_configs = Base.metadata.tables["rule_configs"]
    defaults = [
        ("SHP_NO_UPDATE", "medium", {"no_update_days": 7}),
        ("SHP_ETA_DELAY", "medium", {"delay_days_medium": 1, "delay_days_high": 5}),
        ("SHP_CUSTOMS_HOLD", "high", {}),
        ("SHP_MISSING_FIELDS", "medium", {}),
    ]
    for code, severity, params in defaults:
        exists = bind.execute(text("select 1 from rule_configs where rule_code=:code"), {"code": code}).first()
        if not exists:
            bind.execute(rule_configs.insert().values(rule_code=code, enabled=True, severity=severity, params=params))
    bind.execute(text("UPDATE exceptions SET scope='shipment' WHERE scope IS NULL"))
    bind.execute(text("UPDATE exceptions SET title=rule_code WHERE title IS NULL OR title=''"))
    bind.execute(text("UPDATE exceptions SET summary=rule_code WHERE summary IS NULL OR summary=''"))
    bind.execute(text("UPDATE exceptions SET version=1 WHERE version IS NULL"))
    if bind.dialect.name == "postgresql":
        bind.execute(text("UPDATE exceptions SET fingerprint=md5(id::text || coalesce(evidence::text,'')) WHERE fingerprint IS NULL OR fingerprint=''"))
    else:
        from hashlib import md5
        rows = bind.execute(text("SELECT id, evidence FROM exceptions WHERE fingerprint IS NULL OR fingerprint=''")).fetchall()
        for r_id, ev in rows:
            fp = md5(f"{r_id}{ev or ''}".encode()).hexdigest()
            bind.execute(text("UPDATE exceptions SET fingerprint=:fp WHERE id=:id"), {"fp": fp, "id": str(r_id)})
    bind.execute(text("UPDATE exceptions SET status='auto_resolved' WHERE status='resolved'"))
    # On a fresh database migration 001 (create_all) already built these from the ORM models.
    existing_indexes = {i["name"] for i in inspect(bind).get_indexes("exceptions")}
    if "ix_exceptions_status_severity" not in existing_indexes:
        op.create_index("ix_exceptions_status_severity", "exceptions", ["status", "severity"])
    if "ix_exceptions_shipment_detected" not in existing_indexes:
        op.create_index("ix_exceptions_shipment_detected", "exceptions", ["shipment_id", "detected_at"])
    if "uq_exceptions_active_fingerprint" not in existing_indexes:
        op.create_index(
            "uq_exceptions_active_fingerprint",
            "exceptions",
            ["shipment_id", "rule_code", "fingerprint"],
            unique=True,
            postgresql_where=text("status NOT IN ('resolved', 'auto_resolved', 'dismissed')"),
            sqlite_where=text("status NOT IN ('resolved', 'auto_resolved', 'dismissed')"),
        )
    if bind.dialect.name == "postgresql":
        op.create_check_constraint("ck_exceptions_scope", "exceptions", "scope IN ('shipment','document','cross')")
        op.create_check_constraint("ck_exceptions_severity", "exceptions", "severity IN ('low','medium','high','critical')")
        op.create_check_constraint("ck_exceptions_version", "exceptions", "version > 0")

    rows = bind.execute(text("select id, created_at from exceptions")).fetchall()
    event_table = Base.metadata.tables["exception_events"]
    from datetime import datetime, timezone
    from uuid import UUID as _UUID
    for exception_id, created_at in rows:
        exc_uuid = _UUID(str(exception_id)) if not isinstance(exception_id, _UUID) else exception_id
        if isinstance(created_at, str):
            try:
                dt = datetime.fromisoformat(created_at)
            except Exception:
                dt = datetime.now(timezone.utc)
        elif isinstance(created_at, datetime):
            dt = created_at
        else:
            dt = datetime.now(timezone.utc)
        bind.execute(event_table.insert().values(id=uuid4(), exception_id=exc_uuid, event_type="created",
            body="Migrated from prototype exception", payload={}, created_at=dt, updated_at=dt))


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for name in ("ck_exceptions_version", "ck_exceptions_severity", "ck_exceptions_scope"):
            op.drop_constraint(name, "exceptions", type_="check")
    for name in ("uq_exceptions_active_fingerprint", "ix_exceptions_shipment_detected", "ix_exceptions_status_severity"):
        op.drop_index(name, table_name="exceptions")
    bind = op.get_bind()
    Base.metadata.tables["required_documents"].drop(bind=bind, checkfirst=True)
    Base.metadata.tables["exception_events"].drop(bind=bind, checkfirst=True)
