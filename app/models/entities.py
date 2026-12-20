import uuid
from datetime import UTC, date, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    FetchedValue,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

JsonType = JSON().with_variant(JSONB, "postgresql")


def utcnow() -> datetime:
    return datetime.now(UTC)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class RefreshToken(Base):
    """One row per issued refresh token. Rotation marks it used; reuse revokes the whole family."""

    __tablename__ = "refresh_tokens"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)  # the token's jti
    family_id: Mapped[uuid.UUID] = mapped_column(index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Supplier(Base, TimestampMixin):
    __tablename__ = "suppliers"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(200), unique=True)
    country: Mapped[str] = mapped_column(String(80), default="India")
    contact_email: Mapped[str] = mapped_column(String(200), default="")

    shipments: Mapped[list["Shipment"]] = relationship(back_populates="supplier")


class Shipment(Base, TimestampMixin):
    __tablename__ = "shipments"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    reference_no: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    supplier_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("suppliers.id"), index=True)
    carrier: Mapped[str] = mapped_column(String(120), index=True)
    origin_port: Mapped[str] = mapped_column(String(80), default="")
    destination_port: Mapped[str] = mapped_column(String(80), index=True)
    incoterm: Mapped[str] = mapped_column(String(8), default="FOB")
    expected_arrival_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    agreed_currency: Mapped[str] = mapped_column(String(8), default="INR")
    status: Mapped[str] = mapped_column(String(32), default="booked", index=True)

    # Phase 1 canonical fields. Legacy columns above remain for compatibility with
    # the prototype and are synchronized by the shipment service.
    shipment_ref: Mapped[str | None] = mapped_column(String(40), unique=True, index=True, nullable=True)
    mode: Mapped[str] = mapped_column(String(16), default="sea")
    shipper_name: Mapped[str] = mapped_column(String(200), default="")
    consignee_name: Mapped[str] = mapped_column(String(200), default="")
    vessel_name: Mapped[str] = mapped_column(String(160), default="")
    voyage_no: Mapped[str] = mapped_column(String(80), default="")
    bl_number: Mapped[str] = mapped_column(String(100), default="", index=True)
    container_numbers: Mapped[list] = mapped_column(JSON, default=list)
    currency: Mapped[str] = mapped_column(String(8), default="INR")
    declared_value: Mapped[float | None] = mapped_column(Numeric(14, 2), nullable=True)
    declared_gross_weight_kg: Mapped[float | None] = mapped_column(Numeric(12, 3), nullable=True)
    declared_net_weight_kg: Mapped[float | None] = mapped_column(Numeric(12, 3), nullable=True)
    declared_package_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    eta: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    assigned_to: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    source: Mapped[str] = mapped_column(String(24), default="manual")
    extra: Mapped[dict] = mapped_column(JSON, default=dict)

    # Ocean and Portline integration fields
    job_ref: Mapped[str | None] = mapped_column(String(64), unique=True, index=True, nullable=True)
    booking_no: Mapped[str | None] = mapped_column(String(120), nullable=True)
    pol: Mapped[str | None] = mapped_column(String(80), nullable=True)
    pod: Mapped[str | None] = mapped_column(String(80), nullable=True)
    etd: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    gate_cutoff_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    doc_cutoff_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    container_no: Mapped[str | None] = mapped_column(String(40), nullable=True)
    seal_no: Mapped[str | None] = mapped_column(String(40), nullable=True)
    free_days_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    supplier: Mapped[Supplier] = relationship(back_populates="shipments")
    invoices: Mapped[list["Invoice"]] = relationship(back_populates="shipment")
    packing_lists: Mapped[list["PackingList"]] = relationship(back_populates="shipment")
    tracking_events: Mapped[list["TrackingEvent"]] = relationship(back_populates="shipment")
    exceptions: Mapped[list["ShipmentException"]] = relationship(back_populates="shipment")
    items: Mapped[list["ShipmentItem"]] = relationship(back_populates="shipment", cascade="all, delete-orphan")
    events: Mapped[list["ShipmentEvent"]] = relationship(back_populates="shipment", cascade="all, delete-orphan")


