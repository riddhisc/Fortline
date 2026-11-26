"""Fetch tracking from the carrier simulator with retries and backoff."""

import asyncio
import time
import uuid
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.entities import Shipment, SyncRun, TrackingEvent
from app.services.audit import write_audit
from app.services.carrier_sim import simulate_tracking


def latest_success(session: Session) -> datetime | None:
    row = session.scalar(
        select(SyncRun)
        .where(SyncRun.connector == "carrier_tracking", SyncRun.status == "success")
        .order_by(SyncRun.started_at.desc())
    )
    return row.started_at if row else None


def _store_events(session: Session, shipment: Shipment, payload: dict) -> None:
    for event in payload.get("events", []):
        event_type = event.get("event_type") or "update"
        location = event.get("location") or ""
        exists = session.scalar(
            select(TrackingEvent).where(
                TrackingEvent.shipment_id == shipment.id,
                TrackingEvent.event_type == event_type,
                TrackingEvent.location == location,
                TrackingEvent.source == "carrier_api",
            )
        )
        if exists:
            continue
        when = None
        if event.get("event_time"):
            when = datetime.fromisoformat(event["event_time"])
        session.add(
            TrackingEvent(
                shipment_id=shipment.id,
                event_type=event_type,
                location=location,
                event_time=when,
                source="carrier_api",
            )
        )


async def sync_references(
    session: Session,
    references: list[str],
    actor: str,
    mode: str = "flaky",
) -> dict:
    """Call the same simulator the public carrier route uses, with retry and backoff.

    The call stays in-process so a single API worker cannot deadlock on itself.
    The HTTP route is still there for a manual check of the flaky carrier API.
    """
    settings = get_settings()
    batch_id = str(uuid.uuid4())
    attempts = 0
    successes = 0
    for reference in references:
        shipment = session.scalar(select(Shipment).where(Shipment.reference_no == reference))
        for attempt in range(1, 4):
            started = time.perf_counter()
            status = "error"
            http_status = None
            error = ""
            try:
                payload = await asyncio.wait_for(
                    simulate_tracking(reference, mode),
                    timeout=settings.sync_timeout_seconds,
                )
                http_status = 200
                if shipment is None:
                    status = "error"
                    error = "shipment not found"
                else:
                    _store_events(session, shipment, payload)
                    status = "success"
            except TimeoutError:
                status = "timeout"
                http_status = 504
                error = "timeout"
            except HTTPException as exc:
                http_status = exc.status_code
                status = "timeout" if exc.status_code == 504 else "error"
                error = str(exc.detail)
            duration_ms = int((time.perf_counter() - started) * 1000)
            last_ok = latest_success(session)
            if status == "success":
                last_ok = datetime.now(UTC)
            session.add(
                SyncRun(
                    connector="carrier_tracking",
                    batch_id=batch_id,
                    shipment_reference=reference,
                    attempt_no=attempt,
                    retry_count=attempt - 1,
                    status=status,
                    http_status=http_status,
                    duration_ms=duration_ms,
                    error_message=error,
                    last_success_at=last_ok,
                )
            )
            session.flush()
            attempts += 1
            if status == "success":
                successes += 1
                break
            if attempt < 3:
                await asyncio.sleep(settings.sync_backoff_seconds * attempt)
    write_audit(
        session,
        actor=actor,
        event_type="integration.sync",
        entity_type="sync_run",
        entity_id=batch_id,
        payload={"references": references, "attempts": attempts, "successes": successes, "mode": mode},
    )
    return {"batch_id": batch_id, "attempts": attempts, "successes": successes, "references": references}


def health_snapshot(session: Session, limit: int = 40) -> dict:
    rows = list(session.scalars(select(SyncRun).order_by(SyncRun.started_at.desc()).limit(limit)).all())
    success_times = [
        row.started_at
        for row in session.scalars(select(SyncRun).where(SyncRun.status == "success")).all()
    ]
    last = max(success_times) if success_times else None
    return {
        "connector": "carrier_tracking",
        "last_success_at": last.isoformat() if last else None,
        "recent_attempts": len(rows),
        "recent_successes": sum(1 for row in rows if row.status == "success"),
        "recent_failures": sum(1 for row in rows if row.status != "success"),
        "runs": [
            {
                "id": str(row.id),
                "batch_id": row.batch_id,
                "shipment_reference": row.shipment_reference,
                "attempt_no": row.attempt_no,
                "retry_count": row.retry_count,
                "status": row.status,
                "http_status": row.http_status,
                "duration_ms": row.duration_ms,
                "error_message": row.error_message,
                "last_success_at": row.last_success_at.isoformat() if row.last_success_at else None,
                "started_at": row.started_at.isoformat(),
            }
            for row in rows
        ],
    }
