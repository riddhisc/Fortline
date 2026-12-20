"""FastAPI routes for /api/v1."""

import csv
import hashlib
import io
import json
from datetime import UTC, datetime
from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.responses import PlainTextResponse, Response, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.access import assigned_filter, can_see_shipment, is_scoped, visible_shipment_ids
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.ratelimit import limit_user
from app.core.security import (
    actor_header,
    current_user,
    hash_password,
    require_api_key,
    require_roles,
)
from app.db.session import get_db
from app.investigation.service import run_investigation
from app.investigation.tools.registry import TOOL_DOCS
from app.models.entities import (
    AuditLog,
    Document,
    DocumentPage,
    ExceptionEvent,
    ImportBatch,
    IngestError,
    Investigation,
    Job,
    MappingProfile,
    ProposedAction,
    RequiredDocument,
    RuleConfig,
    Shipment,
    ShipmentEvent,
    ShipmentException,
    ShipmentItem,
    SourceFile,
    Supplier,
    User,
)
from app.services.carrier_sim import get_break_mode, set_break_mode, simulate_tracking
from app.services.dashboard import dashboard_summary, impact_preview
from app.services.document_jobs import enqueue_document
from app.services.document_validation import validate_upload
from app.services.drafting import decide_action, propose_for_exception, propose_for_investigation
from app.services.implementation import run_implementation, save_profile
from app.services.ingestion import ingest_csv, preview_csv
from app.services.malware import scan_bytes
from app.services.pdf_extract import pdf_to_csv_bytes
from app.services.scan import run_scan
from app.services.seed import seed_database
from app.services.settings_store import list_settings, update_settings
from app.services.shipment_state import check_transition
from app.services.sync import health_snapshot, sync_references
from app.storage.hooks import after_commit, on_rollback
from app.storage.local import get_storage

router = APIRouter(prefix="/api/v1")


class ShipmentItemInput(BaseModel):
    line_no: int = Field(ge=1)
    description: str = ""
    hs_code: str = ""
    quantity: float = 0
    unit_price: float = 0
    net_weight_kg: float | None = None


class ShipmentEventInput(BaseModel):
    event_type: str
    event_time: datetime | None = None
    location: str = ""
    description: str = ""
    source: str = "manual"
    payload: dict = Field(default_factory=dict)


class ShipmentInput(BaseModel):
    shipment_ref: str
    status: str = "draft"
    mode: str = "sea"
    shipper_name: str = ""
    consignee_name: str = ""
    origin_port: str = ""
    destination_port: str = ""
    carrier_name: str = ""
    vessel_name: str = ""
    voyage_no: str = ""
    bl_number: str = ""
    container_numbers: list[str] = Field(default_factory=list)
    incoterm: str = "FOB"
    currency: str = "INR"
    declared_value: float | None = None
    declared_gross_weight_kg: float | None = None
    declared_net_weight_kg: float | None = None
    declared_package_count: int | None = None
    eta: datetime | None = None
    assigned_to: UUID | None = None
    source: str = "manual"
    extra: dict = Field(default_factory=dict)
    items: list[ShipmentItemInput] = Field(default_factory=list)


class UserInput(BaseModel):
    email: str
    password: str
    full_name: str = ""
    role: str = "viewer"


class ExceptionPatch(BaseModel):
    version: int
    status: str | None = None
    assigned_to: UUID | None = None
    resolution_note: str | None = None


class ExceptionComment(BaseModel):
    body: str = Field(min_length=1, max_length=4000)


class DocumentPatch(BaseModel):
    version: int | None = None
    shipment_id: UUID | None = None
    doc_type: str | None = None


def _document_dict(row: Document, include_jobs: bool = True) -> dict:
    return {
        "id": str(row.id), "shipment_id": str(row.shipment_id) if row.shipment_id else None,
        "uploaded_by": str(row.uploaded_by), "doc_type": row.doc_type,
        "doc_type_source": row.doc_type_source, "original_filename": row.original_filename,
        "mime_type": row.mime_type, "size_bytes": row.size_bytes, "sha256": row.sha256,
        "page_count": row.page_count, "status": row.status, "status_message": row.status_message,
        "version": row.version, "created_at": row.created_at.isoformat(),
        "updated_at": row.updated_at.isoformat(),
        "jobs": [{"id": str(job.id), "stage": job.stage, "status": job.status,
                   "attempts": job.attempts, "max_attempts": job.max_attempts,
                   "run_after": job.run_after.isoformat(), "last_error": job.last_error}
                  for job in row.jobs] if include_jobs else [],
    }


def _document_type(filename: str) -> str:
    name = filename.lower()
    if "invoice" in name:
        return "commercial_invoice"
    if "bill" in name or "lading" in name or name.startswith("bol"):
        return "bill_of_lading"
    if "packing" in name or "packlist" in name:
        return "packing_list"
    return "other"


def _check_shipment_access(session: Session, user: User, shipment_id: UUID | None) -> Shipment | None:
    if shipment_id is None:
        return None
    shipment = session.get(Shipment, shipment_id)
    if shipment is None:
        raise AppError("not_found", "Shipment not found.", status=404)
    if user.role == "viewer" and shipment.assigned_to != user.id:
        raise AppError("not_found", "Shipment not found.", status=404)
    return shipment


def _live_document(session: Session, document_id: UUID) -> Document | None:
    row = session.get(Document, document_id)
    return None if row is None or row.deleted_at is not None else row


def _check_document_access(session: Session, user: User, row: Document) -> None:
    if user.role == "viewer" and (row.shipment_id is None or _check_shipment_access(session, user, row.shipment_id) is None):
        raise AppError("not_found", "Document not found.", status=404)


def _shipment_dict(row: Shipment, include_children: bool = False) -> dict:
    result = {
        "id": str(row.id), "shipment_ref": row.shipment_ref or row.reference_no,
        "status": row.status, "mode": row.mode, "shipper_name": row.shipper_name,
        "consignee_name": row.consignee_name, "origin_port": row.origin_port,
        "destination_port": row.destination_port, "carrier_name": row.carrier or "",
        "vessel_name": row.vessel_name, "voyage_no": row.voyage_no, "bl_number": row.bl_number,
        "container_numbers": row.container_numbers or [], "incoterm": row.incoterm,
        "currency": row.currency or row.agreed_currency, "declared_value": float(row.declared_value or 0),
        "declared_gross_weight_kg": float(row.declared_gross_weight_kg or 0),
        "declared_net_weight_kg": float(row.declared_net_weight_kg or 0),
        "declared_package_count": row.declared_package_count, "eta": row.eta.isoformat() if row.eta else None,
        "assigned_to": str(row.assigned_to) if row.assigned_to else None, "source": row.source,
        "extra": row.extra or {},
    }
    if include_children:
        result["items"] = [{"id": str(i.id), "line_no": i.line_no, "description": i.description,
            "hs_code": i.hs_code, "quantity": float(i.quantity or 0), "unit_price": float(i.unit_price or 0),
            "net_weight_kg": float(i.net_weight_kg or 0)} for i in row.items]
        result["events"] = [{"id": str(e.id), "event_type": e.event_type,
            "event_time": e.event_time.isoformat() if e.event_time else None, "location": e.location,
            "description": e.description, "source": e.source, "payload": e.payload or {}} for e in row.events]
    return result


