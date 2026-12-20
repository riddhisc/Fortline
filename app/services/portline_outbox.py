"""Transactional Outbox Service and Poll Repair for Portline."""

from __future__ import annotations

import logging
import random
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.db.session import get_session_factory
from app.models.entities import (
    IntegrationCursor,
    OutboxEvent,
    PortlineJob,
    RoadLegSnapshot,
    Shipment,
    ShipmentException,
    SyncRun,
    utcnow,
)
from app.services.portline_client import CircuitBreakerOpenError, PortlineClient
from app.services.portline_webhook import load_event_schema, process_inbound_portline_event

logger = logging.getLogger(__name__)

CONTRACT_SCHEMAS_DIR = (
    Path(__file__).resolve().parents[2] / "contracts" / "vendor" / "portline" / "schemas" / "events"
)

OUTBOUND_EVENT_SCHEMA_MAP = {
    "shipment.customs_cleared": "shipment_customs_cleared.json",
    "container.released": "container_released.json",
    "shipment.held": "shipment_held.json",
    "vessel.departed": "vessel_departed.json",
    "cutoff.at_risk": "cutoff_at_risk.json",
    "free_days.running_out": "free_days_running_out.json",
    "exception.opened": "exception_opened.json",
    "exception.resolved": "exception_resolved.json",
    "document.approved": "document_approved.json",
}


def enqueue_outbound_event(
    session: Session,
    job_ref: str,
    event_type: str,
    data: dict[str, Any],
    event_id: uuid.UUID | None = None,
) -> OutboxEvent:
    """Write an outbound event into the outbox in the SAME database transaction as business logic."""
    schema_name = OUTBOUND_EVENT_SCHEMA_MAP.get(event_type)
    if not schema_name:
        raise AppError(
            code="invalid_outbound_event_type",
            message=f"Unsupported outbound event type '{event_type}'",
            status=400,
        )

    # Validate data against schema required properties
    schema = load_event_schema(schema_name)
    for req_field in schema.get("required", []):
        if req_field not in data or data[req_field] is None:
            prop_spec = schema.get("properties", {}).get(req_field, {})
            prop_type = prop_spec.get("type")
            if isinstance(prop_type, list) and "null" in prop_type:
                continue
            raise AppError(
                code="missing_required_property",
                message=f"Missing required property '{req_field}' for outbound event '{event_type}'",
                status=422,
            )

    eid = event_id or uuid.uuid4()
    now_iso = datetime.now(UTC).isoformat()

    envelope = {
        "schema_version": "1",
        "event_id": str(eid),
        "job_ref": job_ref,
        "event_type": event_type,
        "occurred_at": now_iso,
        "source": "fortline",
        "data": data,
    }

    outbox_row = OutboxEvent(
        id=uuid.uuid4(),
        event_id=eid,
        job_ref=job_ref,
        event_type=event_type,
        payload=envelope,
        status="pending",
        attempts=0,
        next_retry_at=utcnow(),
        created_at=utcnow(),
    )
    session.add(outbox_row)
    return outbox_row


