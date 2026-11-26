"""Shipment has an invoice but no packing list, or the reverse."""

from app.rules.types import Finding, RuleContext, ShipmentView


def check(view: ShipmentView, ctx: RuleContext) -> list[Finding]:
    if view.has_invoice == view.has_packing:
        return []
    missing = "packing_list" if view.has_invoice else "invoice"
    return [
        Finding(
            shipment_id=view.id,
            rule_code="MISSING_DOCUMENT",
            severity="medium",
            evidence={
                "rule_code": "MISSING_DOCUMENT",
                "reference_no": view.reference_no,
                "missing": missing,
                "has_invoice": view.has_invoice,
                "has_packing_list": view.has_packing,
            },
        )
    ]