@router.get("/users")
def list_users(session: Session = Depends(get_db), _user: User = Depends(require_roles("admin"))) -> list[dict]:
    return [{"id": str(row.id), "email": row.email, "full_name": row.full_name, "role": row.role,
             "is_active": row.is_active} for row in session.scalars(select(User).order_by(User.email)).all()]


@router.post("/users", status_code=201, dependencies=[Depends(limit_user("admin_action"))])
def create_user(payload: UserInput, session: Session = Depends(get_db), _user: User = Depends(require_roles("admin"))) -> dict:
    if payload.role not in {"admin", "analyst", "viewer"}:
        raise AppError("invalid_role", "Role must be admin, analyst, or viewer.")
    minimum = get_settings().min_password_length
    if len(payload.password) < minimum:
        raise AppError("weak_password", f"Password must be at least {minimum} characters.", status=422)
    email = payload.email.strip().lower()
    if session.scalar(select(User).where(User.email == email)) is not None:
        raise AppError("duplicate_user", "Email is already registered.", status=409)
    row = User(email=email, password_hash=hash_password(payload.password), full_name=payload.full_name, role=payload.role)
    session.add(row)
    session.flush()
    return {"id": str(row.id), "email": row.email, "full_name": row.full_name,
            "role": row.role, "is_active": row.is_active}


async def _upload_bytes(file: UploadFile, entity_type: str | None = None) -> bytes:
    name = (file.filename or "").lower()
    data = await file.read()
    if len(data) > get_settings().max_upload_bytes:
        raise AppError("file_too_large", "File exceeds the 5 MB limit.", status=413)
    if not data.strip():
        raise AppError("empty_file", "The file is empty.")
    scan_bytes(data)
    if name.endswith(".pdf"):
        if entity_type not in {"invoices", "packing_lists"}:
            raise AppError(
                "pdf_unsupported",
                "PDF upload is supported for invoices and packing lists.",
                status=415,
            )
        return pdf_to_csv_bytes(data, entity_type)
    if not name.endswith(".csv"):
        raise AppError("unsupported_type", "Upload a CSV or PDF file.", status=415)
    return data


async def _csv_bytes(file: UploadFile) -> bytes:
    return await _upload_bytes(file, entity_type=None)


def _exception_dict(row: ShipmentException) -> dict:
    shipment = row.shipment
    legacy_code = {"SHP_ETA_DELAY": "SHIPMENT_DELAYED"}.get(row.rule_code, row.rule_code)
    return {
        "id": str(row.id),
        "shipment_id": str(row.shipment_id),
        "reference_no": shipment.reference_no if shipment else "",
        "supplier": shipment.supplier.name if shipment and shipment.supplier else "",
        "carrier": shipment.carrier if shipment else "",
        "destination_port": shipment.destination_port if shipment else "",
        "rule_code": legacy_code,
        "canonical_rule_code": row.rule_code,
        "severity": row.severity,
        "status": row.status,
        "evidence": row.evidence,
        "detected_at": row.detected_at.isoformat() if row.detected_at else None,
        "title": row.title,
        "summary": row.summary,
        "scope": row.scope,
        "fingerprint": row.fingerprint,
        "assigned_to": str(row.assigned_to) if row.assigned_to else None,
        "resolved_at": row.resolved_at.isoformat() if row.resolved_at else None,
        "version": row.version,
    }


def _action_dict(row: ProposedAction) -> dict:
    return {
        "id": str(row.id),
        "exception_id": str(row.exception_id) if row.exception_id else None,
        "investigation_id": str(row.investigation_id) if row.investigation_id else None,
        "action_type": row.action_type,
        "draft_subject": row.draft_subject,
        "draft_body": row.draft_body,
        "status": row.status,
        "decided_by": row.decided_by,
        "decided_at": row.decided_at.isoformat() if row.decided_at else None,
        "reject_reason": row.reject_reason,
        "evidence": row.evidence,
    }


@router.get("/health")
def health(session: Session = Depends(get_db)) -> dict:
    session.execute(select(1))
    return {"status": "ok", "database": "ok", "demo_mode": get_settings().demo_mode}


@router.get("/metrics")
def metrics(session: Session = Depends(get_db), _user: User = Depends(require_roles("admin"))) -> dict:
    from sqlalchemy import text

    return {"shipments": session.execute(text("select count(*) from shipments")).scalar_one(),
            "users": session.execute(text("select count(*) from users")).scalar_one()}


@router.post("/demo/seed", dependencies=[Depends(limit_user("admin_action"))])
def demo_seed(
    session: Session = Depends(get_db),
    _: str = Depends(require_api_key),
    actor: str = Depends(actor_header),
) -> dict:
    if not get_settings().demo_mode:
        raise AppError("demo_disabled", "Seed is available only when DEMO_MODE=true.", status=403)
    result = seed_database(session)
    from app.services.audit import write_audit

    write_audit(
        session,
        actor=actor,
        event_type="demo.seed",
        entity_type="dataset",
        entity_id="seed",
        payload={"shipments": result["shipments"], "seeded": result["seeded"]},
    )
    return result


@router.post("/ingest/{entity_type}", dependencies=[Depends(limit_user("upload"))])
async def ingest(
    entity_type: str,
    file: UploadFile = File(...),
    column_map: str | None = Form(default=None),
    session: Session = Depends(get_db),
    _: str = Depends(require_api_key),
    actor: str = Depends(actor_header),
    user: User = Depends(current_user),
) -> dict:
    aliases = {"packing-lists": "packing_lists"}
    kind = aliases.get(entity_type, entity_type.replace("-", "_"))
    data = await _upload_bytes(file, entity_type=kind)
    parsed_map = json.loads(column_map) if column_map else None
    filename = file.filename or "upload.csv"
    if filename.lower().endswith(".pdf"):
        filename = filename.rsplit(".", 1)[0] + ".csv"
    result = ingest_csv(
        session,
        data=data,
        filename=filename,
        entity_type=kind,
        actor=actor,
        column_map=parsed_map,
    )
    session.add(ImportBatch(user_id=user.id, filename=filename, mapping=parsed_map or {},
                            rows_total=result.get("row_count", 0) + result.get("error_count", 0),
                            rows_ok=result.get("row_count", 0), rows_failed=result.get("error_count", 0),
                            report=result))
    return result


@router.get("/source-files")
def source_files(session: Session = Depends(get_db), user: User = Depends(current_user)) -> list[dict]:
    if is_scoped(user):
        return []
    rows = session.scalars(select(SourceFile).order_by(SourceFile.uploaded_at.desc())).all()
    return [
        {
            "id": str(row.id),
            "filename": row.filename,
            "file_type": row.file_type,
            "uploaded_at": row.uploaded_at.isoformat(),
            "status": row.status,
            "row_count": row.row_count,
            "error_count": row.error_count,
        }
        for row in rows
    ]


@router.get("/source-files/{file_id}/errors")
def source_errors(file_id: UUID, session: Session = Depends(get_db), as_csv: bool = False, user: User = Depends(current_user)):
    if is_scoped(user):
        raise AppError("not_found", "Source file not found.", status=404)
    rows = session.scalars(select(IngestError).where(IngestError.source_file_id == file_id)).all()
    payload = [
        {
            "row_number": row.row_number,
            "field": row.field,
            "error_code": row.error_code,
            "message": row.message,
            "raw_row": row.raw_row,
        }
        for row in rows
    ]
    if not as_csv:
        return payload
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=["row_number", "field", "error_code", "message"])
    writer.writeheader()
    for row in payload:
        writer.writerow({key: row[key] for key in writer.fieldnames})
    return Response(buffer.getvalue(), media_type="text/csv")


