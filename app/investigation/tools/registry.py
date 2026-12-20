"""Eight read-only investigation tools. They never accept raw SQL."""

from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.errors import AppError
from app.models.entities import Invoice, PackingList, Shipment, ShipmentException
from app.services.journey import get_job_journey
from app.services.settings_store import settings_map

ARRIVED = {"arrived", "arrival", "delivered"}
MISMATCH_RULES = {"INVOICE_PACKING_QTY_MISMATCH", "INVOICE_TOTAL_MISMATCH", "MISSING_DOCUMENT", "CURRENCY_MISMATCH"}
MAX_ROWS = 200


def _day(value) -> date | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    return value


def _in_window(value, date_from: date, date_to: date) -> bool:
    day = _day(value)
    return day is not None and date_from <= day <= date_to


def _load(session: Session) -> list[Shipment]:
    stmt = select(Shipment).options(
        selectinload(Shipment.supplier),
        selectinload(Shipment.tracking_events),
        selectinload(Shipment.invoices).selectinload(Invoice.lines),
        selectinload(Shipment.packing_lists).selectinload(PackingList.lines),
    )
    return list(session.scalars(stmt).unique().all())


def _late(shipment: Shipment, today: date, medium_days: float) -> bool:
    if shipment.expected_arrival_date is None:
        return False
    if any(event.event_type.lower() in ARRIVED for event in shipment.tracking_events):
        return False
    return (today - shipment.expected_arrival_date).days >= medium_days


def _qty_mismatch(shipment: Shipment, tolerance: float) -> bool:
    if not shipment.invoices or not shipment.packing_lists:
        return False
    packing = {" ".join(line.description.lower().split()): float(line.quantity or 0) for line in shipment.packing_lists[0].lines}
    for line in shipment.invoices[0].lines:
        key = " ".join(line.description.lower().split())
        if key not in packing:
            continue
        base = abs(float(line.quantity or 0)) or 1
        diff = abs(float(line.quantity or 0) - packing[key]) / base * 100
        if diff > tolerance:
            return True
    return False


def delays_by_port(session: Session, args: dict, today: date) -> list[dict]:
    settings = settings_map(session)
    medium = float(settings.get("delay_days_medium", 1))
    tolerance = float(settings.get("qty_mismatch_tolerance_pct", 0))
    port = (args.get("port") or "").strip().lower()
    grouped: dict[str, dict] = {}
    for shipment in _load(session):
        if args.get("assigned_to") and shipment.assigned_to != args["assigned_to"]:
            continue
        if not _in_window(shipment.created_at, args["date_from"], args["date_to"]):
            continue
        if port and shipment.destination_port.lower() != port:
            continue
        bucket = grouped.setdefault(
            shipment.destination_port,
            {"port": shipment.destination_port, "total_count": 0, "late_count": 0, "late_with_qty_mismatch": 0},
        )
        bucket["total_count"] += 1
        if _late(shipment, today, medium):
            bucket["late_count"] += 1
            if _qty_mismatch(shipment, tolerance):
                bucket["late_with_qty_mismatch"] += 1
    rows = sorted(grouped.values(), key=lambda row: row["late_count"], reverse=True)
    return rows[:MAX_ROWS]


def delays_by_carrier(session: Session, args: dict, today: date) -> list[dict]:
    settings = settings_map(session)
    medium = float(settings.get("delay_days_medium", 1))
    port = (args.get("port") or "").strip().lower()
    grouped: dict[str, dict] = {}
    for shipment in _load(session):
        if not _in_window(shipment.created_at, args["date_from"], args["date_to"]):
            continue
        if port and shipment.destination_port.lower() != port:
            continue
        if not _late(shipment, today, medium):
            continue
        bucket = grouped.setdefault(shipment.carrier, {"carrier": shipment.carrier, "late_count": 0, "port": args.get("port") or "all"})
        bucket["late_count"] += 1
    rows = sorted(grouped.values(), key=lambda row: row["late_count"], reverse=True)
    return rows[:MAX_ROWS]


