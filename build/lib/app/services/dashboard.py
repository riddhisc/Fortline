"""Dashboard KPI aggregation and rule-impact preview."""

from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.investigation.tools.registry import delays_by_port
from app.models.entities import AuditLog, Shipment, ShipmentException, SyncRun
from app.rules.engine import evaluate
from app.services.scan import load_shipments, to_view
from app.services.settings_store import settings_map


def dashboard_summary(session: Session) -> dict:
    open_rows = list(
        session.scalars(select(ShipmentException).where(ShipmentException.status == "open")).all()
    )
    by_rule: dict[str, int] = {}
    by_severity = {"high": 0, "medium": 0, "low": 0}
    for row in open_rows:
        by_rule[row.rule_code] = by_rule.get(row.rule_code, 0) + 1
        if row.severity in by_severity:
            by_severity[row.severity] += 1

    today = date.today()
    delay_rows = delays_by_port(
        session,
        {"date_from": today - timedelta(days=30), "date_to": today},
        today,
    )
    recent = session.scalars(select(AuditLog).order_by(AuditLog.timestamp.desc()).limit(8)).all()
    sync_fails = (
        session.scalar(select(func.count()).select_from(SyncRun).where(SyncRun.status != "success")) or 0
    )
    shipment_count = session.scalar(select(func.count()).select_from(Shipment)) or 0
    return {
        "kpis": {
            "open_exceptions": len(open_rows),
            "high_severity": by_severity["high"],
            "shipments": int(shipment_count),
            "sync_failures": int(sync_fails),
        },
        "exceptions_by_rule": [
            {"rule_code": code, "count": count}
            for code, count in sorted(by_rule.items(), key=lambda item: item[1], reverse=True)
        ],
        "delays_by_port": delay_rows[:8],
        "recent_activity": [
            {
                "event_type": row.event_type,
                "actor": row.actor,
                "timestamp": row.timestamp.isoformat(),
            }
            for row in recent
        ],
    }


def impact_preview(session: Session, proposed: dict[str, str]) -> dict:
    """Compare open findings under current vs proposed thresholds without writing rows."""
    current = settings_map(session)
    merged = {**current, **{str(key): str(value) for key, value in proposed.items()}}
    views = [to_view(shipment) for shipment in load_shipments(session)]
    today = date.today()

    def counts(settings: dict[str, str]) -> dict[str, int]:
        findings = evaluate(views, settings, today)
        bucket: dict[str, int] = {}
        for finding in findings:
            bucket[finding.rule_code] = bucket.get(finding.rule_code, 0) + 1
        return bucket

    before = counts(current)
    after = counts(merged)
    codes = sorted(set(before) | set(after))
    delta = []
    for code in codes:
        old = before.get(code, 0)
        new = after.get(code, 0)
        if old != new:
            delta.append({"rule_code": code, "before": old, "after": new, "delta": new - old})
    return {
        "before_total": sum(before.values()),
        "after_total": sum(after.values()),
        "delta_total": sum(after.values()) - sum(before.values()),
        "changes": delta,
        "proposed": merged,
    }