@router.get("/shipments")
def list_shipments(
    session: Session = Depends(get_db),
    status: str | None = None,
    supplier: str | None = None,
    port: str | None = None,
    user: User = Depends(current_user),
) -> list[dict]:
    stmt = select(Shipment).options(selectinload(Shipment.supplier)).order_by(Shipment.reference_no)
    if is_scoped(user):
        stmt = stmt.where(Shipment.assigned_to == user.id)
    if status:
        stmt = stmt.where(Shipment.status == status)
    if port:
        stmt = stmt.where(Shipment.destination_port == port)
    rows = session.scalars(stmt).all()
    if supplier:
        rows = [row for row in rows if row.supplier and supplier.lower() in row.supplier.name.lower()]
    return [
        {
            "id": str(row.id),
            "reference_no": row.reference_no,
            "supplier": row.supplier.name if row.supplier else "",
            "carrier": row.carrier,
            "origin_port": row.origin_port,
            "destination_port": row.destination_port,
            "incoterm": row.incoterm,
            "expected_arrival_date": row.expected_arrival_date.isoformat() if row.expected_arrival_date else None,
            "status": row.status,
            "agreed_currency": row.agreed_currency,
        }
        for row in rows[:300]
    ]


@router.post("/shipments", status_code=201)
def create_shipment(payload: ShipmentInput, session: Session = Depends(get_db), user: User = Depends(require_roles("admin", "analyst"))) -> dict:
    if session.scalar(select(Shipment.id).where(
            (Shipment.reference_no == payload.shipment_ref) | (Shipment.shipment_ref == payload.shipment_ref))):
        raise AppError("duplicate_shipment", f"Shipment {payload.shipment_ref} already exists.", status=409)
    supplier_name = payload.shipper_name or "Unknown shipper"
    supplier = session.scalar(select(Supplier).where(Supplier.name == supplier_name))
    if supplier is None:
        supplier = Supplier(name=supplier_name)
        session.add(supplier)
        session.flush()
    row = Shipment(
        reference_no=payload.shipment_ref, shipment_ref=payload.shipment_ref,
        supplier_id=supplier.id, carrier=payload.carrier_name, origin_port=payload.origin_port,
        destination_port=payload.destination_port, incoterm=payload.incoterm,
        expected_arrival_date=payload.eta.date() if payload.eta else None,
        agreed_currency=payload.currency, status=payload.status, mode=payload.mode,
        shipper_name=payload.shipper_name, consignee_name=payload.consignee_name,
        vessel_name=payload.vessel_name, voyage_no=payload.voyage_no, bl_number=payload.bl_number,
        container_numbers=payload.container_numbers, currency=payload.currency,
        declared_value=payload.declared_value, declared_gross_weight_kg=payload.declared_gross_weight_kg,
        declared_net_weight_kg=payload.declared_net_weight_kg, declared_package_count=payload.declared_package_count,
        eta=payload.eta, assigned_to=payload.assigned_to, source=payload.source, extra=payload.extra,
    )
    row.items = [ShipmentItem(**item.model_dump()) for item in payload.items]
    session.add(row)
    session.flush()
    return _shipment_dict(row, include_children=True)


def _record_status_change(session: Session, row: Shipment, new_status: str, user: User, boe_no: str = "") -> None:
    """Keep shipment history, the audit log and Portline consistent with a status change."""
    from app.services.audit import write_audit
    from app.services.portline_outbox import enqueue_outbound_event

    now = datetime.now(UTC)
    session.add(ShipmentEvent(shipment_id=row.id, event_type="status_changed", event_time=now, source="manual",
                              description=f"{row.status} -> {new_status}", payload={"by": user.email}))
    write_audit(session, actor=user.email, event_type="shipment.status_changed", entity_type="shipment",
                entity_id=str(row.id), payload={"from": row.status, "to": new_status})
    if new_status == "customs_cleared" and row.job_ref and get_settings().portline_api_key.strip():
        boe_no = boe_no or str((row.extra or {}).get("boe_no") or "")
        if not boe_no:
            raise AppError("boe_required", "A bill of entry number (boe_no) is required to report clearance.", status=422)
        enqueue_outbound_event(session, row.job_ref, "shipment.customs_cleared",
                               {"boe_no": boe_no, "cleared_at": now.isoformat()})


@router.patch("/shipments/{shipment_id}")
def update_shipment(shipment_id: UUID, payload: dict, session: Session = Depends(get_db), user: User = Depends(require_roles("admin", "analyst"))) -> dict:
    row = session.get(Shipment, shipment_id)
    if row is None:
        raise AppError("not_found", "Shipment not found.", status=404)
    allowed = {"status", "mode", "shipper_name", "consignee_name", "origin_port", "destination_port",
               "carrier_name", "vessel_name", "voyage_no", "bl_number", "container_numbers", "incoterm",
               "currency", "declared_value", "declared_gross_weight_kg", "declared_net_weight_kg",
               "declared_package_count", "eta", "assigned_to", "extra"}
    for key, value in payload.items():
        if key not in allowed:
            continue
        target = "carrier" if key == "carrier_name" else key
        if target == "currency":
            row.agreed_currency = value
        if target == "eta" and isinstance(value, str):
            try:
                value = datetime.fromisoformat(value)
            except ValueError as exc:
                raise AppError("invalid_eta", "eta must be an ISO 8601 date-time.", status=422) from exc
        if target == "status":
            if not check_transition(row.status, str(value)):
                continue
            _record_status_change(session, row, str(value), user, str(payload.get("boe_no") or ""))
        setattr(row, target, value)
    session.flush()
    return _shipment_dict(row, include_children=True)


@router.delete("/shipments/{shipment_id}", status_code=204)
def delete_shipment(shipment_id: UUID, session: Session = Depends(get_db), user: User = Depends(require_roles("admin"))) -> None:
    row = session.get(Shipment, shipment_id)
    if row is None:
        raise AppError("not_found", "Shipment not found.", status=404)
    session.delete(row)


@router.post("/shipments/{shipment_id}/items", status_code=201)
def add_shipment_item(shipment_id: UUID, payload: ShipmentItemInput, session: Session = Depends(get_db), user: User = Depends(require_roles("admin", "analyst"))) -> dict:
    if session.get(Shipment, shipment_id) is None:
        raise AppError("not_found", "Shipment not found.", status=404)
    item = ShipmentItem(shipment_id=shipment_id, **payload.model_dump())
    session.add(item)
    session.flush()
    return {"id": str(item.id), **payload.model_dump()}


@router.post("/shipments/{shipment_id}/events", status_code=201)
def add_shipment_event(shipment_id: UUID, payload: ShipmentEventInput, session: Session = Depends(get_db), user: User = Depends(require_roles("admin", "analyst"))) -> dict:
    if session.get(Shipment, shipment_id) is None:
        raise AppError("not_found", "Shipment not found.", status=404)
    event = ShipmentEvent(shipment_id=shipment_id, event_time=payload.event_time or datetime.now(), **payload.model_dump(exclude={"event_time"}))
    session.add(event)
    session.flush()
    return {"id": str(event.id), "shipment_id": str(shipment_id), **payload.model_dump()}


@router.post("/shipments/{shipment_id}/revalidate")
def revalidate_shipment(shipment_id: UUID, session: Session = Depends(get_db), user: User = Depends(require_roles("admin", "analyst"))) -> dict:
    if session.get(Shipment, shipment_id) is None:
        raise AppError("not_found", "Shipment not found.", status=404)
    return run_scan(session, user.email, shipment_id)


