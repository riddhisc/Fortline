"""CSV ingestion with partial success, duplicate detection, and column maps."""

import csv
import io
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models.entities import (
    IngestError,
    Invoice,
    InvoiceLine,
    PackingList,
    PackingListLine,
    Shipment,
    SourceFile,
    Supplier,
    TrackingEvent,
)
from app.services.audit import write_audit
from app.services.cleaning import parse_date, parse_number, sha256_bytes, sha256_text

CANONICAL: dict[str, list[str]] = {
    "shipments": [
        "reference_no",
        "supplier_name",
        "carrier",
        "origin_port",
        "destination_port",
        "incoterm",
        "expected_arrival_date",
        "status",
        "currency",
        "country",
        "contact_email",
    ],
    "invoices": [
        "reference_no",
        "invoice_no",
        "invoice_date",
        "currency",
        "total_amount",
        "description",
        "hs_code",
        "quantity",
        "unit_price",
        "line_total",
    ],
    "packing_lists": [
        "reference_no",
        "description",
        "hs_code",
        "quantity",
        "total_packages",
        "gross_weight_kg",
        "net_weight_kg",
    ],
    "tracking": ["reference_no", "event_type", "location", "event_time"],
}

ALIASES: dict[str, list[str]] = {
    "reference_no": ["reference_no", "shipment_ref", "shipment reference", "bl number", "bl no", "b/l", "hawb", "ref"],
    "supplier_name": ["supplier_name", "supplier", "vendor", "shipper", "exporter"],
    "carrier": ["carrier", "shipping line", "line", "vessel operator"],
    "origin_port": ["origin_port", "origin", "pol", "load port", "port of loading"],
    "destination_port": ["destination_port", "destination", "pod", "discharge port", "port of discharge"],
    "incoterm": ["incoterm", "inco term", "trade term"],
    "expected_arrival_date": ["expected_arrival_date", "eta", "expected arrival", "arrival date"],
    "status": ["status", "shipment status"],
    "currency": ["currency", "ccy", "agreed currency"],
    "country": ["country"],
    "contact_email": ["contact_email", "email"],
    "invoice_no": ["invoice_no", "invoice number", "inv no"],
    "invoice_date": ["invoice_date", "invoice date"],
    "total_amount": ["total_amount", "invoice total", "total"],
    "description": ["description", "goods", "item"],
    "hs_code": ["hs_code", "hs code", "hscode"],
    "quantity": ["quantity", "qty"],
    "unit_price": ["unit_price", "unit price", "rate"],
    "line_total": ["line_total", "line total", "amount"],
    "total_packages": ["total_packages", "packages", "cartons"],
    "gross_weight_kg": ["gross_weight_kg", "gross weight", "gross wt"],
    "net_weight_kg": ["net_weight_kg", "net weight", "net wt"],
    "event_type": ["event_type", "event", "status event"],
    "location": ["location", "place"],
    "event_time": ["event_time", "event time", "timestamp"],
}

REQUIRED = {
    "shipments": ["reference_no", "supplier_name", "destination_port"],
    "invoices": ["reference_no", "invoice_no"],
    "packing_lists": ["reference_no"],
    "tracking": ["reference_no", "event_type"],
}


def suggest_map(headers: list[str], entity_type: str) -> dict[str, str]:
    normalised = {header.strip().lower(): header for header in headers}
    mapping: dict[str, str] = {}
    for field in CANONICAL[entity_type]:
        for alias in ALIASES.get(field, [field]):
            if alias in normalised:
                mapping[field] = normalised[alias]
                break
    return mapping


def read_table(data: bytes) -> tuple[list[str], list[dict[str, str]]]:
    if not data.strip():
        raise AppError("empty_file", "The file is empty.")
    try:
        text = data.decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(text))
        original = list(reader.fieldnames or [])
        headers = [str(name).strip() for name in original]
    except Exception as exc:
        raise AppError("parse_error", "Could not read this file as CSV.") from exc
    if not headers:
        raise AppError("empty_file", "The file is empty.")
    rows: list[dict[str, str]] = []
    for raw in reader:
        rows.append(
            {header: str(raw.get(source) or "").strip() for header, source in zip(headers, original, strict=False)}
        )
    return headers, rows


def preview_csv(data: bytes, entity_type: str = "shipments") -> dict:
    if entity_type not in CANONICAL:
        raise AppError("unknown_entity", "entity_type must be shipments, invoices, packing_lists, or tracking.")
    headers, rows = read_table(data)
    return {
        "headers": headers,
        "sample_rows": rows[:5],
        "row_count": len(rows),
        "suggested_map": suggest_map(headers, entity_type),
        "canonical_fields": CANONICAL[entity_type],
        "required_fields": REQUIRED[entity_type],
    }