def emit_exception_event(
    session: Session,
    row: ShipmentException,
    kind: str,
    resolution: str = "",
) -> OutboxEvent | None:
    """Tell Portline when an exception opens or resolves on a shipment that is linked to a Portline job.

    Skipped when Portline is not configured or the shipment has no job_ref, so local runs and tests
    do not pile up undeliverable events. The event is written in the caller's transaction (outbox pattern).
    """
    if not get_settings().portline_api_key.strip():
        return None
    shipment = session.get(Shipment, row.shipment_id)
    job_ref = getattr(shipment, "job_ref", None)
    if not job_ref:
        return None
    if kind == "opened":
        return enqueue_outbound_event(session, job_ref, "exception.opened", {
            "exception_id": str(row.id),
            "severity": row.severity,
            "category": row.rule_code,
            "description": row.summary or row.title or row.rule_code,
        })
    return enqueue_outbound_event(session, job_ref, "exception.resolved", {
        "exception_id": str(row.id),
        "resolved_at": (row.resolved_at or utcnow()).isoformat(),
        "resolution": resolution or row.resolution_note or row.status,
    })


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def dispatch_outbox_events(
    session: Session,
    client: PortlineClient | None = None,
    limit: int = 50,
) -> int:
    """Dispatch pending outbox events with exponential backoff, jitter, and dead-letter queue."""
    client = client or PortlineClient()
    settings = get_settings()
    now = utcnow()

    # Query pending events that are ready to attempt
    query = (
        select(OutboxEvent)
        .where(
            OutboxEvent.status == "pending",
            or_(OutboxEvent.next_retry_at.is_(None), OutboxEvent.next_retry_at <= now),
        )
        .order_by(OutboxEvent.created_at.asc())
        .limit(limit)
        # Two dispatchers (worker plus manual replay, or overlapping deploys) never take the same row.
        .with_for_update(skip_locked=True)
    )
    events = session.scalars(query).all()
    if not events:
        return 0

    batch_id = str(uuid.uuid4())
    delivered_count = 0

    # Per-job ordering: while an older event for a job is waiting for a retry, newer ones wait behind it.
    selected = {ev.id for ev in events}
    held: dict[str, datetime] = {}
    waiting = session.execute(
        select(OutboxEvent.id, OutboxEvent.job_ref, OutboxEvent.created_at)
        .where(OutboxEvent.status == "pending", OutboxEvent.job_ref.in_({ev.job_ref for ev in events}))
    ).all()
    for row_id, job_ref, created in waiting:
        created = _aware(created)
        if row_id not in selected and (job_ref not in held or created < held[job_ref]):
            held[job_ref] = created
    blocked: set[str] = set()

    for ev in events:
        if ev.job_ref in blocked or (ev.job_ref in held and held[ev.job_ref] < _aware(ev.created_at)):
            continue
        started_at = utcnow()
        ev.attempts += 1
        try:
            client.post_event(ev.payload, idempotency_key=str(ev.event_id))
            ev.status = "delivered"
            ev.sent_at = utcnow()
            ev.last_error = None
            delivered_count += 1

            # Log to SyncRun
            session.add(
                SyncRun(
                    connector="portline_outbound",
                    batch_id=batch_id,
                    shipment_reference=ev.job_ref,
                    attempt_no=ev.attempts,
                    status="success",
                    http_status=200,
                    last_success_at=utcnow(),
                    started_at=started_at,
                )
            )

        except CircuitBreakerOpenError as exc:
            # Nothing was sent (Portline is asleep or down). Do not burn an attempt; retry once the breaker cools down.
            ev.attempts -= 1
            ev.last_error = str(exc)
            ev.next_retry_at = utcnow() + timedelta(seconds=client.circuit_breaker.recovery_timeout_seconds)
            break
        except Exception as exc:
            ev.last_error = str(exc)
            logger.warning(
                "Outbox dispatch failed for %s (%s, attempt %d): %s",
                ev.event_id,
                ev.event_type,
                ev.attempts,
                exc,
            )

            # Attempts are the only dead-letter limit. An age limit would dead-letter an event that
            # merely waited out a partner outage. With the 5 minute cap, 20 attempts span about an hour.
            if ev.attempts >= settings.outbox_max_attempts:
                ev.status = "dead_letter"
                logger.error("Outbox event %s dead-lettered after %d attempts", ev.event_id, ev.attempts)
            else:
                backoff = min(300.0, (2 ** ev.attempts) * 0.5) + random.uniform(0.01, 0.1)
                ev.next_retry_at = utcnow() + timedelta(seconds=backoff)
                blocked.add(ev.job_ref)

            session.add(
                SyncRun(
                    connector="portline_outbound",
                    batch_id=batch_id,
                    shipment_reference=ev.job_ref,
                    attempt_no=ev.attempts,
                    status="error",
                    error_message=str(exc)[:500],
                    started_at=started_at,
                )
            )

    session.commit()
    return delivered_count


def replay_outbox_event(
    session: Session,
    event_id: uuid.UUID,
    client: PortlineClient | None = None,
) -> OutboxEvent:
    """Manually replay a dead-lettered or failed outbox event."""
    ev = session.scalar(select(OutboxEvent).where(OutboxEvent.event_id == event_id))
    if not ev:
        raise AppError("outbox_event_not_found", f"Outbox event {event_id} not found", status=404)

    ev.status = "pending"
    ev.attempts = 0
    ev.next_retry_at = utcnow()
    session.commit()

    dispatch_outbox_events(session, client=client, limit=1)
    session.refresh(ev)
    return ev


