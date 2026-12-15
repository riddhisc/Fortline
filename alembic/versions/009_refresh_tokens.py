"""Server-side refresh-token records (rotation, reuse detection, logout revocation)."""

import sqlalchemy as sa

from alembic import op

revision = "009_refresh_tokens"
down_revision = "008_cursor_query_since"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if "refresh_tokens" in sa.inspect(op.get_bind()).get_table_names():
        return  # fresh database: migration 001 already built the current schema
    op.create_table(
        "refresh_tokens",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("family_id", sa.Uuid(), nullable=False, index=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    if "refresh_tokens" in sa.inspect(op.get_bind()).get_table_names():
        op.drop_table("refresh_tokens")