class User(Base, TimestampMixin):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(512))
    full_name: Mapped[str] = mapped_column(String(200), default="")
    role: Mapped[str] = mapped_column(String(16), default="viewer", index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class WorkerHeartbeat(Base):
    __tablename__ = "worker_heartbeats"

    worker_name: Mapped[str] = mapped_column(String(64), primary_key=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    message: Mapped[str] = mapped_column(Text, default="", nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ShipmentItem(Base, TimestampMixin):
    __tablename__ = "shipment_items"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    shipment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("shipments.id", ondelete="CASCADE"), index=True)
    line_no: Mapped[int] = mapped_column(Integer)
    description: Mapped[str] = mapped_column(String(300), default="")
    hs_code: Mapped[str] = mapped_column(String(32), default="")
    quantity: Mapped[float] = mapped_column(Numeric(14, 3), default=0)
    unit_price: Mapped[float] = mapped_column(Numeric(14, 4), default=0)
    net_weight_kg: Mapped[float | None] = mapped_column(Numeric(12, 3), nullable=True)

    shipment: Mapped[Shipment] = relationship(back_populates="items")


class ShipmentEvent(Base, TimestampMixin):
    __tablename__ = "shipment_events"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    shipment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("shipments.id", ondelete="CASCADE"), index=True)
    event_type: Mapped[str] = mapped_column(String(64))
    event_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    location: Mapped[str] = mapped_column(String(160), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    source: Mapped[str] = mapped_column(String(24), default="manual")
    payload: Mapped[dict] = mapped_column(JSON, default=dict)

    shipment: Mapped[Shipment] = relationship(back_populates="events")


class ImportBatch(Base, TimestampMixin):
    __tablename__ = "import_batches"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    filename: Mapped[str] = mapped_column(String(255))
    mapping: Mapped[dict] = mapped_column(JSON, default=dict)
    rows_total: Mapped[int] = mapped_column(Integer, default=0)
    rows_ok: Mapped[int] = mapped_column(Integer, default=0)
    rows_failed: Mapped[int] = mapped_column(Integer, default=0)
    report: Mapped[dict] = mapped_column(JSON, default=dict)


class RuleConfig(Base, TimestampMixin):
    __tablename__ = "rule_configs"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    rule_code: Mapped[str] = mapped_column(String(100), unique=True, index=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    severity: Mapped[str] = mapped_column(String(16), default="medium")
    params: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)


class Invoice(Base, TimestampMixin):
    __tablename__ = "invoices"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    shipment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("shipments.id"), index=True)
    invoice_no: Mapped[str] = mapped_column(String(80), index=True)
    invoice_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    currency: Mapped[str] = mapped_column(String(8), default="INR")
    total_amount: Mapped[float] = mapped_column(Numeric(14, 2), default=0)
    source_file_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("source_files.id"), nullable=True, index=True)
    raw_payload: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    content_sha256: Mapped[str] = mapped_column(String(64), default="")

    shipment: Mapped[Shipment] = relationship(back_populates="invoices")
    lines: Mapped[list["InvoiceLine"]] = relationship(back_populates="invoice")


class InvoiceLine(Base, TimestampMixin):
    __tablename__ = "invoice_lines"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    invoice_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("invoices.id"), index=True)
    description: Mapped[str] = mapped_column(String(300), default="")
    hs_code: Mapped[str] = mapped_column(String(16), default="")
    quantity: Mapped[float] = mapped_column(Numeric(14, 3), default=0)
    unit_price: Mapped[float] = mapped_column(Numeric(14, 4), default=0)
    line_total: Mapped[float] = mapped_column(Numeric(14, 2), default=0)

    invoice: Mapped[Invoice] = relationship(back_populates="lines")


class PackingList(Base, TimestampMixin):
    __tablename__ = "packing_lists"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    shipment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("shipments.id"), index=True)
    total_packages: Mapped[int] = mapped_column(Integer, default=0)
    gross_weight_kg: Mapped[float | None] = mapped_column(Numeric(14, 3), nullable=True)
    net_weight_kg: Mapped[float | None] = mapped_column(Numeric(14, 3), nullable=True)
    source_file_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("source_files.id"), nullable=True, index=True)

    shipment: Mapped[Shipment] = relationship(back_populates="packing_lists")
    lines: Mapped[list["PackingListLine"]] = relationship(back_populates="packing_list")


class PackingListLine(Base, TimestampMixin):
    __tablename__ = "packing_list_lines"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    packing_list_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("packing_lists.id"), index=True)
    description: Mapped[str] = mapped_column(String(300), default="")
    hs_code: Mapped[str] = mapped_column(String(16), default="")
    quantity: Mapped[float] = mapped_column(Numeric(14, 3), default=0)

    packing_list: Mapped[PackingList] = relationship(back_populates="lines")


