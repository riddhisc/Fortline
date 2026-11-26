"""Sum of line totals differs from the invoice total beyond tolerance."""

from app.rules.types import Finding, RuleContext, ShipmentView


def check(view: ShipmentView, ctx: RuleContext) -> list[Finding]:
    if view.invoice_total is None or not view.invoice_lines:
        return []
    line_sum = round(sum(line.line_total for line in view.invoice_lines), 2)
    tolerance = ctx.num("invoice_total_tolerance_pct", 1.0)
    base = abs(view.invoice_total) or 1
    diff_pct = abs(line_sum - float(view.invoice_total)) / base * 100
    if diff_pct <= tolerance:
        return []
    return [
        Finding(
            shipment_id=view.id,
            rule_code="INVOICE_TOTAL_MISMATCH",
            severity="high",
            evidence={
                "rule_code": "INVOICE_TOTAL_MISMATCH",
                "line_sum": line_sum,
                "invoice_total": float(view.invoice_total),
                "difference_pct": round(diff_pct, 2),
                "reference_no": view.reference_no,
                "invoice_no": view.invoice_no,
            },
        )
    ]
