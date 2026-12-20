"""Webhook endpoints for Portline integration events."""

from __future__ import annotations

import hmac
import json
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Request, status
from sqlalchemy.orm import Session

from app.core.access import can_see_shipment, is_scoped, visible_job_refs
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.security import current_user, require_roles
from app.db.session import get_db
from app.services.portline_webhook import (
    process_inbound_portline_event,
    validate_event_payload,
    validate_idempotency_key,
    verify_hmac_signature,
)

router = APIRouter(tags=["Portline Integrations"])


@router.get("/api/jobs/{job_ref}/journey", summary="Return the combined road and ocean journey")
@router.get("/api/v1/jobs/{job_ref}/journey", include_in_schema=False)
def job_journey(job_ref: str, session: Session = Depends(get_db), user=Depends(current_user)) -> dict:
    from sqlalchemy import select

    from app.models.entities import Shipment
    from app.services.journey import get_job_journey
    from app.services.portline_outbox import sync_job_from_portline

    if is_scoped(user):
        shipment = session.scalar(select(Shipment).where(Shipment.job_ref == job_ref))
        if not can_see_shipment(user, shipment):
            raise AppError("job_not_found", f"Job {job_ref} was not found in MARITERA.", status=404)
    try:
        return get_job_journey(session, job_ref)
    except AppError as exc:
        if exc.code != "job_not_found":
            raise
        # Not synced yet (webhook missed, or Fortline was asleep): pull it from Portline on demand.
        if sync_job_from_portline(session, job_ref):
            return get_job_journey(session, job_ref)
        raise AppError("job_not_found", f"Job {job_ref} does not exist in Portline.", status=404) from exc


@router.get("/api/integrations/portline/jobs", summary="List known Portline job references for lookup")
@router.get("/api/v1/integrations/portline/jobs", include_in_schema=False)
def known_portline_jobs(session: Session = Depends(get_db), user=Depends(current_user)) -> list[dict]:
    from sqlalchemy import select

    from app.models.entities import PortlineJob, Shipment

    query = select(PortlineJob).order_by(PortlineJob.job_ref)
    if is_scoped(user):
        query = query.where(PortlineJob.job_ref.in_(visible_job_refs(user)))
    jobs = session.scalars(query).all()
    refs = [job.job_ref for job in jobs]
    containers = {
        row.job_ref: row.container_no
        for row in session.scalars(select(Shipment).where(Shipment.job_ref.in_(refs))).all()
        if row.container_no
    }
    return [{"job_ref": job.job_ref, "container_no": containers.get(job.job_ref)} for job in jobs]


@router.get("/api/integrations/portline/status", summary="Check Portline health and sync status")
@router.get("/api/v1/integrations/portline/status", include_in_schema=False)
def portline_status(session: Session = Depends(get_db), _user=Depends(current_user)) -> dict:
    from sqlalchemy import func, select

    from app.models.entities import OutboxEvent
    from app.services.portline_client import PortlineClient

    client = PortlineClient()
    try:
        health = client.get_health()
        contract = client.get_contract_version()
        reachable = True
        error = None
    except Exception as exc:
        health = None
        contract = None
        reachable = False
        error = str(exc)
    counts = dict(session.execute(select(OutboxEvent.status, func.count()).group_by(OutboxEvent.status)).all())
    last_sync = session.scalar(select(func.max(OutboxEvent.sent_at)))
    return {
        "reachable": reachable, "health": health, "contract_version": contract,
        "base_url": get_settings().portline_base_url,
        "last_sync_at": last_sync.isoformat() if last_sync else None,
        "key_configured": bool(get_settings().portline_api_key.strip()),
        "outbox_counts": counts, "dead_letter_count": int(counts.get("dead_letter", 0)),
        "circuit_breaker": client.circuit_breaker.state.value, "error": error,
    }


@router.post("/api/integrations/portline/scenarios/{scenario}")
@router.post("/api/v1/integrations/portline/scenarios/{scenario}", include_in_schema=False)
def run_portline_scenario(scenario: str, _user=Depends(require_roles("admin"))) -> dict:
    """Create a demo job through Portline's public API; no local fixture is inserted."""
    import uuid
    from datetime import UTC, datetime, timedelta

    from app.services.portline_client import PortlineClient

    if scenario not in {"happy-export", "late-truck", "import-pickup", "customs-hold"}:
        raise AppError("invalid_scenario", "Unsupported Portline scenario.", status=422)
    now = datetime.now(UTC)
    client = PortlineClient()
    job = client.request("POST", "/api/jobs", json_data={
        "customer_name": "MARITERA Demo", "type": "Import" if scenario in {"import-pickup", "customs-hold"} else "Export",
        "origin": "Nhava Sheva", "destination": "Nashik", "port": "JNPT", "cargo": "Scenario cargo",
        "container_no": f"FRTN{uuid.uuid4().hex[:7].upper()}", "eta": (now + timedelta(hours=8)).isoformat(),
    }, idempotency_key=str(uuid.uuid4()))
    job_ref = job.get("job_ref")
    if scenario == "import-pickup":
        client.post_event({"schema_version": "1", "event_id": str(uuid.uuid4()), "job_ref": job_ref, "event_type": "shipment.customs_cleared", "occurred_at": now.isoformat(), "source": "fortline", "data": {"job_ref": job_ref, "cleared_at": now.isoformat()}})
    else:
        trucks = client.request("GET", "/api/trucks/available")
        if trucks:
            client.request("POST", f"/api/jobs/{job_ref}/assign-truck", json_data={"truck_id": trucks[0]["id"]}, idempotency_key=str(uuid.uuid4()))
        event_type = "road_leg.delayed" if scenario == "late-truck" else "truck.assigned"
        client.request("POST", f"/api/jobs/{job_ref}/events", json_data={"type": event_type, "event_type": event_type, "occurred_at": now.isoformat(), "source": "driver", "payload": {"scenario": scenario}}, idempotency_key=str(uuid.uuid4()))
        if scenario == "customs-hold":
            client.post_event({"schema_version": "1", "event_id": str(uuid.uuid4()), "job_ref": job_ref, "event_type": "shipment.held", "occurred_at": now.isoformat(), "source": "fortline", "data": {"job_ref": job_ref, "reason": "customs hold"}})
    return {"scenario": scenario, "job_ref": job_ref, "created_through": "portline_public_api", "advanced": True}


