"""Persist the original ``updated_since`` of an in-flight poll and a poll lease for concurrency safety."""

import sqlalchemy as sa

from alembic import op

revision = "008_cursor_query_since"
down_revision = "007_durable_integration_cursor"
branch_labels = None
depends_on = None


def _columns() -> set[str]:
    inspector = sa.inspect(op.get_bind())
    if "integration_cursors" not in inspector.get_table_names():
        return set()
    return {c["name"] for c in inspector.get_columns("integration_cursors")}


def upgrade() -> None:
    cols = _columns()
    for name in ("query_since", "locked_until"):
        if cols and name not in cols:
            op.add_column("integration_cursors", sa.Column(name, sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    cols = _columns()
    for name in ("locked_until", "query_since"):
        if name in cols:
            with op.batch_alter_table("integration_cursors") as batch:
                batch.drop_column(name)