def _job_created_envelope(item: dict[str, Any]) -> dict[str, Any]:
    """Build a job.created envelope from Portline's job record.

    Portline only sends job.created through its webhook outbox, never in a job's event list, so polling
    alone could never create a job in Fortline. The id is derived from job_ref so repeats are idempotent.
    """
    job_ref = item["job_ref"]
    return {
        "schema_version": "1",
        "event_id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"portline-job-created:{job_ref}")),
        "job_ref": job_ref,
        "event_type": "job.created",
        "occurred_at": str(item.get("created_at") or datetime.now(UTC).isoformat()),
        "source": "portline",
        "data": {
            "job_ref": job_ref,
            "customer_name": item.get("customer_name") or "CUSTOMER",
            "type": item.get("type") or "Export",
            "origin": item.get("origin") or "",
            "destination": item.get("destination") or "",
            "port": item.get("port") or "",
            "container_no": item.get("container_no"),
            "cargo": item.get("cargo") or "",
            "eta": item.get("eta"),
        },
    }


def ensure_job_known(session: Session, item: dict[str, Any]) -> bool:
    """Create the job in Fortline from a Portline job record if it is not known yet."""
    job_ref = item.get("job_ref")
    if not job_ref:
        return False
    if session.scalar(select(PortlineJob.id).where(PortlineJob.job_ref == job_ref)) is not None:
        return False
    envelope = _job_created_envelope(item)
    envelope["data"] = {**(envelope.get("data") or {}), "_channel": "poll"}
    process_inbound_portline_event(session, envelope)
    return True


def sync_job_from_portline(session: Session, job_ref: str, client: PortlineClient | None = None) -> bool:
    """Pull one job (and its events) from Portline on demand. Returns True if it now exists locally."""
    client = client or PortlineClient()
    try:
        item = client.get_job(job_ref)
    except (AppError, CircuitBreakerOpenError) as exc:
        if isinstance(exc, AppError) and (exc.details or {}).get("upstream_status") == 404:
            return False  # Portline answered: it does not know this job
        # Unreachable, rate limited or failing: say so rather than claiming the job does not exist.
        raise AppError("portline_unavailable", "Portline is unreachable or refusing requests. Try again shortly.",
                       status=503) from exc
    if not item or not item.get("job_ref"):
        return False
    ensure_job_known(session, item)
    _ingest_events(session, client, item["job_ref"])
    return True


def _repair_truck_assignment(session: Session, item: dict[str, Any]) -> bool:
    """Portline never lists truck.assigned in a job's events, so recover a missed one from the job record."""
    truck = item.get("truck_name") or item.get("truck_id")
    job_ref = item.get("job_ref")
    if not truck or not job_ref:
        return False
    snapshot = session.get(RoadLegSnapshot, job_ref)
    if snapshot is not None and snapshot.truck_reg_no:
        return False
    result = process_inbound_portline_event(session, {
        "schema_version": "1",
        "event_id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"portline-truck:{job_ref}:{truck}")),
        "job_ref": job_ref,
        "event_type": "truck.assigned",
        "occurred_at": str(item.get("updated_at") or datetime.now(UTC).isoformat()),
        "source": "portline",
        "data": {"job_ref": job_ref, "truck_name": item.get("truck_name") or "", "truck_id": item.get("truck_id") or "",
                 "_channel": "poll"},
    })
    return result.get("status") == "processed"


def _ingest_events(session: Session, client: PortlineClient, job_ref: str) -> int:
    ingested = 0
    for raw_event in client.get_job_events(job_ref) or []:
        payload = dict(raw_event) if "schema_version" in raw_event else {
            "schema_version": "1",
            # Portline's event list has no event_id; derive a stable one so each poll is idempotent.
            "event_id": str(raw_event.get("event_id") or uuid.uuid5(
                uuid.NAMESPACE_URL,
                f"portline-tracking:{raw_event.get('id') or raw_event.get('idempotency_key') or job_ref + str(raw_event.get('occurred_at')) + str(raw_event.get('type'))}",
            )),
            "job_ref": job_ref,
            "event_type": raw_event.get("type") or raw_event.get("event_type"),
            "occurred_at": raw_event.get("occurred_at") or raw_event.get("created_at") or datetime.now(UTC).isoformat(),
            "source": "portline",
            "data": raw_event.get("payload") or raw_event.get("data") or {},
        }
        # Mark the channel so the webhook copy of the same milestone is recognised as a duplicate.
        payload["data"] = {**(payload.get("data") or {}), "_channel": "poll"}
        res = process_inbound_portline_event(session, payload)
        if res.get("status") in ("processed", "flagged"):
            ingested += 1
    return ingested


