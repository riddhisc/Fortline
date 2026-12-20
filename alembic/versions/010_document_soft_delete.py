"""Recoverable document deletion.

Revision ID: 010_document_soft_delete
Revises: 009_refresh_tokens
"""

import sqlalchemy as sa

from alembic import op

revision = "010_document_soft_delete"
down_revision = "009_refresh_tokens"
branch_labels = None
depends_on = None


def _has_column() -> bool:
    return any(c["name"] == "deleted_at" for c in sa.inspect(op.get_bind()).get_columns("documents"))


def upgrade() -> None:
    if not _has_column():  # 001 builds the current ORM schema on a fresh database
        op.add_column("documents", sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    # Soft-deleted rows would reappear as live documents, so refuse to lose that state silently.
    if not _has_column():
        return
    pending = op.get_bind().execute(sa.text("SELECT count(*) FROM documents WHERE deleted_at IS NOT NULL")).scalar_one()
    if pending:
        raise RuntimeError(f"{pending} soft-deleted documents exist; restore or purge them before downgrading")
    op.drop_column("documents", "deleted_at")