def mismatches_by_supplier(session: Session, args: dict, today: date) -> list[dict]:
    rule = args.get("rule_code")
    rows = session.scalars(select(ShipmentException).options(selectinload(ShipmentException.shipment).selectinload(Shipment.supplier))).all()
    grouped: dict[str, int] = {}
    for exc in rows:
        if exc.status not in {"open", "action_proposed"}:
            continue
        if not _in_window(exc.detected_at, args["date_from"], args["date_to"]):
            continue
        if exc.rule_code not in MISMATCH_RULES:
            continue
        if rule and exc.rule_code != rule:
            continue
        name = exc.shipment.supplier.name if exc.shipment and exc.shipment.supplier else "Unknown"
        grouped[name] = grouped.get(name, 0) + 1
    result = [{"supplier": name, "mismatch_count": count} for name, count in grouped.items()]
    result.sort(key=lambda row: row["mismatch_count"], reverse=True)
    return result[:MAX_ROWS]


def rules_fired(session: Session, args: dict, today: date) -> list[dict]:
    rows = session.scalars(select(ShipmentException)).all()
    grouped: dict[str, dict] = {}
    for exc in rows:
        if not _in_window(exc.detected_at, args["date_from"], args["date_to"]):
            continue
        bucket = grouped.setdefault(exc.rule_code, {"rule_code": exc.rule_code, "count": 0, "high": 0, "medium": 0, "low": 0})
        bucket["count"] += 1
        if exc.severity in bucket:
            bucket[exc.severity] += 1
    return sorted(grouped.values(), key=lambda row: row["count"], reverse=True)[:MAX_ROWS]


def repeat_offenders(session: Session, args: dict, today: date) -> list[dict]:
    entity = args.get("entity") or "supplier"
    window_days = min(int(args.get("window_days") or 30), 90)
    start = today - timedelta(days=window_days)
    rows = session.scalars(
        select(ShipmentException).options(selectinload(ShipmentException.shipment).selectinload(Shipment.supplier))
    ).all()
    grouped: dict[str, int] = {}
    for exc in rows:
        if not _in_window(exc.detected_at, start, today):
            continue
        shipment = exc.shipment
        if entity == "carrier":
            name = shipment.carrier if shipment else "Unknown"
        elif entity == "port":
            name = shipment.destination_port if shipment else "Unknown"
        else:
            name = shipment.supplier.name if shipment and shipment.supplier else "Unknown"
        grouped[name] = grouped.get(name, 0) + 1
    result = [{"entity": entity, "name": name, "exception_count": count} for name, count in grouped.items()]
    result.sort(key=lambda row: row["exception_count"], reverse=True)
    return result[:MAX_ROWS]


def open_exceptions_summary(session: Session, args: dict, today: date) -> list[dict]:
    min_severity = args.get("min_severity") or "low"
    rank = {"low": 0, "medium": 1, "high": 2}
    floor = rank.get(min_severity, 0)
    rows = [exc for exc in session.scalars(select(ShipmentException)).all() if exc.status == "open"]
    rows = [exc for exc in rows if _in_window(exc.detected_at, args["date_from"], args["date_to"])]
    rows = [exc for exc in rows if rank.get(exc.severity, 0) >= floor]
    by_rule: dict[str, int] = {}
    for exc in rows:
        by_rule[exc.rule_code] = by_rule.get(exc.rule_code, 0) + 1
    top_rule = max(by_rule, key=by_rule.get) if by_rule else ""
    return [
        {
            "open_count": len(rows),
            "high_count": sum(1 for exc in rows if exc.severity == "high"),
            "medium_count": sum(1 for exc in rows if exc.severity == "medium"),
            "low_count": sum(1 for exc in rows if exc.severity == "low"),
            "top_rule": top_rule,
            "top_rule_count": by_rule.get(top_rule, 0),
        }
    ]


