"""Separate Portline jobs from the legacy document worker jobs table."""

import sqlalchemy as sa

from alembic import op


revision = "006_portline_jobs_name"
down_revision = "005_portline_integration"
branch_labels = None
depends_on = None


def _rename_indexes(bind, old: str, new: str) -> None:
    inspector = sa.inspect(bind)
    for index in inspector.get_indexes(old):
        name = index["name"]
        if name.startswith("ix_jobs_"):
            op.execute(sa.text(f'ALTER INDEX "{name}" RENAME TO "{name.replace("ix_jobs_", "ix_portline_jobs_", 1)}"'))


def upgrade() -> None:
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if "jobs" in tables and "portline_jobs" not in tables:
        _rename_indexes(bind, "jobs", "portline_jobs")
        op.rename_table("jobs", "portline_jobs")
    if "worker_heartbeats" not in tables:
        op.create_table(
            "worker_heartbeats",
            sa.Column("worker_name", sa.String(64), primary_key=True),
            sa.Column("status", sa.String(24), nullable=False),
            sa.Column("message", sa.Text(), nullable=False, server_default=""),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )


def downgrade() -> None:
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if "worker_heartbeats" in tables:
        op.drop_table("worker_heartbeats")
    if "portline_jobs" in tables and "jobs" not in tables:
        _rename_indexes(bind, "portline_jobs", "jobs")
        op.rename_table("portline_jobs", "jobs")