# In-memory progress of the poll: only jobs changed since the last successful poll are re-read, and every
# FULL_RECONCILE_EVERY-th poll (or the first one after a restart) re-checks everything.
_POLL_STATE: dict[str, Any] = {"watermark": None, "polls": 0}
FULL_RECONCILE_EVERY = 30
POLL_OVERLAP = timedelta(minutes=2)
# Kept below Portline's default 120 requests/min per-API-key limit: each job costs one extra events call.
POLL_PAGE_LIMIT = 100
# Short, and renewed after every job and during every rate-limit wait (at most 65s apart). A poll killed
# by a restart or deploy frees the lease within 90s instead of blocking all polling for the old 10 minutes.
POLL_LEASE = timedelta(seconds=90)
CURSOR_NAME = "portline_jobs"


def poll_repair_portline_jobs(
    session: Session,
    client: PortlineClient | None = None,
    updated_since: datetime | None = None,
    full: bool = False,
) -> dict[str, Any]:
    """Poll Portline for jobs and ingest any missing events without duplicates."""
    client = client or PortlineClient()
    client.rate_limit_waits = 30  # a full reconcile is one request per job, so expect 429s

    def _renew_lease() -> None:
        # Separate connection: the poll's own transaction state must not be touched from inside the client.
        with get_session_factory()() as lease_session:
            lease_session.execute(update(IntegrationCursor).where(IntegrationCursor.name == CURSOR_NAME)
                                  .values(locked_until=datetime.now(UTC) + POLL_LEASE))
            lease_session.commit()

    client.heartbeat = _renew_lease
    started = datetime.now(UTC)

    # Preserve the small pure-call compatibility path; production workers always pass a session.
    if session is None:
        _POLL_STATE["polls"] += 1
        watermark = _POLL_STATE["watermark"]
        if updated_since is None and not full and watermark is not None and _POLL_STATE["polls"] % FULL_RECONCILE_EVERY != 0:
            updated_since = watermark - POLL_OVERLAP
        jobs_response = client.get_jobs(updated_since=updated_since, limit=POLL_PAGE_LIMIT)
        _POLL_STATE["watermark"] = started
        return {"jobs_inspected": len(jobs_response or []), "jobs_repaired": 0, "events_ingested": 0, "jobs_created": 0}

    if not _acquire_poll_lease(session, started):
        logger.info("portline poll skipped: another poll holds the lease")
        return {"jobs_inspected": 0, "jobs_repaired": 0, "events_ingested": 0, "jobs_created": 0, "skipped": "poll_in_progress"}
    try:
        stats = _poll_locked(session, client, updated_since, full, started)
    finally:
        session.rollback()  # discard any half-finished page; committed pages stay durable
        _release_poll_lease(session)
    return stats


def _acquire_poll_lease(session: Session, now: datetime) -> bool:
    """Atomic lease so a worker poll and a manual ``POST /poll-repair`` never interleave."""
    if session.get(IntegrationCursor, CURSOR_NAME) is None:
        try:
            with session.begin_nested():
                session.add(IntegrationCursor(name=CURSOR_NAME, updated_at=now))
        except IntegrityError:
            pass  # another process created it first
        session.commit()
    claimed = session.execute(
        update(IntegrationCursor)
        .where(IntegrationCursor.name == CURSOR_NAME,
               or_(IntegrationCursor.locked_until.is_(None), IntegrationCursor.locked_until < now))
        .values(locked_until=now + POLL_LEASE)
    ).rowcount
    session.commit()
    return claimed == 1


def _release_poll_lease(session: Session) -> None:
    session.execute(update(IntegrationCursor).where(IntegrationCursor.name == CURSOR_NAME).values(locked_until=None))
    session.commit()


def _is_invalid_cursor(exc: AppError) -> bool:
    """Only a definite partner rejection (HTTP 400/404/410/422) invalidates a stored cursor.

    Outages (5xx, timeouts, open circuit breaker) must NOT discard durable progress.
    """
    if isinstance(exc, CircuitBreakerOpenError):
        return False
    return (exc.details or {}).get("upstream_status") in {400, 404, 410, 422}


