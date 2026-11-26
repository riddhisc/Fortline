"""Gross weight is below net weight, or far from the port median."""

from statistics import median

from app.rules.types import Finding, RuleContext, ShipmentView


def check(view: ShipmentView, ctx: RuleContext) -> list[Finding]:
    if view.gross_weight_kg is None or view.net_weight_kg is None:
        return []
    gross = float(view.gross_weight_kg)
    net = float(view.net_weight_kg)
    reason = None
    if gross < net:
        reason = "gross_below_net"
    else:
        peers = [
            float(other.gross_weight_kg)
            for other in ctx.views
            if other.destination_port == view.destination_port
            and other.gross_weight_kg is not None
            and other.id != view.id
        ]
        if len(peers) >= 5:
            norm = median(peers)
            threshold = ctx.num("weight_anomaly_pct", 15) / 100
            if norm and abs(gross - norm) / norm > threshold and gross < norm:
                reason = "below_port_norm"
    if reason is None:
        return []
    return [
        Finding(
            shipment_id=view.id,
            rule_code="WEIGHT_ANOMALY",
            severity="low",
            evidence={
                "rule_code": "WEIGHT_ANOMALY",
                "reference_no": view.reference_no,
                "gross_weight_kg": gross,
                "net_weight_kg": net,
                "reason": reason,
            },
        )
    ]
