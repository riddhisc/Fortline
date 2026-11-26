"""Add the Phase 1 canonical schema and backfill prototype shipments."""

from sqlalchemy import (
    JSON,
    Column,
    DateTime,
    Integer,
    Numeric,
    String,
    inspect,
    text,
)

import app.models.entities  # noqa: F401
from alembic import op
from app.db.base import Base

revision = "002_phase1_canonical"
down_revision = "001_initial"
branch_labels = None
depends_on = None


def _add(table: str, column: Column) -> None:
    if column.name not in {c["name"] for c in inspect(op.get_bind()).get_columns(table)}:
        op.add_column(table, column)


def upgrade() -> None:
    shipment_columns = [
        Column("shipment_ref", String(40), nullable=True), Column("mode", String(16), nullable=True),
        Column("shipper_name", String(200), nullable=True), Column("consignee_name", String(200), nullable=True),
        Column("vessel_name", String(160), nullable=True), Column("voyage_no", String(80), nullable=True),
        Column("bl_number", String(100), nullable=True), Column("container_numbers", JSON, nullable=True),
        Column("currency", String(8), nullable=True), Column("declared_value", Numeric(14, 2), nullable=True),
        Column("declared_gross_weight_kg", Numeric(12, 3), nullable=True), Column("declared_net_weight_kg", Numeric(12, 3), nullable=True),
        Column("declared_package_count", Integer, nullable=True), Column("eta", DateTime(timezone=True), nullable=True),
        Column("assigned_to", String(36), nullable=True), Column("source", String(24), nullable=True),
        Column("extra", JSON, nullable=True),
    ]
    for column in shipment_columns:
        _add("shipments", column)
    for column in [Column("actor_id", String(36), nullable=True), Column("action", String(120), nullable=True),
                   Column("entity_type_canonical", String(80), nullable=True), Column("before", JSON, nullable=True),
                   Column("after", JSON, nullable=True), Column("ip", String(64), nullable=True), Column("request_id", String(64), nullable=True)]:
        _add("audit_log", column)
    bind = op.get_bind()
    for name in ("users", "shipment_items", "shipment_events", "import_batches", "rule_configs"):
        Base.metadata.tables[name].create(bind=bind, checkfirst=True)
    bind.execute(text("UPDATE shipments SET shipment_ref=reference_no WHERE shipment_ref IS NULL"))
    bind.execute(text("UPDATE shipments SET currency=agreed_currency WHERE currency IS NULL"))
    bind.execute(text("UPDATE shipments SET mode='sea' WHERE mode IS NULL"))
    bind.execute(text("UPDATE shipments SET source='import' WHERE source IS NULL"))
    bind.execute(text("UPDATE shipments SET container_numbers='[]' WHERE container_numbers IS NULL"))
    bind.execute(text("UPDATE shipments SET extra='{}' WHERE extra IS NULL"))
    bind.execute(text("UPDATE shipments SET shipper_name=(SELECT name FROM suppliers WHERE suppliers.id=shipments.supplier_id) WHERE shipper_name IS NULL OR shipper_name=''"))


def downgrade() -> None:
    bind = op.get_bind()
    for name in ("rule_configs", "import_batches", "shipment_events", "shipment_items", "users"):
        Base.metadata.tables[name].drop(bind=bind, checkfirst=True)
    # SQLite cannot reliably drop columns across supported versions; the
    # downgrade is therefore intentionally conservative and preserves data.