@router.get("/shipments/{shipment_id}")
def get_shipment(shipment_id: UUID, session: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    from app.models.entities import Invoice, PackingList

    row = session.scalar(
        select(Shipment)
        .options(
            selectinload(Shipment.supplier),
            selectinload(Shipment.tracking_events),
            selectinload(Shipment.exceptions),
            selectinload(Shipment.invoices).selectinload(Invoice.lines),
            selectinload(Shipment.packing_lists).selectinload(PackingList.lines),
            selectinload(Shipment.items),
            selectinload(Shipment.events),
        )
        .where(Shipment.id == shipment_id)
    )
    if row is None or not can_see_shipment(user, row):
        raise AppError("not_found", "Shipment not found.", status=404)
    result = {
        "id": str(row.id),
        "reference_no": row.reference_no,
        "supplier": row.supplier.name if row.supplier else "",
        "carrier": row.carrier,
        "destination_port": row.destination_port,
        "status": row.status,
        "expected_arrival_date": row.expected_arrival_date.isoformat() if row.expected_arrival_date else None,
        "events": [
            {"event_type": event.event_type, "location": event.location, "source": event.source}
            for event in row.tracking_events
        ],
        "exceptions": [_exception_dict(exc) for exc in row.exceptions],
        "invoices": [
            {
                "invoice_no": invoice.invoice_no,
                "currency": invoice.currency,
                "total_amount": float(invoice.total_amount or 0),
                "lines": [
                    {"description": line.description, "hs_code": line.hs_code, "quantity": float(line.quantity or 0)}
                    for line in invoice.lines
                ],
            }
            for invoice in row.invoices
        ],
        "packing_lists": [
            {
                "gross_weight_kg": float(packing.gross_weight_kg or 0),
                "net_weight_kg": float(packing.net_weight_kg or 0),
                "lines": [
                    {"description": line.description, "quantity": float(line.quantity or 0)} for line in packing.lines
                ],
            }
            for packing in row.packing_lists
        ],
    }
    result.update(_shipment_dict(row, include_children=True))
    return result


@router.post("/exceptions/scan", dependencies=[Depends(limit_user("admin_action"))])
def scan(
    shipment_id: UUID | None = None,
    session: Session = Depends(get_db),
    _: str = Depends(require_api_key),
    actor: str = Depends(actor_header),
) -> dict:
    return run_scan(session, actor, shipment_id)


@router.get("/exceptions")
def list_exceptions(
    session: Session = Depends(get_db),
    severity: str | None = None,
    status: str | None = None,
    rule_code: str | None = None,
    shipment: UUID | None = None,
    assignee: UUID | None = None,
    cross_system: bool = False,
    page: int = Query(default=1, ge=1),
    page_size: int | None = Query(default=None, ge=1, le=500),
    user: User = Depends(current_user),
) -> list[dict]:
    stmt = (
        select(ShipmentException)
        .options(selectinload(ShipmentException.shipment).selectinload(Shipment.supplier))
        .order_by(ShipmentException.detected_at.desc())
    )
    if is_scoped(user):
        stmt = stmt.where(ShipmentException.shipment_id.in_(visible_shipment_ids(user)))
    if severity:
        stmt = stmt.where(ShipmentException.severity == severity)
    if status:
        stmt = stmt.where(ShipmentException.status == status)
    if rule_code:
        canonical = {"SHIPMENT_DELAYED": "SHP_ETA_DELAY"}.get(rule_code, rule_code)
        stmt = stmt.where(ShipmentException.rule_code == canonical)
    if shipment:
        stmt = stmt.where(ShipmentException.shipment_id == shipment)
    if assignee:
        stmt = stmt.where(ShipmentException.assigned_to == assignee)
    if cross_system:
        stmt = stmt.where(ShipmentException.rule_code.in_([
            "cutoff_risk", "road_delay_vessel_impact", "free_days_pickup_gap",
            "hold_blocks_dispatch", "weight_mismatch_cross_doc", "container_mismatch",
            "handoff_stalled", "pod_missing",
        ]))
    if page_size is not None:
        stmt = stmt.offset((page - 1) * page_size).limit(page_size)
    rows = session.scalars(stmt).all()
    return [_exception_dict(row) for row in rows]


@router.get("/exceptions/stats")
def exception_stats(session: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    stmt = select(ShipmentException.status, func.count()).group_by(ShipmentException.status)
    if is_scoped(user):
        stmt = stmt.where(ShipmentException.shipment_id.in_(visible_shipment_ids(user)))
    rows = session.execute(stmt).all()
    return {"by_status": {status: count for status, count in rows}, "total": sum(count for _, count in rows)}


@router.get("/exceptions/{exception_id}")
def get_exception(exception_id: UUID, session: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    row = session.scalar(
        select(ShipmentException)
        .options(selectinload(ShipmentException.shipment).selectinload(Shipment.supplier))
        .where(ShipmentException.id == exception_id)
    )
    if row is None or not can_see_shipment(user, row.shipment):
        raise AppError("not_found", "Exception not found.", status=404)
    return _exception_dict(row)


@router.patch("/exceptions/{exception_id}")
def patch_exception(
    exception_id: UUID,
    payload: ExceptionPatch,
    session: Session = Depends(get_db),
    user: User = Depends(require_roles("admin", "analyst")),
) -> dict:
    row = session.scalar(select(ShipmentException).where(ShipmentException.id == exception_id))
    if row is None:
        raise AppError("not_found", "Exception not found.", status=404)
    if row.version != payload.version:
        raise AppError("version_conflict", "Exception was changed by another user.", status=409, details={"current_version": row.version})
    before = _exception_dict(row)
    if payload.status is not None:
        allowed = {"open", "investigating", "pending_info", "resolved", "dismissed"}
        if payload.status not in allowed:
            raise AppError("invalid_status", "Invalid exception status.")
        row.status = payload.status
        if payload.status in {"resolved", "dismissed"}:
            row.resolved_at = datetime.now()
            row.resolved_by = user.id
            from app.services.portline_outbox import emit_exception_event
            emit_exception_event(session, row, "resolved", payload.resolution_note or payload.status)
    if payload.assigned_to is not None:
        if session.get(User, payload.assigned_to) is None:
            raise AppError("not_found", "Assignee not found.", status=404)
        row.assigned_to = payload.assigned_to
    if payload.resolution_note is not None:
        row.resolution_note = payload.resolution_note
    row.version += 1
    session.add(ExceptionEvent(exception_id=row.id, event_type="status_changed", actor_id=user.id, body=payload.resolution_note or "Exception updated", payload={"status": row.status}))
    from app.services.audit import write_audit
    write_audit(session, actor=user.email, event_type="exception.updated", entity_type="exception", entity_id=str(row.id), payload={"before": before, "after": _exception_dict(row)})
    session.flush()
    return _exception_dict(row)


@router.post("/exceptions/{exception_id}/comments", status_code=201)
def comment_exception(
    exception_id: UUID,
    payload: ExceptionComment,
    session: Session = Depends(get_db),
    user: User = Depends(require_roles("admin", "analyst")),
) -> dict:
    row = session.get(ShipmentException, exception_id)
    if row is None:
        raise AppError("not_found", "Exception not found.", status=404)
    event = ExceptionEvent(exception_id=row.id, event_type="comment", actor_id=user.id, body=payload.body, payload={})
    session.add(event)
    session.flush()
    return {"id": str(event.id), "event_type": event.event_type, "body": event.body, "created_at": event.created_at.isoformat()}


@router.get("/exceptions/{exception_id}/events")
def exception_events(exception_id: UUID, session: Session = Depends(get_db), user: User = Depends(current_user)) -> list[dict]:
    parent = session.get(ShipmentException, exception_id)
    if parent is None or not can_see_shipment(user, parent.shipment):
        raise AppError("not_found", "Exception not found.", status=404)
    rows = session.scalars(select(ExceptionEvent).where(ExceptionEvent.exception_id == exception_id).order_by(ExceptionEvent.created_at)).all()
    return [{"id": str(row.id), "event_type": row.event_type, "body": row.body, "payload": row.payload, "created_at": row.created_at.isoformat()} for row in rows]




@router.post("/exceptions/{exception_id}/propose-action")
def propose_exception(
    exception_id: UUID,
    session: Session = Depends(get_db),
    _: str = Depends(require_api_key),
    actor: str = Depends(actor_header),
) -> dict:
    row = session.scalar(
        select(ShipmentException)
        .options(selectinload(ShipmentException.shipment).selectinload(Shipment.supplier))
        .where(ShipmentException.id == exception_id)
    )
    if row is None:
        raise AppError("not_found", "Exception not found.", status=404)
    return _action_dict(propose_for_exception(session, row, actor))


@router.get("/investigate/tools")
def investigate_tools() -> list[dict]:
    return TOOL_DOCS


@router.post("/investigate", dependencies=[Depends(limit_user("ask"))])
def investigate(
    payload: dict,
    session: Session = Depends(get_db),
    _: str = Depends(require_api_key),
    actor: str = Depends(actor_header),
) -> dict:
    question = (payload.get("question") or "").strip()
    if not question:
        raise AppError("empty_question", "Question is required.")
    if len(question) > 2000:
        raise AppError("question_too_long", "Question exceeds 2000 characters.")
    voice_meta = payload.get("voice_meta")
    if voice_meta is not None and not isinstance(voice_meta, dict):
        raise AppError("invalid_voice_meta", "voice_meta must be an object.", status=422)
    record = run_investigation(session, question, actor, voice_meta=voice_meta)
    return _investigation_dict(session, record)


@router.get("/investigations")
def list_investigations(session: Session = Depends(get_db), user: User = Depends(current_user)) -> list[dict]:
    if is_scoped(user):
        return []  # answers aggregate across shipments the viewer may not see
    rows = session.scalars(select(Investigation).order_by(Investigation.created_at.desc())).all()
    return [
        {
            "id": str(row.id),
            "question": row.question,
            "status": row.status,
            "answer_summary": row.answer_summary,
            "created_at": row.created_at.isoformat(),
        }
        for row in rows
    ]


def _investigation_dict(session: Session, record: Investigation) -> dict:
    session.refresh(record)
    from app.models.entities import InvestigationClaim, InvestigationStep

    steps = session.scalars(
        select(InvestigationStep)
        .where(InvestigationStep.investigation_id == record.id)
        .order_by(InvestigationStep.step_no)
    ).all()
    claims = session.scalars(
        select(InvestigationClaim).where(InvestigationClaim.investigation_id == record.id)
    ).all()
    return {
        "id": str(record.id),
        "question": record.question,
        "status": record.status,
        "asked_by": record.asked_by,
        "summary": record.answer_summary,
        "limitations": record.limitations,
        "recommended_actions": record.recommended_actions,
        "planner_mode": record.planner_mode,
        "created_at": record.created_at.isoformat() if record.created_at else None,
        "completed_at": record.completed_at.isoformat() if record.completed_at else None,
        "steps": [
            {
                "step_no": step.step_no,
                "tool_name": step.tool_name,
                "tool_args": step.tool_args,
                "row_count": step.row_count,
                "duration_ms": step.duration_ms,
                "rows": step.result_rows,
            }
            for step in steps
        ],
        "claims": [
            {
                "text": claim.claim_text,
                "label": claim.label,
                "evidence_refs": claim.evidence_refs,
                "verified": claim.verified,
            }
            for claim in claims
        ],
    }


@router.get("/investigations/{investigation_id}")
def get_investigation(investigation_id: UUID, session: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    record = session.get(Investigation, investigation_id)
    if record is None or is_scoped(user):
        raise AppError("not_found", "Investigation not found.", status=404)
    return _investigation_dict(session, record)


@router.post("/investigations/{investigation_id}/propose-action")
def propose_investigation(
    investigation_id: UUID,
    session: Session = Depends(get_db),
    _: str = Depends(require_api_key),
    actor: str = Depends(actor_header),
) -> dict:
    record = session.get(Investigation, investigation_id)
    if record is None:
        raise AppError("not_found", "Investigation not found.", status=404)
    return _action_dict(propose_for_investigation(session, record, actor))


@router.get("/actions")
def list_actions(session: Session = Depends(get_db), status: str | None = None, user: User = Depends(current_user)) -> list[dict]:
    stmt = select(ProposedAction).order_by(ProposedAction.created_at.desc())
    if is_scoped(user):
        stmt = stmt.join(ShipmentException, ProposedAction.exception_id == ShipmentException.id).where(
            ShipmentException.shipment_id.in_(visible_shipment_ids(user)))
    if status:
        stmt = stmt.where(ProposedAction.status == status)
    return [_action_dict(row) for row in session.scalars(stmt).all()]


@router.post("/actions/{action_id}/approve")
def approve_action(
    action_id: UUID,
    payload: dict | None = None,
    session: Session = Depends(get_db),
    _: str = Depends(require_api_key),
    actor: str = Depends(actor_header),
) -> dict:
    payload = payload or {}
    row = session.get(ProposedAction, action_id)
    if row is None:
        raise AppError("not_found", "Action not found.", status=404)
    decided = decide_action(
        session,
        row,
        actor=actor,
        decision="approve",
        subject=payload.get("draft_subject"),
        body=payload.get("draft_body"),
        idempotency_key=payload.get("idempotency_key"),
    )
    return _action_dict(decided)


@router.post("/actions/{action_id}/reject")
def reject_action(
    action_id: UUID,
    payload: dict | None = None,
    session: Session = Depends(get_db),
    _: str = Depends(require_api_key),
    actor: str = Depends(actor_header),
) -> dict:
    payload = payload or {}
    row = session.get(ProposedAction, action_id)
    if row is None:
        raise AppError("not_found", "Action not found.", status=404)
    decided = decide_action(
        session,
        row,
        actor=actor,
        decision="reject",
        reason=payload.get("reason") or "",
    )
    return _action_dict(decided)


@router.get("/audit")
def audit(session: Session = Depends(get_db), event_type: str | None = None, _user: User = Depends(require_roles("admin"))) -> list[dict]:
    stmt = select(AuditLog).order_by(AuditLog.timestamp.desc())
    if event_type:
        stmt = stmt.where(AuditLog.event_type == event_type)
    rows = session.scalars(stmt.limit(200)).all()
    return [
        {
            "id": str(row.id),
            "actor": row.actor,
            "event_type": row.event_type,
            "entity_type": row.entity_type,
            "entity_id": row.entity_id,
            "payload": row.payload,
            "timestamp": row.timestamp.isoformat(),
        }
        for row in rows
    ]


@router.get("/rule-settings")
def get_rule_settings(session: Session = Depends(get_db)) -> list[dict]:
    return [
        {
            "key": row.key,
            "value": row.value,
            "description": row.description,
            "updated_by": row.updated_by,
            "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        }
        for row in list_settings(session)
    ]


@router.get("/config/rules")
def get_rule_configs(session: Session = Depends(get_db)) -> list[dict]:
    rows = session.scalars(select(RuleConfig).order_by(RuleConfig.rule_code)).all()
    return [{"id": str(row.id), "rule_code": row.rule_code, "enabled": row.enabled, "severity": row.severity,
             "params": row.params, "updated_by": str(row.updated_by) if row.updated_by else None} for row in rows]


@router.put("/config/rules")
def put_rule_configs(payload: dict, session: Session = Depends(get_db), user: User = Depends(require_roles("admin"))) -> list[dict]:
    changes = payload.get("rules") or []
    existing = {row.rule_code: row for row in session.scalars(select(RuleConfig)).all()}
    for item in changes:
        code = str(item.get("rule_code", ""))
        if code not in existing:
            raise AppError("unknown_rule", f"Unknown rule '{code}'.")
        row = existing[code]
        if "enabled" in item:
            row.enabled = bool(item["enabled"])
        if "severity" in item:
            if item["severity"] not in {"low", "medium", "high", "critical"}:
                raise AppError("invalid_severity", "Invalid severity.")
            row.severity = item["severity"]
        if "params" in item:
            row.params = item["params"] or {}
        row.updated_by = user.id
    from app.services.audit import write_audit
    write_audit(session, actor=user.email, event_type="rule_configs.updated", entity_type="rule_configs", entity_id="rule_configs", payload={"rules": changes})
    session.flush()
    return get_rule_configs(session)


@router.get("/config/required-documents")
def get_required_documents(session: Session = Depends(get_db)) -> list[dict]:
    rows = session.scalars(select(RequiredDocument).order_by(RequiredDocument.shipment_mode, RequiredDocument.doc_type)).all()
    return [{"id": str(row.id), "shipment_mode": row.shipment_mode, "incoterm": row.incoterm,
             "doc_type": row.doc_type, "grace_hours": row.grace_hours} for row in rows]


@router.put("/config/required-documents")
def put_required_documents(payload: dict, session: Session = Depends(get_db), user: User = Depends(require_roles("admin"))) -> list[dict]:
    rows = payload.get("documents") or []
    session.query(RequiredDocument).delete()
    for item in rows:
        session.add(RequiredDocument(shipment_mode=item.get("shipment_mode", "sea"), incoterm=item.get("incoterm"), doc_type=item["doc_type"], grace_hours=int(item.get("grace_hours", 0))))
    from app.services.audit import write_audit
    write_audit(session, actor=user.email, event_type="required_documents.updated", entity_type="required_documents", entity_id="required_documents", payload={"documents": rows})
    session.flush()
    return get_required_documents(session)


@router.put("/rule-settings")
def put_rule_settings(
    payload: dict,
    session: Session = Depends(get_db),
    _: User = Depends(require_roles("admin")),
    actor: str = Depends(actor_header),
) -> list[dict]:
    changes = payload.get("settings") or {}
    rows = update_settings(session, {str(key): str(value) for key, value in changes.items()}, actor)
    return [{"key": row.key, "value": row.value, "description": row.description} for row in rows]


@router.post("/rule-settings/impact")
def rule_settings_impact(
    payload: dict,
    session: Session = Depends(get_db),
    _: User = Depends(require_roles("admin")),
) -> dict:
    changes = payload.get("settings") or {}
    return impact_preview(session, {str(key): str(value) for key, value in changes.items()})


@router.get("/dashboard/summary")
def get_dashboard_summary(session: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    return dashboard_summary(session, assigned_to=assigned_filter(user))


@router.get("/sim/carrier/tracking/{reference}")
async def carrier_tracking(reference: str, mode: str | None = Query(default=None)) -> dict:
    return await simulate_tracking(reference, mode)


@router.post("/simulator/shipments/{shipment_id}/events", status_code=201)
def simulator_event(shipment_id: UUID, payload: ShipmentEventInput, session: Session = Depends(get_db), user: User = Depends(require_roles("admin"))) -> dict:
    if not get_settings().enable_simulator:
        raise AppError("simulator_disabled", "The carrier event simulator is disabled.", status=403)
    shipment = session.get(Shipment, shipment_id)
    if shipment is None:
        raise AppError("not_found", "Shipment not found.", status=404)
    event = ShipmentEvent(shipment_id=shipment_id, event_time=payload.event_time or datetime.now(), source="simulator", event_type=payload.event_type, location=payload.location, description=payload.description, payload=payload.payload)
    session.add(event)
    session.flush()
    result = run_scan(session, user.email, shipment_id)
    return {"event": {"id": str(event.id), "event_type": event.event_type, "source": event.source}, "revalidation": result}


@router.get("/integration/mode")
def integration_mode_get() -> dict:
    return {"mode": get_break_mode(), "break_it": get_break_mode() != "ok"}


@router.put("/integration/mode")
def integration_mode_put(
    payload: dict,
    session: Session = Depends(get_db),
    _: User = Depends(require_roles("admin")),
    actor: str = Depends(actor_header),
) -> dict:
    from app.services.audit import write_audit

    if "break_it" in payload and "mode" not in payload:
        mode = "error" if payload.get("break_it") else "ok"
    else:
        mode = payload.get("mode") or "flaky"
    try:
        applied = set_break_mode(mode)
    except ValueError as exc:
        raise AppError("invalid_mode", str(exc)) from exc
    write_audit(
        session,
        actor=actor,
        event_type="integration.mode",
        entity_type="carrier_sim",
        entity_id="carrier_tracking",
        payload={"mode": applied},
    )
    return {"mode": applied, "break_it": applied != "ok"}


@router.post("/integration/sync", dependencies=[Depends(limit_user("admin_action"))])
@router.post("/integrations/sync", dependencies=[Depends(limit_user("admin_action"))])
async def integration_sync(
    payload: dict | None = None,
    session: Session = Depends(get_db),
    _: str = Depends(require_api_key),
    actor: str = Depends(actor_header),
) -> dict:
    payload = payload or {}
    references = payload.get("references")
    if not references:
        references = list(
            session.scalars(
                select(Shipment.reference_no).where(Shipment.status.in_(["delayed", "in_transit"])).limit(8)
            ).all()
        )
    mode = payload.get("mode") or get_break_mode()
    return await sync_references(session, list(references), actor, mode)


@router.get("/integration/health")
@router.get("/integrations/health")
def integration_health(session: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    snapshot = health_snapshot(session)
    if is_scoped(user):
        snapshot["runs"] = []
    snapshot["mode"] = get_break_mode()
    snapshot["break_it"] = get_break_mode() != "ok"
    return snapshot


@router.post("/implementation/preview")
async def implementation_preview(
    file: UploadFile = File(...),
    entity_type: str = Form(default="shipments"),
    _: str = Depends(require_api_key),
) -> dict:
    data = await _csv_bytes(file)
    return preview_csv(data, entity_type)


@router.get("/mapping-profiles")
def get_profiles(session: Session = Depends(get_db)) -> list[dict]:
    rows = session.scalars(select(MappingProfile).order_by(MappingProfile.created_at.desc())).all()
    return [
        {
            "id": str(row.id),
            "name": row.name,
            "customer_name": row.customer_name,
            "entity_type": row.entity_type,
            "column_map": row.column_map,
        }
        for row in rows
    ]


@router.post("/mapping-profiles")
def post_profile(
    payload: dict,
    session: Session = Depends(get_db),
    _: str = Depends(require_api_key),
    actor: str = Depends(actor_header),
) -> dict:
    profile = save_profile(
        session,
        name=payload.get("name") or "Customer profile",
        entity_type=payload.get("entity_type") or "shipments",
        column_map=payload.get("column_map") or {},
        customer_name=payload.get("customer_name") or "",
        actor=actor,
    )
    return {"id": str(profile.id), "name": profile.name, "column_map": profile.column_map}


@router.post("/implementation/run", dependencies=[Depends(limit_user("upload"))])
async def implementation_run(
    file: UploadFile = File(...),
    profile_id: str = Form(...),
    session: Session = Depends(get_db),
    _: str = Depends(require_api_key),
    actor: str = Depends(actor_header),
) -> dict:
    profile = session.get(MappingProfile, UUID(profile_id))
    if profile is None:
        raise AppError("not_found", "Mapping profile not found.", status=404)
    data = await _csv_bytes(file)
    return run_implementation(
        session,
        data=data,
        filename=file.filename or "customer.csv",
        profile=profile,
        actor=actor,
    )


@router.get("/implementation/report/{profile_id}", response_class=PlainTextResponse)
def latest_note(profile_id: UUID, _user: User = Depends(require_roles("admin", "analyst"))) -> str:
    return f"Run POST /api/v1/implementation/run with profile {profile_id} to generate a report.\n"


@router.get("/stats/rules")
def rule_stats(session: Session = Depends(get_db)) -> dict:
    rows = session.execute(
        select(ShipmentException.rule_code, ShipmentException.severity, func.count())
        .where(ShipmentException.status == "open")
        .group_by(ShipmentException.rule_code, ShipmentException.severity)
    ).all()
    return {"open": [{"rule_code": code, "severity": severity, "count": count} for code, severity, count in rows]}


@router.post("/documents", status_code=202, dependencies=[Depends(limit_user("upload"))])
async def upload_document(
    file: UploadFile = File(...),
    shipment_id: UUID | None = Form(default=None),
    doc_type: str | None = Form(default=None),
    session: Session = Depends(get_db),
    user: User = Depends(require_roles("admin", "analyst")),
) -> dict:
    filename = file.filename or "upload"
    if Path(filename).name != filename:
        raise AppError("invalid_filename", "Path traversal filenames are not accepted.", status=400)
    data = await file.read()
    validated = validate_upload(filename, file.content_type, data)
    scan_bytes(data)
    _check_shipment_access(session, user, shipment_id)
    digest = hashlib.sha256(data).hexdigest()
    existing = session.scalar(select(Document).where(Document.sha256 == digest, Document.uploaded_by == user.id))
    if existing is not None and existing.deleted_at is not None:
        # Re-uploading the same bytes replaces the soft-deleted copy.
        old_key, old_storage = existing.storage_key, get_storage()
        session.delete(existing)
        session.flush()
        after_commit(session, lambda: old_storage.delete(old_key))
        existing = None
    if existing is not None:
        raise AppError("duplicate_document", "This user has already uploaded this document.", status=409,
                       details={"document_id": str(existing.id)})
    suffix = filename.lower().rsplit(".", 1)[-1]
    key = f"{uuid4().hex}/{uuid4().hex}.{suffix}"
    row = Document(
        shipment_id=shipment_id, uploaded_by=user.id, doc_type=doc_type or _document_type(filename),
        doc_type_source="user" if doc_type else "filename", original_filename=filename,
        storage_key=key, mime_type=validated.mime_type, size_bytes=len(data), sha256=digest,
        page_count=validated.page_count if validated.mime_type != "application/pdf" else 0,
        status="uploaded", status_message="Queued for parsing.", version=1,
    )
    session.add(row)
    session.flush()
    storage = get_storage()
    storage.put(key, data)
    # If enqueue/flush/commit fails after the object was written, remove the orphan.
    on_rollback(session, lambda: storage.delete(key))
    enqueue_document(session, row)
    session.flush()
    return _document_dict(row)


@router.get("/documents")
def list_documents(
    doc_type: str | None = Query(default=None),
    status: str | None = Query(default=None),
    shipment_id: UUID | None = Query(default=None),
    session: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> list[dict]:
    _check_shipment_access(session, user, shipment_id)
    stmt = select(Document).options(selectinload(Document.jobs)).order_by(Document.created_at.desc())
    stmt = stmt.where(Document.deleted_at.is_(None))
    if doc_type:
        stmt = stmt.where(Document.doc_type == doc_type)
    if status:
        stmt = stmt.where(Document.status == status)
    if shipment_id:
        stmt = stmt.where(Document.shipment_id == shipment_id)
    if user.role == "viewer":
        stmt = stmt.join(Shipment, Document.shipment_id == Shipment.id).where(Shipment.assigned_to == user.id)
    rows = session.scalars(stmt).unique().all()
    return [_document_dict(row) for row in rows]


@router.get("/documents/{document_id}/file")
def document_file(document_id: UUID, session: Session = Depends(get_db), user: User = Depends(current_user)) -> StreamingResponse:
    row = _live_document(session, document_id)
    if row is None:
        raise AppError("not_found", "Document not found.", status=404)
    _check_document_access(session, user, row)
    try:
        data = get_storage().read(row.storage_key)
    except FileNotFoundError as exc:
        raise AppError("file_missing", "Document file is missing from storage.", status=404) from exc
    return StreamingResponse(iter([data]), media_type=row.mime_type,
                             headers={"Content-Disposition": _content_disposition(row.original_filename),
                                      "X-Content-Type-Options": "nosniff"})


def _content_disposition(filename: str) -> str:
    from urllib.parse import quote

    name = Path(filename or "document").name or "document"
    ascii_name = "".join(c if 32 <= ord(c) < 127 and c not in '"\\;' else "_" for c in name)
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(name, safe='')}"


@router.get("/documents/{document_id}/pages/{page_no}")
def document_page(document_id: UUID, page_no: int, session: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    row = _live_document(session, document_id)
    if row is None:
        raise AppError("not_found", "Document not found.", status=404)
    _check_document_access(session, user, row)
    page = session.scalar(select(DocumentPage).where(DocumentPage.document_id == document_id, DocumentPage.page_no == page_no))
    if page is None:
        raise AppError("not_found", "Document page not found.", status=404)
    return {"id": str(page.id), "document_id": str(page.document_id), "page_no": page.page_no,
            "text": page.text, "text_source": page.text_source,
            "ocr_confidence": float(page.ocr_confidence) if page.ocr_confidence is not None else None,
            "width": page.width, "height": page.height}


@router.get("/documents/{document_id}")
def get_document(document_id: UUID, session: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    row = session.scalar(select(Document).options(selectinload(Document.jobs), selectinload(Document.pages)).where(Document.id == document_id, Document.deleted_at.is_(None)))
    if row is None:
        raise AppError("not_found", "Document not found.", status=404)
    _check_document_access(session, user, row)
    result = _document_dict(row)
    result["pages"] = [{"page_no": page.page_no, "text": page.text, "text_source": page.text_source,
                        "ocr_confidence": float(page.ocr_confidence) if page.ocr_confidence is not None else None,
                        "width": page.width, "height": page.height} for page in row.pages]
    return result


@router.patch("/documents/{document_id}")
def patch_document(document_id: UUID, payload: DocumentPatch, session: Session = Depends(get_db), user: User = Depends(require_roles("admin", "analyst"))) -> dict:
    row = _live_document(session, document_id)
    if row is None:
        raise AppError("not_found", "Document not found.", status=404)
    if payload.version is not None and payload.version != row.version:
        raise AppError("version_conflict", "Document was changed by another user.", status=409,
                       details={"current_version": row.version})
    if "shipment_id" in payload.model_fields_set:
        _check_shipment_access(session, user, payload.shipment_id)
        row.shipment_id = payload.shipment_id
    if payload.doc_type is not None:
        if payload.doc_type not in {"commercial_invoice", "bill_of_lading", "packing_list", "other"}:
            raise AppError("invalid_doc_type", "Unsupported document type.")
        row.doc_type = payload.doc_type
        row.doc_type_source = "user"
    row.version += 1
    session.flush()
    return _document_dict(row)


@router.post("/documents/{document_id}/reprocess", status_code=202, dependencies=[Depends(limit_user("upload"))])
def reprocess_document(document_id: UUID, session: Session = Depends(get_db), user: User = Depends(require_roles("admin", "analyst"))) -> dict:
    row = _live_document(session, document_id)
    if row is None:
        raise AppError("not_found", "Document not found.", status=404)
    _check_document_access(session, user, row)
    if not get_storage().exists(row.storage_key):
        raise AppError("file_missing", "Document file is missing from storage.", status=404)
    row.status = "uploaded"
    row.status_message = "Reprocessing queued."
    row.version += 1
    job = enqueue_document(session, row)
    session.flush()
    return {"document": _document_dict(row), "job_id": str(job.id)}


@router.delete("/documents/{document_id}", status_code=204)
def delete_document(
    document_id: UUID,
    purge: bool = False,
    session: Session = Depends(get_db),
    user: User = Depends(require_roles("admin")),
) -> Response:
    """Hide the document (recoverable). ``?purge=true`` removes the row and the stored bytes for good."""
    row = session.get(Document, document_id)
    if row is None or (row.deleted_at is not None and not purge):
        raise AppError("not_found", "Document not found.", status=404)
    from app.services.audit import write_audit

    write_audit(session, actor=user.email, event_type="document.purged" if purge else "document.deleted",
                entity_type="document", entity_id=str(row.id), payload={"sha256": row.sha256})
    if not purge:
        row.deleted_at = datetime.now(UTC)
        row.version += 1
        return Response(status_code=204)
    key = row.storage_key
    session.delete(row)
    session.flush()
    storage = get_storage()
    # Remove the object only after the row deletion is durable; a failed commit keeps both.
    after_commit(session, lambda: storage.delete(key))
    return Response(status_code=204)


@router.post("/documents/{document_id}/restore")
def restore_document(
    document_id: UUID, session: Session = Depends(get_db), user: User = Depends(require_roles("admin"))
) -> dict:
    row = session.get(Document, document_id)
    if row is None or row.deleted_at is None:
        raise AppError("not_found", "Deleted document not found.", status=404)
    if not get_storage().exists(row.storage_key):
        raise AppError("file_missing", "Document file is missing from storage.", status=409)
    row.deleted_at = None
    row.version += 1
    if row.status != "parsed":
        row.status = "uploaded"
        enqueue_document(session, row)
    from app.services.audit import write_audit

    write_audit(session, actor=user.email, event_type="document.restored", entity_type="document",
                entity_id=str(row.id), payload={"sha256": row.sha256})
    session.flush()
    return _document_dict(row)


@router.get("/jobs")
def list_jobs(session: Session = Depends(get_db), _user: User = Depends(require_roles("admin"))) -> list[dict]:
    rows = session.scalars(select(Job).order_by(Job.created_at.desc())).all()
    return [{"id": str(row.id), "document_id": str(row.document_id), "stage": row.stage,
             "status": row.status, "attempts": row.attempts, "max_attempts": row.max_attempts,
             "run_after": row.run_after.isoformat(), "locked_by": row.locked_by,
             "locked_at": row.locked_at.isoformat() if row.locked_at else None,
             "last_error": row.last_error, "started_at": row.started_at.isoformat() if row.started_at else None,
             "finished_at": row.finished_at.isoformat() if row.finished_at else None,
             "duration_ms": row.duration_ms} for row in rows]


@router.post("/jobs/{job_id}/retry", status_code=202, dependencies=[Depends(limit_user("admin_action"))])
def retry_job(job_id: UUID, session: Session = Depends(get_db), _user: User = Depends(require_roles("admin"))) -> dict:
    row = session.get(Job, job_id)
    if row is None:
        raise AppError("not_found", "Job not found.", status=404)
    if row.status == "running":
        raise AppError("job_running", "This job is currently being processed.", status=409)
    row.status = "queued"
    row.attempts = 0  # a manual retry gets a fresh budget
    row.run_after = datetime.now(UTC)
    row.locked_by = None
    row.locked_at = None
    document = session.get(Document, row.document_id)
    if document:
        document.status = "uploaded"
        document.status_message = "Retry queued."
    session.flush()
    return {"id": str(row.id), "status": row.status, "document_id": str(row.document_id)}


class PickupRequestInput(BaseModel):
    to_address: str = Field(min_length=3, max_length=300)
    from_node: str = ""
    container_no: str = ""


@router.post("/exceptions/{exception_id}/request-pickup", status_code=201, dependencies=[Depends(limit_user("pickup"))])
def request_pickup(
    exception_id: UUID,
    payload: PickupRequestInput,
    session: Session = Depends(get_db),
    user: User = Depends(require_roles("admin", "analyst")),
) -> dict:
    """Ask Portline to send a truck for the container behind a free-days exception."""
    from app.services.portline_client import PortlineClient

    row = session.scalar(select(ShipmentException).where(ShipmentException.id == exception_id))
    if row is None:
        raise AppError("not_found", "Exception not found.", status=404)
    shipment = session.get(Shipment, row.shipment_id)
    job_ref = getattr(shipment, "job_ref", None)
    if not job_ref:
        raise AppError("no_portline_job", "This shipment is not linked to a Portline job yet.", status=422)
    containers = [c for c in (shipment.container_numbers or []) if c]
    container_no = (payload.container_no or shipment.container_no or (containers[0] if containers else "")).strip()
    if not container_no:
        raise AppError("no_container", "This shipment has no container number to pick up.", status=422)
    from_node = (payload.from_node or shipment.pod or shipment.destination_port or "Port").strip()
    body = {
        "job_ref": job_ref,
        "container_no": container_no,
        "from_node": from_node,
        "to_address": payload.to_address.strip(),
        "requested_by_system": "fortline",
    }
    # Same exception + container + address always maps to the same key, so a double click cannot book two trucks.
    key = str(uuid5(NAMESPACE_URL, f"fortline-pickup:{row.id}:{container_no}:{body['to_address']}"))
    result = PortlineClient().request("POST", "/api/pickup-requests", json_data=body, idempotency_key=key)
    session.add(ExceptionEvent(
        exception_id=row.id, event_type="comment", actor_id=user.id,
        body=f"Pickup requested in Portline for {container_no} to {body['to_address']}.",
        payload={"pickup_request": result.get("id") if isinstance(result, dict) else None},
    ))
    session.flush()
    return {"job_ref": job_ref, "container_no": container_no, "status": (result or {}).get("status", "pending")}