def _poll_locked(session: Session, client: PortlineClient, updated_since: datetime | None, full: bool, started: datetime) -> dict[str, Any]:
    repaired_jobs = ingested_events = created_jobs = jobs_inspected = 0
    truncated = False
    failed_jobs: list[str] = []
    cursor_row = session.get(IntegrationCursor, CURSOR_NAME)
    session.refresh(cursor_row)
    cursor_row.poll_count += 1
    resumed = bool(cursor_row.next_cursor) and not full
    if full:
        cursor_row.next_cursor = None
    if resumed:
        # Continue the ORIGINAL query: same updated_since, same start time (becomes the watermark).
        updated_since = cursor_row.query_since
        query_started = cursor_row.query_started_at or started
    else:
        if updated_since is None and not full and cursor_row.watermark is not None and cursor_row.poll_count % FULL_RECONCILE_EVERY != 0:
            updated_since = cursor_row.watermark - POLL_OVERLAP
        query_started = started
        cursor_row.query_since = updated_since
        cursor_row.query_started_at = started
        cursor_row.next_cursor = None

    next_cursor = cursor_row.next_cursor
    cursor_reset_attempted = False
    while True:
        kwargs = {"updated_since": updated_since, "limit": POLL_PAGE_LIMIT}
        if next_cursor:
            kwargs["cursor"] = next_cursor
        try:
            jobs_response = client.get_jobs(**kwargs)
        except AppError as exc:
            if next_cursor and not cursor_reset_attempted and _is_invalid_cursor(exc):
                # The partner explicitly rejected the cursor: restart the same bounded query.
                cursor_reset_attempted = True
                next_cursor = None
                cursor_row.next_cursor = None
                session.commit()
                continue
            # Outage / unknown error: keep the durable cursor so the next poll resumes here.
            session.commit()
            raise
        job_items = jobs_response if isinstance(jobs_response, list) else jobs_response.get("items", [])
        jobs_inspected += len(job_items)
        for item in job_items:
            job_ref = item.get("job_ref")
            if not job_ref:
                continue
            session.execute(update(IntegrationCursor).where(IntegrationCursor.name == CURSOR_NAME)
                            .values(locked_until=datetime.now(UTC) + POLL_LEASE))  # heartbeat
            session.commit()
            try:
                created = ensure_job_known(session, item)
                new_events = _ingest_events(session, client, job_ref)
                new_events += 1 if _repair_truck_assignment(session, item) else 0
            except CircuitBreakerOpenError:
                raise  # partner is down: stop here and resume from the durable cursor
            except Exception as exc:
                # One bad record must not block every job behind it. It is recorded, and because the
                # watermark is held back below it is re-read by the next poll.
                session.rollback()
                if (isinstance(exc, AppError) and exc.code == "portline_request_failed"
                        and (exc.details or {}).get("upstream_status") not in {400, 404, 409, 422}):
                    raise  # outage, auth or rate limit: every remaining job would fail the same way
                logger.warning("portline poll: job %s failed: %s", job_ref, exc)
                failed_jobs.append(job_ref)
                session.add(SyncRun(connector="portline_poll", batch_id=str(uuid.uuid4()), shipment_reference=job_ref,
                                    attempt_no=1, status="error", error_message=str(exc)[:500], started_at=utcnow()))
                session.commit()
                continue
            ingested_events += new_events
            created_jobs += 1 if created else 0
            if created or new_events:
                repaired_jobs += 1
        next_cursor = None if isinstance(jobs_response, list) else (jobs_response.get("next_cursor") or jobs_response.get("nextCursor"))
        if next_cursor:
            # The boundary becomes durable only after this entire page is processed.
            cursor_row.next_cursor = next_cursor
            cursor_row.locked_until = datetime.now(UTC) + POLL_LEASE
            session.commit()
            continue
        if isinstance(jobs_response, list) and len(job_items) >= POLL_PAGE_LIMIT:
            # A bare list of exactly `limit` items with no cursor may be truncated by the partner.
            # Advancing the watermark could permanently skip older changes, so keep it.
            truncated = True
            logger.warning("portline poll returned a full page without a cursor; watermark not advanced")
        cursor_row.next_cursor = None
        cursor_row.query_started_at = None
        cursor_row.query_since = None
        if not truncated and not failed_jobs:
            cursor_row.watermark = query_started
        session.commit()
        break
    stats = {"jobs_inspected": jobs_inspected, "jobs_repaired": repaired_jobs, "events_ingested": ingested_events, "jobs_created": created_jobs}
    if truncated:
        stats["truncated"] = True
    if failed_jobs:
        stats["jobs_failed"] = len(failed_jobs)
    return stats
