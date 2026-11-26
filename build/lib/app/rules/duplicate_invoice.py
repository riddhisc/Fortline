"""Same supplier and invoice number, or the same invoice content hash, appears twice."""

from app.rules.types import Finding, RuleContext, ShipmentView


def check(view: ShipmentView, ctx: RuleContext) -> list[Finding]:
    if not view.invoice_no:
        return []
    key = (view.supplier_name.strip().lower(), view.invoice_no.strip().lower())
    sha = view.invoice_sha256.strip()
    twins = []
    for other in ctx.views:
        if other.id == view.id or not other.invoice_no:
            continue
        other_key = (other.supplier_name.strip().lower(), other.invoice_no.strip().lower())
        same_sha = bool(sha) and sha == other.invoice_sha256.strip()
        if other_key == key or same_sha:
            twins.append(other.reference_no)
    if not twins:
        return []
    return [
        Finding(
            shipment_id=view.id,
            rule_code="DUPLICATE_INVOICE",
            severity="medium",
            evidence={
                "rule_code": "DUPLICATE_INVOICE",
                "invoice_no": view.invoice_no,
                "supplier": view.supplier_name,
                "also_on": twins,
                "reference_no": view.reference_no,
            },
        )
    ]
