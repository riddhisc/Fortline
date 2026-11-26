from app.rules import (
    currency_mismatch,
    duplicate_invoice,
    invoice_packing_qty,
    invoice_total,
    missing_document,
    missing_hs,
    shipment_canonical,
    weight_anomaly,
)
from app.rules.types import Finding, RuleContext, ShipmentView

RULES = [
    invoice_packing_qty,
    invoice_total,
    missing_hs,
    duplicate_invoice,
    shipment_canonical,
    missing_document,
    weight_anomaly,
    currency_mismatch,
]

RULE_CODES = [
    "INVOICE_PACKING_QTY_MISMATCH",
    "INVOICE_TOTAL_MISMATCH",
    "MISSING_HS_CODE",
    "DUPLICATE_INVOICE",
    "SHP_NO_UPDATE",
    "SHP_ETA_DELAY",
    "SHP_CUSTOMS_HOLD",
    "SHP_MISSING_FIELDS",
    "MISSING_DOCUMENT",
    "WEIGHT_ANOMALY",
    "CURRENCY_MISMATCH",
]


def evaluate(views: list[ShipmentView], settings: dict[str, str], today) -> list[Finding]:
    ctx = RuleContext(settings=settings, today=today, views=views)
    findings: list[Finding] = []
    for rule in RULES:
        for view in views:
            if rule is shipment_canonical:
                findings.extend(shipment_canonical.no_update(view, ctx))
                findings.extend(shipment_canonical.eta_delay(view, ctx))
                findings.extend(shipment_canonical.customs_hold(view, ctx))
                findings.extend(shipment_canonical.missing_fields(view, ctx))
            else:
                findings.extend(rule.check(view, ctx))
    return findings