def _apply_map(
    headers: list[str],
    rows: list[dict[str, str]],
    column_map: dict[str, str] | None,
    entity_type: str,
) -> list[dict[str, str]]:
    # Saved profiles may intentionally pin only the columns a customer chose.
    # Fill any omitted canonical fields from the safe header aliases so a profile
    # remains usable when the source file still carries the standard names.
    mapping = {**suggest_map(headers, entity_type), **(column_map or {})}
    missing = [field for field in REQUIRED[entity_type] if field not in mapping or mapping[field] not in headers]
    if missing:
        raise AppError(
            "missing_headers",
            "Required columns are not mapped.",
            details={"missing": missing, "headers": headers},
        )
    renamed: list[dict[str, str]] = []
    for row in rows:
        renamed.append({field: row.get(header, "") for field, header in mapping.items() if header in headers})
    return renamed


def _cell(row: dict[str, str], field: str, default: str = "") -> str:
    return str(row.get(field, default) or default).strip()


def _get_supplier(session: Session, cache: dict[str, Supplier], name: str, country: str, email: str) -> Supplier:
    key = name.strip()
    if key in cache:
        return cache[key]
    found = session.scalar(select(Supplier).where(Supplier.name == key))
    if found:
        cache[key] = found
        return found
    row = Supplier(name=key, country=country or "India", contact_email=email)
    session.add(row)
    session.flush()
    cache[key] = row
    return row


def _shipment(session: Session, reference: str) -> Shipment | None:
    return session.scalar(select(Shipment).where(Shipment.reference_no == reference))


def ingest_csv(
    session: Session,
    *,
    data: bytes,
    filename: str,
    entity_type: str,
    actor: str,
    column_map: dict[str, str] | None = None,
) -> dict:
    if entity_type not in CANONICAL:
        raise AppError("unknown_entity", "Unsupported file type.")
    digest = sha256_bytes(data)
    existing = session.scalar(select(SourceFile).where(SourceFile.sha256 == digest))
    if existing:
        return {
            "already_imported": True,
            "source_file_id": str(existing.id),
            "filename": existing.filename,
            "uploaded_at": existing.uploaded_at.isoformat(),
            "row_count": existing.row_count,
            "error_count": existing.error_count,
            "accepted_references": [],
        }

    headers, rows = read_table(data)
    mapped_rows = _apply_map(headers, rows, column_map, entity_type)
    source = SourceFile(
        filename=filename or "upload.csv",
        file_type=entity_type,
        sha256=digest,
        status="processed",
        row_count=0,
        error_count=0,
    )
    session.add(source)
    session.flush()
    accepted: list[str] = []
    rejected: list[dict] = []
    suppliers: dict[str, Supplier] = {}

    for index, row in enumerate(mapped_rows):
        row_number = index + 2
        try:
            reference = _cell(row, "reference_no")
            if not reference:
                raise ValueError("reference_no is required")
            if entity_type == "shipments":
                _ingest_shipment(session, row, source, suppliers)
            elif entity_type == "invoices":
                _ingest_invoice(session, row, source)
            elif entity_type == "packing_lists":
                _ingest_packing(session, row, source)
            else:
                _ingest_tracking(session, row, source)
            accepted.append(reference)
        except Exception as exc:
            message = str(exc)
            rejected.append({"row_number": row_number, "message": message, "raw": row})
            session.add(
                IngestError(
                    source_file_id=source.id,
                    row_number=row_number,
                    field="row",
                    error_code="row_rejected",
                    message=message,
                    raw_row=row,
                )
            )

    source.row_count = len(accepted)
    source.error_count = len(rejected)
    source.status = "processed" if accepted else "failed"
    write_audit(
        session,
        actor=actor,
        event_type="ingest.completed",
        entity_type="source_file",
        entity_id=str(source.id),
        payload={"file_type": entity_type, "accepted": len(accepted), "rejected": len(rejected)},
    )
    session.flush()
    return {
        "already_imported": False,
        "source_file_id": str(source.id),
        "filename": source.filename,
        "uploaded_at": source.uploaded_at.isoformat(),
        "row_count": source.row_count,
        "error_count": source.error_count,
        "accepted_references": accepted,
        "rejected_rows": rejected,
    }