class TrackingEvent(Base, TimestampMixin):
    __tablename__ = "tracking_events"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    shipment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("shipments.id"), index=True)
    event_type: Mapped[str] = mapped_column(String(40))
    location: Mapped[str] = mapped_column(String(120), default="")
    event_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    source_file_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("source_files.id"), nullable=True, index=True)
    source: Mapped[str] = mapped_column(String(40), default="upload")

    shipment: Mapped[Shipment] = relationship(back_populates="tracking_events")


class SourceFile(Base):
    __tablename__ = "source_files"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    filename: Mapped[str] = mapped_column(String(255))
    file_type: Mapped[str] = mapped_column(String(40))
    sha256: Mapped[str] = mapped_column(String(64), unique=True)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    status: Mapped[str] = mapped_column(String(32), default="processed")
    row_count: Mapped[int] = mapped_column(Integer, default=0)
    error_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    errors: Mapped[list["IngestError"]] = relationship(back_populates="source_file")


class IngestError(Base):
    __tablename__ = "ingest_errors"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    source_file_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("source_files.id"), index=True)
    row_number: Mapped[int] = mapped_column(Integer)
    field: Mapped[str] = mapped_column(String(80), default="")
    error_code: Mapped[str] = mapped_column(String(80))
    message: Mapped[str] = mapped_column(Text)
    raw_row: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    source_file: Mapped[SourceFile] = relationship(back_populates="errors")


_ACTIVE_EXCEPTION = text("status NOT IN ('resolved', 'auto_resolved', 'dismissed')")


class ShipmentException(Base):
    __tablename__ = "exceptions"
    # Declared here as well as in migration 003 so create_all and Alembic produce the same schema.
    __table_args__ = (
        Index("ix_exceptions_status_severity", "status", "severity"),
        Index("ix_exceptions_shipment_detected", "shipment_id", "detected_at"),
        Index(
            "uq_exceptions_active_fingerprint", "shipment_id", "rule_code", "fingerprint",
            unique=True, postgresql_where=_ACTIVE_EXCEPTION, sqlite_where=_ACTIVE_EXCEPTION,
        ),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    shipment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("shipments.id"), index=True)
    rule_code: Mapped[str] = mapped_column(String(64), index=True)
    severity: Mapped[str] = mapped_column(String(16), index=True)
    status: Mapped[str] = mapped_column(String(32), default="open", index=True)
    evidence: Mapped[dict] = mapped_column(JSON, default=dict)
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    document_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("documents.id", ondelete="SET NULL"), nullable=True, index=True)
    scope: Mapped[str] = mapped_column(String(24), default="shipment")
    title: Mapped[str] = mapped_column(String(240), default="")
    summary: Mapped[str] = mapped_column(Text, default="")
    fingerprint: Mapped[str] = mapped_column(String(128), default="", index=True)
    assigned_to: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    resolution_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    shipment: Mapped[Shipment] = relationship(back_populates="exceptions")
    actions: Mapped[list["ProposedAction"]] = relationship(back_populates="exception")
    events: Mapped[list["ExceptionEvent"]] = relationship(back_populates="exception", cascade="all, delete-orphan")


class ExceptionEvent(Base, TimestampMixin):
    __tablename__ = "exception_events"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    exception_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("exceptions.id", ondelete="CASCADE"), index=True)
    event_type: Mapped[str] = mapped_column(String(32))
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    body: Mapped[str] = mapped_column(Text, default="")
    payload: Mapped[dict] = mapped_column(JsonType, default=dict)

    exception: Mapped[ShipmentException] = relationship(back_populates="events")


class RequiredDocument(Base, TimestampMixin):
    __tablename__ = "required_documents"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    shipment_mode: Mapped[str] = mapped_column(String(16), default="sea")
    incoterm: Mapped[str | None] = mapped_column(String(8), nullable=True)
    doc_type: Mapped[str] = mapped_column(String(64))
    grace_hours: Mapped[int] = mapped_column(Integer, default=0)


class ProposedAction(Base, TimestampMixin):
    __tablename__ = "proposed_actions"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    exception_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("exceptions.id"), nullable=True, index=True)
    investigation_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("investigations.id"), nullable=True, index=True)
    action_type: Mapped[str] = mapped_column(String(40))
    draft_subject: Mapped[str] = mapped_column(String(300), default="")
    draft_body: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(32), default="pending", index=True)
    decided_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(80), unique=True, nullable=True)
    evidence: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    reject_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    exception: Mapped[ShipmentException | None] = relationship(back_populates="actions")


