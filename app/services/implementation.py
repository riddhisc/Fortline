"""Column-mapping profiles and a one-page implementation report."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.entities import MappingProfile, ShipmentException
from app.services.audit import write_audit
from app.services.ingestion import ingest_csv, preview_csv
from app.services.scan import run_scan
from app.services.settings_store import list_settings


def save_profile(
    session: Session,
    *,
    name: str,
    entity_type: str,
    column_map: dict[str, str],
    customer_name: str,
    actor: str,
) -> MappingProfile:
    profile = MappingProfile(
        name=name,
        entity_type=entity_type,
        column_map=column_map,
        customer_name=customer_name,
    )
    session.add(profile)
    session.flush()
    write_audit(
        session,
        actor=actor,
        event_type="mapping_profile.saved",
        entity_type="mapping_profile",
        entity_id=str(profile.id),
        payload={"name": name, "entity_type": entity_type, "column_map": column_map},
    )
    return profile


def render_report(
    *,
    profile_name: str,
    customer_name: str,
    column_map: dict[str, str],
    ingest: dict,
    rules: list[tuple[str, str]],
    scan: dict,
    exception_counts: dict[str, int],
) -> str:
    mapped = "\n".join(f"| {header} | {field} |" for field, header in column_map.items()) or "| — | — |"
    rejected = ingest.get("rejected_rows") or []
    reject_lines = "\n".join(
        f"- Row {row['row_number']}: {row['message']}" for row in rejected[:20]
    ) or "- None"
    rule_lines = "\n".join(f"| {key} | {value} |" for key, value in rules)
    counts = "\n".join(f"- {code}: {count}" for code, count in sorted(exception_counts.items())) or "- None"
    return f"""# Implementation report: {customer_name or profile_name}

Profile: {profile_name}

## Mapped columns

| MARITERA field | Customer column |
| --- | --- |
{mapped}

## Validation

- Rows accepted: {ingest.get("row_count", 0)}
- Rows rejected: {ingest.get("error_count", 0)}
- Duplicate file: {ingest.get("already_imported", False)}

## Rejected rows

{reject_lines}

## Rules configured

| Setting | Value |
| --- | --- |
{rule_lines}

## Test result

Scan created {scan.get("created", 0)} exceptions, updated {scan.get("updated", 0)}, and left {scan.get("open_findings", 0)} open findings on the imported rows.

{counts}
"""


def run_implementation(
    session: Session,
    *,
    data: bytes,
    filename: str,
    profile: MappingProfile,
    actor: str,
) -> dict:
    preview = preview_csv(data, profile.entity_type)
    ingest = ingest_csv(
        session,
        data=data,
        filename=filename,
        entity_type=profile.entity_type,
        actor=actor,
        column_map=profile.column_map,
    )
    references = ingest.get("accepted_references") or []
    scan = {"created": 0, "updated": 0, "resolved": 0, "open_findings": 0}
    counts: dict[str, int] = {}
    if references and profile.entity_type == "shipments":
        from app.models.entities import Shipment

        ids = list(
            session.scalars(select(Shipment.id).where(Shipment.reference_no.in_(references))).all()
        )
        if len(ids) == 1:
            scan = run_scan(session, actor, shipment_id=ids[0])
        elif ids:
            scan = run_scan(session, actor)
            rows = session.execute(
                select(ShipmentException.rule_code, func.count())
                .where(ShipmentException.shipment_id.in_(ids), ShipmentException.status == "open")
                .group_by(ShipmentException.rule_code)
            ).all()
            counts = {code: int(count) for code, count in rows}
            scan = {**scan, "open_findings": sum(counts.values())}
    if not counts and references:
        from app.models.entities import Shipment

        ids = list(session.scalars(select(Shipment.id).where(Shipment.reference_no.in_(references))).all())
        if ids:
            rows = session.execute(
                select(ShipmentException.rule_code, func.count())
                .where(ShipmentException.shipment_id.in_(ids), ShipmentException.status == "open")
                .group_by(ShipmentException.rule_code)
            ).all()
            counts = {code: int(count) for code, count in rows}
    rules = [(row.key, row.value) for row in list_settings(session)]
    markdown = render_report(
        profile_name=profile.name,
        customer_name=profile.customer_name,
        column_map=profile.column_map,
        ingest=ingest,
        rules=rules,
        scan=scan,
        exception_counts=counts,
    )
    write_audit(
        session,
        actor=actor,
        event_type="implementation.report",
        entity_type="mapping_profile",
        entity_id=str(profile.id),
        payload={"accepted": ingest.get("row_count", 0), "rejected": ingest.get("error_count", 0)},
    )
    return {
        "profile_name": profile.name,
        "customer_name": profile.customer_name,
        "mapped_columns": [{"field": field, "customer_column": header} for field, header in profile.column_map.items()],
        "preview_headers": preview["headers"],
        "rows_accepted": ingest.get("row_count", 0),
        "rows_rejected": ingest.get("error_count", 0),
        "rejected_rows": ingest.get("rejected_rows", []),
        "rules": [{"key": key, "value": value} for key, value in rules],
        "test_result": {"scan": scan, "exceptions_by_rule": counts},
        "markdown": markdown,
    }
