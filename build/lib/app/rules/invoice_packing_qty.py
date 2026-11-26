"""Invoice line quantities differ from packing list quantities beyond tolerance."""

from app.rules.types import Finding, RuleContext, ShipmentView


def _norm(value: str) -> str:
    return " ".join(value.lower().split())


def check(view: ShipmentView, ctx: RuleContext) -> list[Finding]:
    if not view.invoice_lines or not view.packing_lines:
        return []
    tolerance = ctx.num("qty_mismatch_tolerance_pct", 0)
    packing = {_norm(line.description): line for line in view.packing_lines}
    findings: list[Finding] = []
    for line in view.invoice_lines:
        match = packing.get(_norm(line.description))
        if match is None:
            continue
        base = abs(line.quantity) or 1
        diff_pct = abs(line.quantity - match.quantity) / base * 100
        if diff_pct > tolerance:
            findings.append(
                Finding(
                    shipment_id=view.id,
                    rule_code="INVOICE_PACKING_QTY_MISMATCH",
                    severity="high",
                    evidence={
                        "rule_code": "INVOICE_PACKING_QTY_MISMATCH",
                        "invoice_qty": line.quantity,
                        "packing_qty": match.quantity,
                        "difference_pct": round(diff_pct, 2),
                        "line": line.description,
                        "reference_no": view.reference_no,
                        "supplier": view.supplier_name,
                    },
                )
            )
    return findings