class AuditLog(Base):
    __tablename__ = "audit_log"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    actor: Mapped[str] = mapped_column(String(120))
    event_type: Mapped[str] = mapped_column(String(80), index=True)
    entity_type: Mapped[str] = mapped_column(String(80))
    entity_id: Mapped[str] = mapped_column(String(64), default="")
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    action: Mapped[str | None] = mapped_column(String(120), nullable=True)
    entity_type_canonical: Mapped[str | None] = mapped_column(String(80), nullable=True)
    before: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    after: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True)


class Investigation(Base):
    __tablename__ = "investigations"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    question: Mapped[str] = mapped_column(Text)
    asked_by: Mapped[str] = mapped_column(String(120), default="demo-user")
    status: Mapped[str] = mapped_column(String(32), default="running")
    answer_summary: Mapped[str] = mapped_column(Text, default="")
    limitations: Mapped[list] = mapped_column(JSON, default=list)
    recommended_actions: Mapped[list] = mapped_column(JSON, default=list)
    planner_mode: Mapped[str] = mapped_column(String(32), default="keyword")
    prompt_log: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    steps: Mapped[list["InvestigationStep"]] = relationship(back_populates="investigation")
    claims: Mapped[list["InvestigationClaim"]] = relationship(back_populates="investigation")


class InvestigationStep(Base):
    __tablename__ = "investigation_steps"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    investigation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("investigations.id"), index=True)
    step_no: Mapped[int] = mapped_column(Integer)
    tool_name: Mapped[str] = mapped_column(String(80))
    tool_args: Mapped[dict] = mapped_column(JSON, default=dict)
    result_rows: Mapped[list] = mapped_column(JSON, default=list)
    row_count: Mapped[int] = mapped_column(Integer, default=0)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    investigation: Mapped[Investigation] = relationship(back_populates="steps")


class InvestigationClaim(Base):
    __tablename__ = "investigation_claims"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    investigation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("investigations.id"), index=True)
    claim_text: Mapped[str] = mapped_column(Text)
    label: Mapped[str] = mapped_column(String(32))
    evidence_refs: Mapped[list] = mapped_column(JSON, default=list)
    verified: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    investigation: Mapped[Investigation] = relationship(back_populates="claims")


class RuleSetting(Base):
    __tablename__ = "rule_settings"

    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    value: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    updated_by: Mapped[str] = mapped_column(String(120), default="system")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class SyncRun(Base):
    __tablename__ = "sync_runs"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    connector: Mapped[str] = mapped_column(String(80), default="carrier_tracking", index=True)
    batch_id: Mapped[str] = mapped_column(String(64), index=True)
    shipment_reference: Mapped[str] = mapped_column(String(40), default="")
    attempt_no: Mapped[int] = mapped_column(Integer, default=1)
    retry_count: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(32), index=True)
    http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    error_message: Mapped[str] = mapped_column(Text, default="")
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class MappingProfile(Base, TimestampMixin):
    __tablename__ = "mapping_profiles"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(160))
    entity_type: Mapped[str] = mapped_column(String(40), default="shipments")
    column_map: Mapped[dict] = mapped_column(JSON, default=dict)
    customer_name: Mapped[str] = mapped_column(String(160), default="")


class Document(Base, TimestampMixin):
    __tablename__ = "documents"
    __table_args__ = (
        UniqueConstraint("sha256", "uploaded_by", name="uq_documents_sha256_uploaded_by"),
        CheckConstraint("doc_type IN ('commercial_invoice','bill_of_lading','packing_list','other')", name="ck_documents_doc_type"),
        CheckConstraint("doc_type_source IN ('user','filename','system')", name="ck_documents_doc_type_source"),
        CheckConstraint("status IN ('uploaded','processing','parsed','failed')", name="ck_documents_status"),
        CheckConstraint("size_bytes >= 0 AND page_count >= 0 AND version > 0", name="ck_documents_nonnegative"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    shipment_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("shipments.id", ondelete="SET NULL"), nullable=True, index=True)
    uploaded_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    doc_type: Mapped[str] = mapped_column(String(40), default="other", index=True)
    doc_type_source: Mapped[str] = mapped_column(String(16), default="system")
    original_filename: Mapped[str] = mapped_column(String(255))
    storage_key: Mapped[str] = mapped_column(String(255), unique=True)
    mime_type: Mapped[str] = mapped_column(String(80))
    size_bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    page_count: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(24), default="uploaded", index=True)
    status_message: Mapped[str] = mapped_column(Text, default="")
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    shipment: Mapped[Shipment | None] = relationship()
    pages: Mapped[list["DocumentPage"]] = relationship(back_populates="document", cascade="all, delete-orphan", order_by="DocumentPage.page_no")
    jobs: Mapped[list["Job"]] = relationship(back_populates="document", cascade="all, delete-orphan")


