"""Add Phase 3 documents, pages, and DB-backed jobs."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "004_phase3_documents_jobs"
down_revision = "003_phase2_exceptions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    existing_tables = sa.inspect(bind).get_table_names()
    uuid_type = postgresql.UUID(as_uuid=True) if bind.dialect.name == "postgresql" else sa.String(36)
    json_type = postgresql.JSONB() if bind.dialect.name == "postgresql" else sa.JSON()

    if "documents" not in existing_tables:
        op.create_table(
            "documents",
            sa.Column("id", uuid_type, primary_key=True),
            sa.Column("shipment_id", uuid_type, sa.ForeignKey("shipments.id", ondelete="SET NULL"), nullable=True),
            sa.Column("uploaded_by", uuid_type, sa.ForeignKey("users.id"), nullable=False),
            sa.Column("doc_type", sa.String(40), nullable=False, server_default="other"),
            sa.Column("doc_type_source", sa.String(16), nullable=False, server_default="system"),
            sa.Column("original_filename", sa.String(255), nullable=False),
            sa.Column("storage_key", sa.String(255), nullable=False, unique=True),
            sa.Column("mime_type", sa.String(80), nullable=False),
            sa.Column("size_bytes", sa.Integer(), nullable=False),
            sa.Column("sha256", sa.String(64), nullable=False),
            sa.Column("page_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("status", sa.String(24), nullable=False, server_default="uploaded"),
            sa.Column("status_message", sa.Text(), nullable=False, server_default=""),
            sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("doc_type IN ('commercial_invoice','bill_of_lading','packing_list','other')", name="ck_documents_doc_type"),
            sa.CheckConstraint("doc_type_source IN ('user','filename','system')", name="ck_documents_doc_type_source"),
            sa.CheckConstraint("status IN ('uploaded','processing','parsed','failed')", name="ck_documents_status"),
            sa.CheckConstraint("size_bytes >= 0 AND page_count >= 0 AND version > 0", name="ck_documents_nonnegative"),
            sa.UniqueConstraint("sha256", "uploaded_by", name="uq_documents_sha256_uploaded_by"),
        )
        op.create_index("ix_documents_shipment_id", "documents", ["shipment_id"])
        op.create_index("ix_documents_uploaded_by", "documents", ["uploaded_by"])
        op.create_index("ix_documents_doc_type", "documents", ["doc_type"])
        op.create_index("ix_documents_status", "documents", ["status"])
        op.create_index("ix_documents_sha256", "documents", ["sha256"])

    if "document_pages" not in existing_tables:
        op.create_table(
            "document_pages",
            sa.Column("id", uuid_type, primary_key=True),
            sa.Column("document_id", uuid_type, sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
            sa.Column("page_no", sa.Integer(), nullable=False),
            sa.Column("text", sa.Text(), nullable=False, server_default=""),
            sa.Column("text_source", sa.String(8), nullable=False, server_default="text"),
            sa.Column("ocr_confidence", sa.Numeric(5, 2), nullable=True),
            sa.Column("width", sa.Integer(), nullable=True),
            sa.Column("height", sa.Integer(), nullable=True),
            sa.Column("text_tsv", sa.Text(), nullable=True),
            sa.UniqueConstraint("document_id", "page_no", name="uq_document_pages_document_page"),
            sa.CheckConstraint("text_source IN ('text','ocr')", name="ck_document_pages_text_source"),
            sa.CheckConstraint("page_no > 0", name="ck_document_pages_page_no"),
        )
        op.create_index("ix_document_pages_document_id", "document_pages", ["document_id"])
        if bind.dialect.name == "postgresql":
            op.execute("ALTER TABLE document_pages DROP COLUMN text_tsv")
            op.execute("ALTER TABLE document_pages ADD COLUMN text_tsv tsvector GENERATED ALWAYS AS (to_tsvector('simple', coalesce(text, ''))) STORED")
            op.create_index("ix_document_pages_text_tsv", "document_pages", ["text_tsv"], postgresql_using="gin")

    # 001_initial imports current models and may already have created the
    # legacy queue as document_jobs. Never create a second legacy queue named
    # jobs in that case; 005 owns the Portline jobs table transition.
    if "jobs" not in existing_tables and "document_jobs" not in existing_tables:
        op.create_table(
            "jobs",
            sa.Column("id", uuid_type, primary_key=True),
            sa.Column("document_id", uuid_type, sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
            sa.Column("stage", sa.String(16), nullable=False, server_default="parse"),
            sa.Column("status", sa.String(16), nullable=False, server_default="queued"),
            sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="3"),
            sa.Column("run_after", sa.DateTime(timezone=True), nullable=False),
            sa.Column("locked_by", sa.String(120), nullable=True),
            sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("last_error", sa.Text(), nullable=False, server_default=""),
            sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("duration_ms", sa.Integer(), nullable=True),
            sa.Column("payload", json_type, nullable=False, server_default=sa.text("'{}'")),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint("stage IN ('parse','ocr')", name="ck_jobs_stage"),
            sa.CheckConstraint("status IN ('queued','running','succeeded','failed','dead')", name="ck_jobs_status"),
            sa.CheckConstraint("attempts >= 0 AND max_attempts > 0", name="ck_jobs_attempts"),
        )
        op.create_index("ix_jobs_document_id", "jobs", ["document_id"])
        op.create_index("ix_jobs_stage", "jobs", ["stage"])
        op.create_index("ix_jobs_status", "jobs", ["status"])
        op.create_index("ix_jobs_run_after", "jobs", ["run_after"])
        op.create_index("ix_jobs_status_run_after", "jobs", ["status", "run_after"])

    if bind.dialect.name == "postgresql":
        document_column = next(column for column in sa.inspect(bind).get_columns("exceptions") if column["name"] == "document_id")
        if "uuid" not in str(document_column["type"]).lower():
            op.execute("ALTER TABLE exceptions ALTER COLUMN document_id TYPE uuid USING CASE WHEN document_id::text ~ '^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[1-5][0-9a-fA-F]{3}-[89abAB][0-9a-fA-F]{3}-[0-9a-fA-F]{12}$' THEN document_id::uuid ELSE NULL END")
        op.create_foreign_key("fk_exceptions_document_id", "exceptions", "documents", ["document_id"], ["id"], ondelete="SET NULL")


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.drop_constraint("fk_exceptions_document_id", "exceptions", type_="foreignkey")
        op.execute("ALTER TABLE exceptions ALTER COLUMN document_id TYPE varchar(36) USING document_id::text")
        op.drop_index("ix_document_pages_text_tsv", table_name="document_pages")
    for index_name, table_name in (
        ("ix_jobs_status_run_after", "jobs"), ("ix_jobs_run_after", "jobs"), ("ix_jobs_status", "jobs"),
        ("ix_jobs_stage", "jobs"), ("ix_jobs_document_id", "jobs"), ("ix_document_pages_document_id", "document_pages"),
        ("ix_documents_sha256", "documents"), ("ix_documents_status", "documents"), ("ix_documents_doc_type", "documents"),
        ("ix_documents_uploaded_by", "documents"), ("ix_documents_shipment_id", "documents"),
    ):
        op.drop_index(index_name, table_name=table_name)
    op.drop_table("jobs")
    op.drop_table("document_pages")
    op.drop_table("documents")
