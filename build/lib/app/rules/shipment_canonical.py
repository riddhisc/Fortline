"""Canonical shipment-level Phase 2 rules."""

from app.rules.types import Finding, RuleContext, ShipmentView


def _finding(view: ShipmentView, code: str, severity: str, evidence: dict) -> Finding:
    return Finding(shipment_id=view.id, rule_code=code, severity=severity, evidence={"rule_code": code, **evidence})


def no_update(view: ShipmentView, ctx: RuleContext) -> list[Finding]:
    threshold = ctx.num("no_update_days", 7)
    if not view.events:
        return [_finding(view, "SHP_NO_UPDATE", "medium", {"reference_no": view.reference_no, "reason": "no_tracking_events", "threshold_days": threshold})]
    dated = [event.event_time for event in view.events if event.event_time]
    if not dated:
        return []
    latest = max(dated)
    try:
        from datetime import datetime
        latest_date = datetime.fromisoformat(latest.replace("Z", "+00:00")).date()
        age_days = (ctx.today - latest_date).days
    except ValueError:
        return []
    if age_days < threshold:
        return []
    return [_finding(view, "SHP_NO_UPDATE", "medium", {"reference_no": view.reference_no, "last_event_at": latest, "age_days": age_days, "threshold_days": threshold})]


def eta_delay(view: ShipmentView, ctx: RuleContext) -> list[Finding]:
    if view.expected_arrival_date is None:
        return []
    if any(event.event_type.lower() in {"arrived", "arrival", "delivered"} for event in view.events):
        return []
    days_late = (ctx.today - view.expected_arrival_date).days
    medium_days = ctx.num("delay_days_medium", 1)
    high_days = ctx.num("delay_days_high", 5)
    if days_late < medium_days:
        return []
    severity = "high" if days_late >= high_days else "medium"
    return [_finding(view, "SHP_ETA_DELAY", severity, {"reference_no": view.reference_no, "expected_arrival_date": view.expected_arrival_date.isoformat(), "days_late": days_late, "threshold_days": high_days if severity == "high" else medium_days})]


def customs_hold(view: ShipmentView, _ctx: RuleContext) -> list[Finding]:
    holds = [event for event in view.events if event.event_type.lower().replace(" ", "_") in {"customs_hold", "customs_on_hold", "hold"}]
    if not holds:
        return []
    event = holds[-1]
    return [_finding(view, "SHP_CUSTOMS_HOLD", "high", {"reference_no": view.reference_no, "event_type": event.event_type, "location": event.location, "event_time": event.event_time})]


def missing_fields(view: ShipmentView, _ctx: RuleContext) -> list[Finding]:
    fields = {"consignee_name": view.consignee_name, "origin_port": view.origin_port, "destination_port": view.destination_port, "carrier": view.carrier, "currency": view.agreed_currency}
    missing = sorted(key for key, value in fields.items() if not str(value or "").strip())
    if not missing:
        return []
    return [_finding(view, "SHP_MISSING_FIELDS", "medium", {"reference_no": view.reference_no, "missing_fields": missing})]
