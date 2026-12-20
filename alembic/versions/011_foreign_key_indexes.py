"""Index the foreign-key columns that had no index.

Without them, filtering by owner (the viewer scope uses shipments.assigned_to) and deleting a parent row
scan the whole child table.

Revision ID: 011_foreign_key_indexes
Revises: 010_document_soft_delete
"""

import sqlalchemy as sa

from alembic import op

revision = "011_foreign_key_indexes"
down_revision = "010_document_soft_delete"
branch_labels = None
depends_on = None

INDEXES = [
    ("audit_log", "actor_id"), ("exception_events", "actor_id"), ("exceptions", "assigned_to"),
    ("exceptions", "document_id"), ("exceptions", "resolved_by"), ("import_batches", "user_id"),
    ("invoices", "source_file_id"), ("packing_lists", "source_file_id"), ("proposed_actions", "exception_id"),
    ("proposed_actions", "investigation_id"), ("rule_configs", "updated_by"), ("shipments", "assigned_to"),
    ("shipments", "supplier_id"), ("tracking_events", "source_file_id"),
]


def _names(table: str) -> set[str]:
    return {i["name"] for i in sa.inspect(op.get_bind()).get_indexes(table)}


def upgrade() -> None:
    # A fresh database is built from the current models (migration 001), which already contain these indexes.
    for table, column in INDEXES:
        name = f"ix_{table}_{column}"
        if name not in _names(table):
            op.create_index(name, table, [column])


def downgrade() -> None:
    for table, column in INDEXES:
        name = f"ix_{table}_{column}"
        if name in _names(table):
            op.drop_index(name, table_name=table)
