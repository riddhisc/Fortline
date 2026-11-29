from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models.entities import RuleConfig, RuleSetting
from app.services.audit import write_audit

DEFAULT_RULE_SETTINGS: dict[str, tuple[str, str]] = {
    "delay_days_medium": ("1", "Days past expected arrival before a delay is flagged."),
    "delay_days_high": ("5", "Days past expected arrival before a delay is high severity."),
    "invoice_total_tolerance_pct": (
        "1.0",
        "Allowed percent gap between the sum of line totals and the invoice total.",
    ),
    "qty_mismatch_tolerance_pct": (
        "0",
        "Allowed percent gap between invoice quantity and packing quantity.",
    ),
    "weight_anomaly_pct": ("15", "How far below the port median gross weight counts as an anomaly."),
    "hs_code_pattern": (r"^\d{4,8}$", "HS code format. Empty or non-matching codes are flagged."),
}

DEFAULT_RULE_CONFIGS: dict[str, tuple[str, str, dict]] = {
    "SHP_NO_UPDATE": ("medium", "Shipment has no recent tracking update.", {"no_update_days": 7}),
    "SHP_ETA_DELAY": ("medium", "Shipment is past ETA without arrival.", {"delay_days_medium": 1, "delay_days_high": 5}),
    "SHP_CUSTOMS_HOLD": ("high", "Shipment has a customs hold event.", {}),
    "SHP_MISSING_FIELDS": ("medium", "Shipment is missing required operational fields.", {}),
    "cutoff_risk": ("high", "Road ETA reaches the port too close to the gate cut-off.", {"cutoff_buffer_hours": 4}),
    "road_delay_vessel_impact": ("high", "A delayed road leg threatens an imminent vessel sailing.", {"vessel_impact_hours": 12}),
    "free_days_pickup_gap": ("high", "Import free days are ending without a Portline pickup.", {"free_days_warning_days": 2}),
    "hold_blocks_dispatch": ("high", "A customs hold conflicts with an assigned or moving truck.", {}),
    "weight_mismatch_cross_doc": ("medium", "Portline lorry weight differs from Fortline documents.", {"weight_tolerance_pct": 5}),
    "container_mismatch": ("high", "The gated container differs from the booking container.", {}),
    "handoff_stalled": ("medium", "A planned road-to-port handoff has not arrived.", {"handoff_grace_hours": 4}),
    "pod_missing": ("low", "Delivery completed without a proof of delivery.", {"pod_missing_days": 1}),
}

NUMERIC_KEYS = {
    "delay_days_medium",
    "delay_days_high",
    "invoice_total_tolerance_pct",
    "qty_mismatch_tolerance_pct",
    "weight_anomaly_pct",
}


def ensure_rule_settings(session: Session) -> None:
    existing = set(session.scalars(select(RuleSetting.key)))
    for key, (value, description) in DEFAULT_RULE_SETTINGS.items():
        if key not in existing:
            session.add(RuleSetting(key=key, value=value, description=description, updated_by="system"))
    session.flush()


def ensure_rule_configs(session: Session) -> None:
    existing = set(session.scalars(select(RuleConfig.rule_code)))
    for code, (severity, _description, params) in DEFAULT_RULE_CONFIGS.items():
        if code not in existing:
            session.add(RuleConfig(rule_code=code, enabled=True, severity=severity, params=params))
    session.flush()


def rule_config_map(session: Session) -> dict[str, str]:
    ensure_rule_configs(session)
    values: dict[str, str] = {}
    for row in session.scalars(select(RuleConfig).where(RuleConfig.enabled.is_(True))).all():
        for key, value in (row.params or {}).items():
            values[str(key)] = str(value)
    return values


def settings_map(session: Session) -> dict[str, str]:
    ensure_rule_settings(session)
    rows = session.scalars(select(RuleSetting)).all()
    return {row.key: row.value for row in rows}


def list_settings(session: Session) -> list[RuleSetting]:
    ensure_rule_settings(session)
    return list(session.scalars(select(RuleSetting).order_by(RuleSetting.key)))


def update_settings(session: Session, changes: dict[str, str], actor: str) -> list[RuleSetting]:
    ensure_rule_settings(session)
    rows = {row.key: row for row in session.scalars(select(RuleSetting))}
    applied: dict[str, dict[str, str]] = {}
    for key, value in changes.items():
        if key not in DEFAULT_RULE_SETTINGS:
            raise AppError("unknown_setting", f"Unknown rule setting '{key}'.", details={"key": key})
        text = str(value).strip()
        if key in NUMERIC_KEYS:
            try:
                if float(text) < 0:
                    raise ValueError
            except ValueError as exc:
                raise AppError("invalid_setting", f"{key} must be a non-negative number.") from exc
        row = rows[key]
        if row.value == text:
            continue
        applied[key] = {"old": row.value, "new": text}
        row.value = text
        row.updated_by = actor
    if applied:
        write_audit(
            session,
            actor=actor,
            event_type="rule_settings.updated",
            entity_type="rule_settings",
            entity_id="rule_settings",
            payload={"changes": applied},
        )
    session.flush()
    return list_settings(session)
