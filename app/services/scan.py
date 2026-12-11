"""Build pure shipment views and run the deterministic rules."""

import hashlib
import json
from datetime import UTC, date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.entities import (
    ExceptionEvent,
    InboundEvent,
    Invoice,
    PackingList,
    PortlineJob,
    RoadLegSnapshot,
    RuleConfig,
    Shipment,
    ShipmentException,
)
from app.rules.cross_system import CrossSystemView, evaluate_cross_system
from app.rules.engine import evaluate
from app.rules.types import EventView, Finding, LineView, ShipmentView
from app.services.audit import write_audit
from app.services.portline_outbox import emit_exception_event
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


def cross_system_findings(session: Session, shipment: Shipment, settings: dict[str, str]) -> list[Finding]:
    """Build a cross-system view from persisted Fortline fields and Portline events."""
    if not shipment.job_ref:
        return []
    job = session.scalar(select(PortlineJob).where(PortlineJob.job_ref == shipment.job_ref))
    snapshot = session.get(RoadLegSnapshot, shipment.job_ref)
    events = list(session.scalars(select(InboundEvent).where(InboundEvent.job_ref == shipment.job_ref)).all())
    data_by_type = {event.event_type: (event.payload or {}).get("data", {}) for event in events}
    road_eta = snapshot.eta_port if snapshot else None
    road_delayed = bool(snapshot and (snapshot.status or "").lower() in {"delayed", "late"}) or "road_leg.delayed" in data_by_type
    truck_status = snapshot.status if snapshot else ""
    customs_hold = any(event.event_type in {"shipment.held", "customs.hold"} for event in events) or any(
        event.event_type == "customs.hold" for event in shipment.events
    )
    pickup_assigned = any((leg.details or {}).get("pickup_assigned") for leg in (job.legs if job else []))
    container_event = data_by_type.get("container.gated_in_port", {})
    delivery = data_by_type.get("delivery.completed", {})
    pod = data_by_type.get("pod.uploaded", {})
    invoice_weight = _f(shipment.invoices[0].total_weight_kg) if shipment.invoices and hasattr(shipment.invoices[0], "total_weight_kg") else None
    packing_weight = _f(shipment.packing_lists[0].gross_weight_kg) if shipment.packing_lists else None
    planned_handoff = next((leg.planned_end for leg in (job.legs if job else []) if leg.mode == "road"), None)
    handoff_received = next((event.occurred_at for event in events if event.event_type in {"truck.arrived_consignee", "container.gated_in_port"}), None)
    delivery_at = _event_time(delivery.get("completed_at")) or next((event.occurred_at for event in events if event.event_type == "delivery.completed"), None)
    pod_at = _event_time(pod.get("uploaded_at")) or next((event.occurred_at for event in events if event.event_type == "pod.uploaded"), None)
    params = {key: float(value) for key, value in settings.items() if key in {"cutoff_buffer_hours", "vessel_impact_hours", "free_days_warning_days", "weight_tolerance_pct", "handoff_grace_hours", "pod_missing_days"}}
    for finding in evaluate_cross_system(CrossSystemView(
        shipment_id=shipment.id, job_ref=shipment.job_ref, now=datetime.now(UTC),
        gate_cutoff_at=shipment.gate_cutoff_at, road_eta_at_port=road_eta, vessel_etd=shipment.etd,
        road_delayed=road_delayed, free_days_end=shipment.free_days_end, pickup_assigned=pickup_assigned,
        customs_hold=customs_hold, truck_status=truck_status, lorry_weight_kg=_event_number(container_event, "weight_kg"),
        invoice_weight_kg=invoice_weight, packing_weight_kg=packing_weight,
        booking_container_no=shipment.container_no or "", gated_container_no=container_event.get("container_no", ""),
        planned_handoff_at=planned_handoff, handoff_event_at=handoff_received, delivery_completed_at=delivery_at, pod_uploaded_at=pod_at,
    ), params):
        yield Finding(shipment_id=shipment.id, rule_code=finding["rule_code"], severity=finding["severity"], evidence=finding["evidence"])


def _event_time(value):
    if not value:
        return None
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def _event_number(data: dict, key: str):
    try:
        return float(data[key]) if data.get(key) is not None else None
    except (TypeError, ValueError):
        return None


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
    enabled_configs = {row.rule_code: row for row in session.scalars(select(RuleConfig)).all()}
    for shipment in load_shipments(session, shipment_id):
        for finding in cross_system_findings(session, shipment, settings):
            config = enabled_configs.get(finding.rule_code)
            if config is None or config.enabled:
                findings.append(finding)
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
            emit_exception_event(session, reopened, "opened")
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
        emit_exception_event(session, row, "opened")
        created += 1
    for row in existing_rows:
        if row.status in {"open", "investigating", "pending_info"} and (row.shipment_id, row.rule_code, row.fingerprint) not in active_keys:
            row.status = "auto_resolved"
            row.resolved_at = datetime.now(UTC)
            row.version += 1
            session.add(ExceptionEvent(exception_id=row.id, event_type="auto_resolved", body="Condition cleared", payload={}))
            emit_exception_event(session, row, "resolved", "Condition cleared automatically")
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