def shipment_timeline(session: Session, args: dict, today: date) -> list[dict]:
    ref = (args.get("shipment_ref") or "").upper()
    shipment = session.scalar(
        select(Shipment).options(selectinload(Shipment.tracking_events), selectinload(Shipment.supplier)).where(Shipment.reference_no == ref)
    )
    if shipment is None:
        return []
    events = sorted(shipment.tracking_events, key=lambda event: event.event_time or datetime.min)
    return [
        {
            "reference_no": shipment.reference_no,
            "carrier": shipment.carrier,
            "destination_port": shipment.destination_port,
            "status": shipment.status,
            "supplier": shipment.supplier.name if shipment.supplier else "",
            "event_count": len(events),
            "events": [
                {"event_type": event.event_type, "location": event.location, "source": event.source}
                for event in events[:20]
            ],
        }
    ]


def shipment_document_check(session: Session, args: dict, today: date) -> list[dict]:
    ref = (args.get("shipment_ref") or "").upper()
    shipment = session.scalar(
        select(Shipment)
        .options(
            selectinload(Shipment.invoices).selectinload(Invoice.lines),
            selectinload(Shipment.packing_lists).selectinload(PackingList.lines),
        )
        .where(Shipment.reference_no == ref)
    )
    if shipment is None:
        return []
    invoice = shipment.invoices[0] if shipment.invoices else None
    packing = shipment.packing_lists[0] if shipment.packing_lists else None
    invoice_qty = float(invoice.lines[0].quantity) if invoice and invoice.lines else 0
    packing_qty = float(packing.lines[0].quantity) if packing and packing.lines else 0
    return [
        {
            "reference_no": shipment.reference_no,
            "has_invoice": invoice is not None,
            "has_packing_list": packing is not None,
            "invoice_qty": invoice_qty,
            "packing_qty": packing_qty,
            "quantities_match": invoice_qty == packing_qty and invoice is not None and packing is not None,
            "invoice_currency": invoice.currency if invoice else "",
            "agreed_currency": shipment.agreed_currency,
        }
    ]


def get_job_journey_tool(session: Session, args: dict, today: date) -> list[dict]:
    job_ref = (args.get("job_ref") or "").upper()
    try:
        return [get_job_journey(session, job_ref)]
    except AppError:
        return []


def get_road_leg(session: Session, args: dict, today: date) -> list[dict]:
    journey = get_job_journey_tool(session, args, today)
    if not journey:
        return []
    row = journey[0]
    return [{"job_ref": row["job_ref"], "source": "portline", "road_leg_snapshot": row["road_leg_snapshot"], "legs": [leg for leg in row["legs"] if leg["mode"] == "road"]}]


TOOLS = {
    "delays_by_port": delays_by_port,
    "delays_by_carrier": delays_by_carrier,
    "mismatches_by_supplier": mismatches_by_supplier,
    "rules_fired": rules_fired,
    "repeat_offenders": repeat_offenders,
    "open_exceptions_summary": open_exceptions_summary,
    "shipment_timeline": shipment_timeline,
    "shipment_document_check": shipment_document_check,
    "get_job_journey": get_job_journey_tool,
    "get_road_leg": get_road_leg,
}

TOOL_DOCS = [
    {"name": "open_exceptions_summary", "description": "What needs attention now?", "parameters": ["date_from", "date_to", "min_severity"]},
    {"name": "delays_by_port", "description": "Which ports have the most late shipments?", "parameters": ["date_from", "date_to", "port"]},
    {"name": "delays_by_carrier", "description": "Which carriers are late most often?", "parameters": ["date_from", "date_to", "port"]},
    {"name": "mismatches_by_supplier", "description": "Which suppliers have document mismatches?", "parameters": ["date_from", "date_to", "rule_code"]},
    {"name": "rules_fired", "description": "Which rules fired, how often, and how severe?", "parameters": ["date_from", "date_to"]},
    {"name": "repeat_offenders", "description": "Who keeps appearing in exceptions?", "parameters": ["entity", "window_days"]},
    {"name": "shipment_timeline", "description": "What happened to one shipment?", "parameters": ["shipment_ref"]},
    {"name": "shipment_document_check", "description": "Do one shipment's documents agree?", "parameters": ["shipment_ref"]},
    {"name": "get_job_journey", "description": "Show the ordered road, rail, and ocean journey for a Portline job.", "parameters": ["job_ref"]},
    {"name": "get_road_leg", "description": "Show the authoritative Portline road leg and latest snapshot.", "parameters": ["job_ref"]},
]
