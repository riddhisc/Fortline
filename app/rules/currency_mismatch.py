"""Invoice currency differs from the shipment's agreed currency."""

from app.rules.types import Finding, RuleContext, ShipmentView


def check(view: ShipmentView, ctx: RuleContext) -> list[Finding]:
    if not view.invoice_currency or not view.agreed_currency:
        return []
    if view.invoice_currency.strip().upper() == view.agreed_currency.strip().upper():
        return []
    return [
        Finding(
            shipment_id=view.id,
            rule_code="CURRENCY_MISMATCH",
            severity="low",
            evidence={
                "rule_code": "CURRENCY_MISMATCH",
                "reference_no": view.reference_no,
                "invoice_currency": view.invoice_currency,
                "agreed_currency": view.agreed_currency,
                "invoice_no": view.invoice_no,
            },
        )
    ]