class DocumentPage(Base):
    __tablename__ = "document_pages"
    __table_args__ = (UniqueConstraint("document_id", "page_no", name="uq_document_pages_document_page"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    page_no: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text, default="")
    text_source: Mapped[str] = mapped_column(String(8), default="text")
    ocr_confidence: Mapped[float | None] = mapped_column(Numeric(5, 2), nullable=True)
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # PostgreSQL migration replaces this with a generated tsvector. FetchedValue
    # keeps ORM inserts portable to the SQLite test database and omits the column.
    text_tsv: Mapped[str | None] = mapped_column(Text, nullable=True, server_default=FetchedValue())

    document: Mapped[Document] = relationship(back_populates="pages")


class Job(Base, TimestampMixin):
    __tablename__ = "document_jobs"
    __table_args__ = (
        CheckConstraint("stage IN ('parse','ocr')", name="ck_jobs_stage"),
        CheckConstraint("status IN ('queued','running','succeeded','failed','dead')", name="ck_jobs_status"),
        CheckConstraint("attempts >= 0 AND max_attempts > 0", name="ck_jobs_attempts"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    stage: Mapped[str] = mapped_column(String(16), default="parse", index=True)
    status: Mapped[str] = mapped_column(String(16), default="queued", index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3)
    run_after: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    locked_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str] = mapped_column(Text, default="")
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    payload: Mapped[dict] = mapped_column(JsonType, default=dict)

    document: Mapped[Document] = relationship(back_populates="jobs")


DocumentJob = Job


class PortlineJob(Base, TimestampMixin):
    __tablename__ = "portline_jobs"
    __table_args__ = (
        CheckConstraint("kind IN ('export', 'import')", name="ck_jobs_kind"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    job_ref: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    customer_id: Mapped[str] = mapped_column(String(64), index=True)
    kind: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(32), default="created", index=True)

    legs: Mapped[list["Leg"]] = relationship(back_populates="job", cascade="all, delete-orphan", order_by="Leg.seq")


class Leg(Base, TimestampMixin):
    __tablename__ = "legs"
    __table_args__ = (
        CheckConstraint("mode IN ('road', 'rail', 'ocean')", name="ck_legs_mode"),
        CheckConstraint("source_system IN ('portline', 'fortline', 'manual')", name="ck_legs_source_system"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("portline_jobs.id", ondelete="CASCADE"), index=True)
    seq: Mapped[int] = mapped_column(Integer)
    mode: Mapped[str] = mapped_column(String(16))
    from_node: Mapped[str] = mapped_column(String(120))
    to_node: Mapped[str] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(32), default="pending")
    planned_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    planned_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    actual_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    actual_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    source_system: Mapped[str] = mapped_column(String(16), default="manual")
    details: Mapped[dict] = mapped_column(JsonType, default=dict)

    job: Mapped[PortlineJob] = relationship(back_populates="legs")


class RoadLegSnapshot(Base):
    __tablename__ = "road_leg_snapshot"

    job_ref: Mapped[str] = mapped_column(String(64), primary_key=True)
    truck_reg_no: Mapped[str | None] = mapped_column(String(64), nullable=True)
    driver_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    eta_port: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    eta_consignee: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    last_event_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_event_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class OutboxEvent(Base):
    __tablename__ = "outbox_events"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    event_id: Mapped[uuid.UUID] = mapped_column(unique=True, index=True)
    job_ref: Mapped[str] = mapped_column(String(64), index=True)
    event_type: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict] = mapped_column(JsonType)
    status: Mapped[str] = mapped_column(String(24), default="pending", index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class InboundEvent(Base):
    __tablename__ = "inbound_events"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    event_id: Mapped[uuid.UUID] = mapped_column(unique=True, index=True)
    job_ref: Mapped[str] = mapped_column(String(64), index=True)
    event_type: Mapped[str] = mapped_column(String(64))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    source: Mapped[str] = mapped_column(String(32), default="portline")
    payload: Mapped[dict] = mapped_column(JsonType)
    status: Mapped[str] = mapped_column(String(24), default="processed")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class IntegrationCursor(Base):
    """Durable progress for paginated partner reconciliation."""

    __tablename__ = "integration_cursors"

    name: Mapped[str] = mapped_column(String(80), primary_key=True)
    watermark: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    query_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    next_cursor: Mapped[str | None] = mapped_column(String(512), nullable=True)
    query_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    poll_count: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