@router.post(
    "/api/integrations/portline/events",
    status_code=status.HTTP_200_OK,
    summary="Portline inbound webhook event receiver",
)
@router.post(
    "/api/v1/integrations/portline/events",
    status_code=status.HTTP_200_OK,
    include_in_schema=False,
)
async def receive_portline_event(
    request: Request,
    session: Session = Depends(get_db),
    x_api_key: Annotated[str | None, Header(alias="X-Api-Key")] = None,
    x_signature: Annotated[str | None, Header(alias="X-Signature")] = None,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> dict:
    """Accept, cryptographically verify, validate and ingest Portline events."""
    settings = get_settings()

    # 1. API key verification - Fail closed
    inbound_key = settings.portline_inbound_api_key.strip() if settings.portline_inbound_api_key else ""
    if not inbound_key:
        raise AppError(
            code="inbound_auth_unconfigured",
            message="Inbound Portline API key authentication is not configured",
            status=401,
        )
    if not x_api_key or not hmac.compare_digest(x_api_key.strip(), inbound_key):
        raise AppError(
            code="invalid_api_key",
            message="Invalid or missing X-Api-Key header",
            status=401,
        )

    # 2. Raw body extraction & HMAC verification
    raw_body = await request.body()
    raw_path = request.scope.get("raw_path") or request.url.path.encode()
    query = request.scope.get("query_string") or b""
    target = raw_path.decode() + (f"?{query.decode()}" if query else "")
    secrets_to_try = [settings.portline_to_fortline_secret]
    if settings.portline_to_fortline_secret_previous:
        secrets_to_try.append(settings.portline_to_fortline_secret_previous)
    for index, secret in enumerate(secrets_to_try):
        try:
            verify_hmac_signature(raw_body=raw_body, signature_header=x_signature, secret=secret,
                                  method=request.method, target=target, require_v2=settings.hmac_require_v2)
            break
        except AppError as exc:
            if exc.code != "invalid_signature" or index == len(secrets_to_try) - 1:
                raise

    # 3. JSON body parsing
    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except Exception as exc:
        raise AppError(
            code="invalid_json",
            message="Request body must be valid JSON",
            status=400,
        ) from exc

    if not isinstance(payload, dict):
        raise AppError(code="invalid_payload", message="Payload must be a JSON object", status=400)

    # 4. Idempotency Key matching check
    validate_idempotency_key(idempotency_key, payload.get("event_id", ""))

    # 5. Schema & Envelope validation
    validate_event_payload(payload, session=session)

    # 6. Process event idempotently & update state
    result = process_inbound_portline_event(session=session, payload=payload)
    return result


@router.get(
    "/api/integrations/portline/outbox",
    status_code=status.HTTP_200_OK,
    summary="List Portline outbound outbox events",
)
def list_outbox_events(
    session: Session = Depends(get_db),
    _user=Depends(require_roles("admin")),
    status_filter: str | None = None,
    limit: int = 50,
) -> list[dict]:
    from sqlalchemy import select

    from app.models.entities import OutboxEvent

    query = select(OutboxEvent).order_by(OutboxEvent.created_at.desc()).limit(limit)
    if status_filter:
        query = query.where(OutboxEvent.status == status_filter)

    events = session.scalars(query).all()
    return [
        {
            "id": str(ev.id),
            "event_id": str(ev.event_id),
            "job_ref": ev.job_ref,
            "event_type": ev.event_type,
            "status": ev.status,
            "attempts": ev.attempts,
            "last_error": ev.last_error,
            "created_at": ev.created_at.isoformat() if ev.created_at else None,
            "sent_at": ev.sent_at.isoformat() if ev.sent_at else None,
            "next_retry_at": ev.next_retry_at.isoformat() if ev.next_retry_at else None,
        }
        for ev in events
    ]


@router.post(
    "/api/integrations/portline/outbox/{event_id}/replay",
    status_code=status.HTTP_200_OK,
    summary="Replay a specific outbox event",
)
def replay_outbox(
    event_id: str,
    session: Session = Depends(get_db),
    _user=Depends(require_roles("admin")),
) -> dict:
    import uuid

    from app.services.portline_outbox import replay_outbox_event

    try:
        eid = uuid.UUID(event_id)
    except ValueError as exc:
        raise AppError("invalid_uuid", f"Invalid UUID: {event_id}", status=400) from exc

    ev = replay_outbox_event(session, event_id=eid)
    return {
        "status": ev.status,
        "event_id": str(ev.event_id),
        "attempts": ev.attempts,
        "last_error": ev.last_error,
    }


@router.post(
    "/api/integrations/portline/poll-repair",
    status_code=status.HTTP_200_OK,
    summary="Trigger scheduled poll repair against Portline API",
)
def trigger_poll_repair(
    session: Session = Depends(get_db),
    _user=Depends(require_roles("admin")),
) -> dict:
    from app.services.portline_outbox import poll_repair_portline_jobs

    result = poll_repair_portline_jobs(session, full=True)
    return result
