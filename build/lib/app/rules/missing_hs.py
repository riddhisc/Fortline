"""Line item has no HS code or a code that fails the configured pattern."""

import re

from app.rules.types import Finding, RuleContext, ShipmentView


def check(view: ShipmentView, ctx: RuleContext) -> list[Finding]:
    pattern = ctx.text("hs_code_pattern", r"^\d{4,8}$")
    compiled = re.compile(pattern)
    findings: list[Finding] = []
    for line in view.invoice_lines:
        code = (line.hs_code or "").strip()
        if code and compiled.match(code):
            continue
        findings.append(
            Finding(
                shipment_id=view.id,
                rule_code="MISSING_HS_CODE",
                severity="medium",
                evidence={
                    "rule_code": "MISSING_HS_CODE",
                    "line": line.description,
                    "hs_code": code,
                    "reference_no": view.reference_no,
                },
            )
        )
    return findings
