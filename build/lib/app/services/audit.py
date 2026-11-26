from sqlalchemy.orm import Session

from app.models.entities import AuditLog


def write_audit(
    session: Session,
    *,
    actor: str,
    event_type: str,
    entity_type: str,
    entity_id: str,
    payload: dict,
) -> AuditLog:
    row = AuditLog(
        actor=actor,
        event_type=event_type,
        entity_type=entity_type,
        entity_id=str(entity_id),
        payload=payload,
    )
    session.add(row)
    session.flush()
    return row
