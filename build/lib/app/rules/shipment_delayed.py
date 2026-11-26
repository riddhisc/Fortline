"""No arrival event and the expected date is past the configured delay threshold."""

from app.rules.types import Finding, RuleContext, ShipmentView

ARRIVED = {"arrived", "arrival", "delivered"}


def check(view: ShipmentView, ctx: RuleContext) -> list[Finding]:
    if view.expected_arrival_date is None:
        return []
    if any(event.event_type.lower() in ARRIVED for event in view.events):
        return []
    days_late = (ctx.today - view.expected_arrival_date).days
    medium_days = ctx.num("delay_days_medium", 1)
    high_days = ctx.num("delay_days_high", 5)
    if days_late < medium_days:
        return []
    severity = "high" if days_late >= high_days else "medium"
    return [
        Finding(
            shipment_id=view.id,
            rule_code="SHIPMENT_DELAYED",
            severity=severity,
            evidence={
                "rule_code": "SHIPMENT_DELAYED",
                "reference_no": view.reference_no,
                "destination_port": view.destination_port,
                "carrier": view.carrier,
                "supplier": view.supplier_name,
                "expected_arrival_date": view.expected_arrival_date.isoformat(),
                "days_late": days_late,
                "has_arrival_event": False,
            },
        )
    ]