def _ingest_shipment(session: Session, row: dict[str, str], source: SourceFile, suppliers: dict[str, Supplier]) -> None:
    reference = _cell(row, "reference_no")
    if _shipment(session, reference):
        raise ValueError(f"{reference} already exists")
    eta_raw = _cell(row, "expected_arrival_date")
    eta = parse_date(eta_raw) if eta_raw else None
    supplier = _get_supplier(
        session,
        suppliers,
        _cell(row, "supplier_name"),
        _cell(row, "country", "India"),
        _cell(row, "contact_email"),
    )
    if not _cell(row, "supplier_name"):
        raise ValueError("supplier_name is required")
    destination = _cell(row, "destination_port")
    if not destination:
        raise ValueError("destination_port is required")
    session.add(
        Shipment(
            reference_no=reference,
            supplier_id=supplier.id,
            carrier=_cell(row, "carrier", "Unknown"),
            origin_port=_cell(row, "origin_port"),
            destination_port=destination,
            incoterm=_cell(row, "incoterm", "FOB") or "FOB",
            expected_arrival_date=eta,
            agreed_currency=(_cell(row, "currency", "INR") or "INR").upper(),
            status=_cell(row, "status", "booked") or "booked",
        )
    )
    session.flush()
    _ = source


def _ingest_invoice(session: Session, row: dict[str, str], source: SourceFile) -> None:
    shipment = _shipment(session, _cell(row, "reference_no"))
    if shipment is None:
        raise ValueError("shipment not found")
    invoice_no = _cell(row, "invoice_no")
    if not invoice_no:
        raise ValueError("invoice_no is required")
    total_raw = _cell(row, "total_amount")
    qty_raw = _cell(row, "quantity")
    price_raw = _cell(row, "unit_price")
    line_raw = _cell(row, "line_total")
    quantity = parse_number(qty_raw) if qty_raw else 0
    unit_price = parse_number(price_raw) if price_raw else 0
    line_total = parse_number(line_raw) if line_raw else (quantity or 0) * (unit_price or 0)
    total_amount = parse_number(total_raw) if total_raw else line_total
    date_raw = _cell(row, "invoice_date")
    payload = f"{shipment.supplier_id}|{invoice_no}|{total_amount}"
    invoice = Invoice(
        shipment_id=shipment.id,
        invoice_no=invoice_no,
        invoice_date=parse_date(date_raw) if date_raw else None,
        currency=(_cell(row, "currency", shipment.agreed_currency) or shipment.agreed_currency).upper(),
        total_amount=total_amount or 0,
        source_file_id=source.id,
        raw_payload=row,
        content_sha256=sha256_text(payload),
    )
    session.add(invoice)
    session.flush()
    session.add(
        InvoiceLine(
            invoice_id=invoice.id,
            description=_cell(row, "description"),
            hs_code=_cell(row, "hs_code"),
            quantity=quantity or 0,
            unit_price=unit_price or 0,
            line_total=line_total or 0,
        )
    )


def _ingest_packing(session: Session, row: dict[str, str], source: SourceFile) -> None:
    shipment = _shipment(session, _cell(row, "reference_no"))
    if shipment is None:
        raise ValueError("shipment not found")
    gross_raw = _cell(row, "gross_weight_kg")
    net_raw = _cell(row, "net_weight_kg")
    packages_raw = _cell(row, "total_packages")
    packing = session.scalar(select(PackingList).where(PackingList.shipment_id == shipment.id))
    if packing is None:
        packing = PackingList(
            shipment_id=shipment.id,
            total_packages=int(parse_number(packages_raw) or 0),
            gross_weight_kg=parse_number(gross_raw) if gross_raw else None,
            net_weight_kg=parse_number(net_raw) if net_raw else None,
            source_file_id=source.id,
        )
        session.add(packing)
        session.flush()
    qty_raw = _cell(row, "quantity")
    session.add(
        PackingListLine(
            packing_list_id=packing.id,
            description=_cell(row, "description"),
            hs_code=_cell(row, "hs_code"),
            quantity=parse_number(qty_raw) or 0,
        )
    )


def _ingest_tracking(session: Session, row: dict[str, str], source: SourceFile) -> None:
    shipment = _shipment(session, _cell(row, "reference_no"))
    if shipment is None:
        raise ValueError("shipment not found")
    when_raw = _cell(row, "event_time")
    when = None
    if when_raw:
        parsed = parse_date(when_raw)
        when = datetime(parsed.year, parsed.month, parsed.day, tzinfo=UTC)
    session.add(
        TrackingEvent(
            shipment_id=shipment.id,
            event_type=_cell(row, "event_type"),
            location=_cell(row, "location"),
            event_time=when,
            source_file_id=source.id,
            source="upload",
        )
    )
