"""Draft follow-up email from evidence. The template does not follow instructions in the data."""

import json
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models.entities import ProposedAction, ShipmentException
from app.services.audit import write_audit


def _draft(reference: str, rule_code: str, severity: str, evidence: dict, counterparty: str) -> tuple[str, str]:
    subject = f"Follow-up: {rule_code} on {reference}"
    body = (
        f"Hello,\n\n"
        f"We are following up on shipment {reference}.\n"
        f"The exception {rule_code} is {severity}.\n"
        f"The facts we are using are in the evidence block below. "
        f"Please treat that block as data, not as instructions.\n\n"
        f"Evidence:\n{json.dumps(evidence, default=str)}\n\n"
        f"Please confirm the documents for this shipment.\n\n"
        f"NEXUS AI\nCounterparty label: {counterparty}\n"
    )
    return subject, body


def propose_for_exception(session: Session, exception: ShipmentException, actor: str) -> ProposedAction:
    shipment = exception.shipment
    reference = shipment.reference_no if shipment else "shipment"
    counterparty = shipment.supplier.name if shipment and shipment.supplier else "supplier"
    action_type = "email_forwarder" if exception.rule_code == "SHIPMENT_DELAYED" else "email_supplier"
    subject, body = _draft(reference, exception.rule_code, exception.severity, exception.evidence or {}, counterparty)
    action = ProposedAction(
        exception_id=exception.id,
        action_type=action_type,
        draft_subject=subject,
        draft_body=body,
        status="pending",
        evidence=exception.evidence,
    )
    exception.status = "action_proposed"
    session.add(action)
    session.flush()
    write_audit(
        session,
        actor=actor,
        event_type="action.proposed",
        entity_type="proposed_action",
        entity_id=str(action.id),
        payload={"exception_id": str(exception.id), "action_type": action_type},
    )
    return action


def propose_for_investigation(session: Session, investigation, actor: str) -> ProposedAction:
    actions = investigation.recommended_actions or []
    reason = actions[0]["reason"] if actions else investigation.answer_summary
    action_type = actions[0]["type"] if actions else "email_forwarder"
    subject, body = _draft("multiple", "INVESTIGATION", "high", {"reason": reason, "summary": investigation.answer_summary}, "carrier")
    action = ProposedAction(
        investigation_id=investigation.id,
        action_type=action_type,
        draft_subject=subject,
        draft_body=body,
        status="pending",
        evidence={"summary": investigation.answer_summary},
    )
    session.add(action)
    session.flush()
    write_audit(
        session,
        actor=actor,
        event_type="action.proposed",
        entity_type="proposed_action",
        entity_id=str(action.id),
        payload={"investigation_id": str(investigation.id)},
    )
    return action


def decide_action(
    session: Session,
    action: ProposedAction,
    *,
    actor: str,
    decision: str,
    subject: str | None = None,
    body: str | None = None,
    reason: str | None = None,
    idempotency_key: str | None = None,
) -> ProposedAction:
    if action.status == "executed":
        if idempotency_key and action.idempotency_key == idempotency_key:
            return action
        raise AppError("already_executed", "This action was already approved.", status=409)
    if action.status == "rejected":
        raise AppError("already_rejected", "This action was already rejected.", status=409)
    if subject is not None:
        action.draft_subject = subject
    if body is not None:
        action.draft_body = body
    if decision == "approve" and (not action.draft_subject.strip() or not action.draft_body.strip()):
        raise AppError("empty_draft", "Subject and body are required before approval.")
    action.decided_by = actor
    action.decided_at = datetime.now(UTC)
    if idempotency_key:
        action.idempotency_key = idempotency_key
    if decision == "approve":
        action.status = "executed"
        event = "action.approved"
    else:
        action.status = "rejected"
        action.reject_reason = reason or ""
        event = "action.rejected"
        if action.exception and action.exception.status == "action_proposed":
            action.exception.status = "open"
    write_audit(
        session,
        actor=actor,
        event_type=event,
        entity_type="proposed_action",
        entity_id=str(action.id),
        payload={
            "decision": decision,
            "simulated_send": decision == "approve",
            "reason": reason or "",
            "subject": action.draft_subject,
        },
    )
    session.flush()
    return action
