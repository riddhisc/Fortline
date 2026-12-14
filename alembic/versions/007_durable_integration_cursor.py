"""Persist Portline poll progress across API and worker restarts."""

import sqlalchemy as sa

from alembic import op

revision = "007_durable_integration_cursor"
down_revision = "006_portline_jobs_name"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if "integration_cursors" in sa.inspect(op.get_bind()).get_table_names():
        return
    op.create_table(
        "integration_cursors",
        sa.Column("name", sa.String(80), primary_key=True),
        sa.Column("watermark", sa.DateTime(timezone=True), nullable=True),
        sa.Column("query_started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("next_cursor", sa.String(512), nullable=True),
        sa.Column("poll_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    if "integration_cursors" in sa.inspect(op.get_bind()).get_table_names():
        op.drop_table("integration_cursors")
