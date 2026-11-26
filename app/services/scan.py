"""Build pure shipment views and run the deterministic rules."""

import hashlib
import json
from datetime import UTC, date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.entities import ExceptionEvent, Invoice, PackingList, Shipment, ShipmentException
from app.rules.engine import evaluate
from app.rules.types import EventView, LineView, ShipmentView
from app.services.audit import write_audit
from app.services.settings_store import rule_config_map, settings_map

SEVERITY_RANK = {"low": 0, "medium": 1, "high": 2}


def _f(value) -> float:
    return float(value or 0)


def to_view(shipment: Shipment) -> ShipmentView:
    invoice = shipment.invoices[0] if shipment.invoices else None
    packing = shipment.packing_lists[0] if shipment.packing_lists else None
    return ShipmentView(
        id=shipment.id,
        reference_no=shipment.reference_no,
        supplier_name=shipment.supplier.name if shipment.supplier else "",
        carrier=shipment.carrier,
        destination_port=shipment.destination_port,
        expected_arrival_date=shipment.expected_arrival_date,
        agreed_currency=shipment.agreed_currency,
        invoice_lines=[
            LineView(
                description=line.description,
                hs_code=line.hs_code or "",
                quantity=_f(line.quantity),
                unit_price=_f(line.unit_price),
                line_total=_f(line.line_total),
            )
            for line in (invoice.lines if invoice else [])
        ],
        packing_lines=[
            LineView(description=line.description, hs_code=line.hs_code or "", quantity=_f(line.quantity))
            for line in (packing.lines if packing else [])
        ],
        invoice_total=_f(invoice.total_amount) if invoice else None,
        invoice_currency=invoice.currency if invoice else None,
        invoice_no=invoice.invoice_no if invoice else None,
        invoice_sha256=invoice.content_sha256 if invoice else "",
        gross_weight_kg=_f(packing.gross_weight_kg) if packing and packing.gross_weight_kg is not None else None,
        net_weight_kg=_f(packing.net_weight_kg) if packing and packing.net_weight_kg is not None else None,
        has_invoice=invoice is not None,
        has_packing=packing is not None,
        events=[
            EventView(event_type=event.event_type, location=event.location or "", event_time=event.event_time.isoformat() if event.event_time else "")
            for event in [*shipment.tracking_events, *shipment.events]
        ],
        shipper_name=shipment.shipper_name,
        consignee_name=shipment.consignee_name,
        origin_port=shipment.origin_port,
        bl_number=shipment.bl_number,
        vessel_name=shipment.vessel_name,
        voyage_no=shipment.voyage_no,
    )


def load_shipments(session: Session, shipment_id=None) -> list[Shipment]:
    stmt = select(Shipment).options(
        selectinload(Shipment.supplier),
        selectinload(Shipment.invoices).selectinload(Invoice.lines),
        selectinload(Shipment.packing_lists).selectinload(PackingList.lines),
        selectinload(Shipment.tracking_events),
        selectinload(Shipment.events),
    )
    if shipment_id is not None:
        stmt = stmt.where(Shipment.id == shipment_id)
    return list(session.scalars(stmt).unique().all())


def run_scan(session: Session, actor: str, shipment_id=None, today: date | None = None) -> dict:
    today = today or date.today()
    settings = {**settings_map(session), **rule_config_map(session)}
    if shipment_id is None:
        shipments = load_shipments(session)
        context = [to_view(shipment) for shipment in shipments]
        targets = context
    else:
        everyone = [to_view(shipment) for shipment in load_shipments(session)]
        targets = [view for view in everyone if view.id == shipment_id]
        context = everyone

    findings = evaluate(context, settings, today)
    target_ids = {view.id for view in targets}
    findings = [finding for finding in findings if finding.shipment_id in target_ids]

    grouped: dict[tuple, dict] = {}
    for finding in findings:
        key = (finding.shipment_id, finding.rule_code)
        bucket = grouped.setdefault(
            key,
            {
                "shipment_id": finding.shipment_id,
                "rule_code": finding.rule_code,
                "severity": finding.severity,
                "items": [],
            },
        )
        if SEVERITY_RANK[finding.severity] > SEVERITY_RANK[bucket["severity"]]:
            bucket["severity"] = finding.severity
        bucket["items"].append(finding.evidence)

    existing_stmt = select(ShipmentException)
    if shipment_id is not None:
        existing_stmt = existing_stmt.where(ShipmentException.shipment_id == shipment_id)
    existing_rows = list(session.scalars(existing_stmt).all())

    created = updated = resolved = 0
    active_keys: set[tuple] = set()
    for bucket in grouped.values():
        key = (bucket["shipment_id"], bucket["rule_code"])
        evidence = {"count": len(bucket["items"]), "items": bucket["items"]}
        fingerprint = hashlib.sha256(json.dumps(evidence, sort_keys=True, default=str).encode()).hexdigest()
        active_keys.add((bucket["shipment_id"], bucket["rule_code"], fingerprint))
        matching = [row for row in existing_rows if row.shipment_id == bucket["shipment_id"] and row.rule_code == bucket["rule_code"] and row.fingerprint == fingerprint]
        existing = next((row for row in matching if row.status in {"open", "investigating", "pending_info", "action_proposed"}), None)
        if existing:
            if existing.evidence != evidence or existing.severity != bucket["severity"]:
                existing.evidence = evidence
                existing.severity = bucket["severity"]
                existing.version += 1
                session.add(ExceptionEvent(exception_id=existing.id, event_type="updated", actor_id=None, body="Evidence refreshed", payload=evidence))
                updated += 1
            continue
        dismissed = next((row for row in matching if row.status == "dismissed"), None)
        if dismissed:
            continue
        reopened = next((row for row in matching if row.status == "auto_resolved"), None)
        if reopened:
            reopened.status = "open"
            reopened.resolved_at = None
            reopened.resolved_by = None
            reopened.version += 1
            session.add(ExceptionEvent(exception_id=reopened.id, event_type="reopened", body="Condition returned", payload=evidence))
            updated += 1
            continue
        row = ShipmentException(
            shipment_id=bucket["shipment_id"], rule_code=bucket["rule_code"], severity=bucket["severity"],
            status="open", scope="shipment", title=bucket["rule_code"], summary="Deterministic shipment rule fired",
            evidence=evidence, fingerprint=fingerprint, version=1,
        )
        session.add(row)
        session.flush()
        session.add(ExceptionEvent(exception_id=row.id, event_type="created", body="Rule fired", payload=evidence))
        created += 1
    for row in existing_rows:
        if row.status in {"open", "investigating", "pending_info"} and (row.shipment_id, row.rule_code, row.fingerprint) not in active_keys:
            row.status = "auto_resolved"
            row.resolved_at = datetime.now(UTC)
            row.version += 1
            session.add(ExceptionEvent(exception_id=row.id, event_type="auto_resolved", body="Condition cleared", payload={}))
            resolved += 1

    session.flush()
    summary = {"created": created, "updated": updated, "resolved": resolved, "open_findings": len(grouped)}
    write_audit(
        session,
        actor=actor,
        event_type="exceptions.scan",
        entity_type="scan",
        entity_id=str(shipment_id or "all"),
        payload=summary,
    )
    return summary
