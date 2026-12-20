"""Portline inbound webhook validation, HMAC verification, and event processing."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import time
import uuid
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models.entities import InboundEvent, Leg, PortlineJob, RoadLegSnapshot, Shipment, utcnow

CONTRACT_SCHEMAS_DIR = (
    Path(__file__).resolve().parents[2] / "contracts" / "vendor" / "portline" / "schemas" / "events"
)

JOB_REF_PATTERN = re.compile(r"^JOB-\d{4}-\d{6}$")

EVENT_TYPE_SCHEMA_MAP = {
    "job.created": "job_created.json",
    "truck.assigned": "truck_assigned.json",
    "truck.departed_pickup": "truck_departed_pickup.json",
    "container.gated_in_port": "container_gated_in_port.json",
    "road_leg.delayed": "road_leg_delayed.json",
    "truck.arrived_consignee": "truck_arrived_consignee.json",
    "delivery.completed": "delivery_completed.json",
    "pod.uploaded": "pod_uploaded.json",
    "truck.compliance_issue": "truck_compliance_issue.json",
}

STATUS_RANK = {
    "created": 1,
    "truck_assigned": 2,
    "departed_pickup": 3,
    "in_transit": 3,
    "delayed": 3,
    "compliance_issue": 3,
    "gated_in_port": 5,
    "arrived_consignee": 5,
    "delivered": 6,
    "pod_uploaded": 7,
    "completed": 7,
}


def ensure_utc(dt: datetime | None) -> datetime | None:
    """Ensure datetime has UTC timezone (handles SQLite offset-naive return values)."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def parse_iso_datetime(value: str) -> datetime:
    """Parse ISO8601 string into timezone-aware UTC datetime."""
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return ensure_utc(dt)
    except Exception as exc:
        raise AppError(
            code="invalid_timestamp",
            message=f"Invalid ISO datetime string: '{value}'",
            status=422,
        ) from exc


@lru_cache(maxsize=32)
def load_event_schema(schema_name: str) -> dict:
    """Load and cache JSON schema by filename."""
    path = CONTRACT_SCHEMAS_DIR / schema_name
    if not path.exists():
        raise AppError(
            code="schema_not_found",
            message=f"Contract schema {schema_name} not found at {path}",
            status=500,
        )
    return json.loads(path.read_text(encoding="utf-8-sig"))


def verify_hmac_signature(
    raw_body: bytes,
    signature_header: str | None,
    secret: str,
    clock_skew_seconds: int = 300,
    method: str | None = None,
    target: str | None = None,
    require_v2: bool = False,
) -> None:
    """Verify mutual system HMAC signature: X-Signature: t=<unix>,v1=<hex>."""
    if not signature_header:
        raise AppError(
            code="missing_signature",
            message="Missing required X-Signature header",
            status=401,
        )

    parts = dict(kv.split("=", 1) for kv in signature_header.split(",") if "=" in kv)
    if "t" not in parts or ("v1" not in parts and "v2" not in parts):
        raise AppError(
            code="invalid_signature_format",
            message="X-Signature header must contain t=<timestamp> and v1=<signature>",
            status=401,
        )

    try:
        ts = int(parts["t"])
    except ValueError as exc:
        raise AppError(
            code="invalid_signature_timestamp",
            message="Timestamp in X-Signature must be integer unix seconds",
            status=401,
        ) from exc

    now = int(time.time())
    if abs(now - ts) > clock_skew_seconds:
        raise AppError(
            code="timestamp_expired",
            message=f"Signature timestamp {ts} is outside tolerance (+/- {clock_skew_seconds}s)",
            status=401,
        )

    if method is not None and target is not None and "v2" in parts:
        v2_msg = f"v2.{ts}.{method.upper()}.{target}.".encode() + raw_body
        expected_v2 = hmac.new(secret.encode("utf-8"), v2_msg, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected_v2, parts["v2"].lower()):
            raise AppError(code="invalid_signature", message="HMAC signature verification failed", status=401)
        return
    env_requires = os.environ.get("HMAC_REQUIRE_V2", "").strip().lower() in {"1", "true", "yes"}
    if require_v2 or env_requires or "v1" not in parts:
        raise AppError(
            code="signature_v2_required",
            message="Signature must bind the request method and path (v2)",
            status=401,
        )
    to_sign = f"{ts}.".encode() + raw_body
    expected_v1 = hmac.new(secret.encode("utf-8"), to_sign, hashlib.sha256).hexdigest()

    if not hmac.compare_digest(expected_v1, parts["v1"].lower()):
        raise AppError(
            code="invalid_signature",
            message="HMAC signature verification failed",
            status=401,
        )


def validate_idempotency_key(idempotency_key_header: str | None, event_id: str) -> None:
    """Verify that Idempotency-Key header matches body event_id if provided."""
    if idempotency_key_header and idempotency_key_header.strip() != event_id.strip():
        raise AppError(
            code="idempotency_key_mismatch",
            message=(
                f"Idempotency-Key header '{idempotency_key_header}' "
                f"does not match payload event_id '{event_id}'"
            ),
            status=400,
        )


def validate_event_payload(payload: dict, session: Session | None = None) -> None:
    """Validate envelope and event payload. Unknown extra fields are ignored."""
    if not isinstance(payload, dict):
        raise AppError("invalid_payload", "Payload must be a JSON object", status=400)

    # 1. Envelope validation
    required_envelope = [
        "schema_version",
        "event_id",
        "job_ref",
        "event_type",
        "occurred_at",
        "source",
        "data",
    ]
    for key in required_envelope:
        if key not in payload:
            raise AppError("missing_field", f"Missing required envelope field '{key}'", status=422)

    if payload["schema_version"] != "1":
        raise AppError("invalid_schema_version", "schema_version must be '1'", status=422)

    try:
        uuid.UUID(str(payload["event_id"]))
    except ValueError as exc:
        raise AppError("invalid_event_id", "event_id must be a valid UUID", status=422) from exc

    if not JOB_REF_PATTERN.match(payload["job_ref"]):
        raise AppError("invalid_job_ref", "job_ref must match JOB-YYYY-NNNNNN", status=422)

    parse_iso_datetime(payload["occurred_at"])

    if payload["source"] not in ("portline", "fortline"):
        raise AppError("invalid_source", "source must be 'portline' or 'fortline'", status=422)

    if not isinstance(payload["data"], dict):
        raise AppError("invalid_data", "data must be a JSON object", status=422)

    # 2. Event-specific schema validation
    event_type = payload["event_type"]
    schema_name = EVENT_TYPE_SCHEMA_MAP.get(event_type)
    if not schema_name:
        # Unknown event_type: stored and flagged downstream without crashing
        return

    schema = load_event_schema(schema_name)
    data = payload["data"]

    # If truck.departed_pickup was emitted by driver GPS ping without repeating container_no,
    # resolve it from the existing job or shipment record
    if event_type == "truck.departed_pickup" and "container_no" not in data:
        if session:
            job = session.scalar(select(PortlineJob).where(PortlineJob.job_ref == payload["job_ref"]))
            if job and job.legs and job.legs[0].details and job.legs[0].details.get("container_no"):
                data["container_no"] = job.legs[0].details.get("container_no")
            else:
                shipment = session.scalar(select(Shipment).where(Shipment.job_ref == payload["job_ref"]))
                if shipment and shipment.container_no:
                    data["container_no"] = shipment.container_no
        if "container_no" not in data and "location" in data:
            data["container_no"] = "PENDING_ATTACH"

    # Check required fields in data (unknown extra fields ignored per contract)
    for req_field in schema.get("required", []):
        if req_field not in data or data[req_field] is None:
            # Check if null is permitted in type
            prop_spec = schema.get("properties", {}).get(req_field, {})
            prop_type = prop_spec.get("type")
            if isinstance(prop_type, list) and "null" in prop_type:
                continue
            raise AppError(
                code="missing_required_property",
                message=f"Missing required property '{req_field}' for event '{event_type}'",
                status=422,
            )


# Milestones that happen once per job. Delays and compliance issues can legitimately repeat.
ONE_TIME_EVENTS = {
    "truck.departed_pickup", "container.gated_in_port", "truck.arrived_consignee",
    "delivery.completed", "pod.uploaded", "job.created", "truck.assigned",
}


def _cross_channel_twin(session: Session, job_ref: str, event_type: str, occurred_at: datetime, data: dict) -> InboundEvent | None:
    """Find the other channel's copy of this milestone.

    Portline gives the webhook and its job event list different ids for the same milestone, so the
    event_id check alone would record it twice. Only copies from the *other* channel are matched,
    and each can be matched once.
    """
    polled = data.get("_channel") == "poll"
    rows = session.scalars(
        select(InboundEvent).where(InboundEvent.job_ref == job_ref, InboundEvent.event_type == event_type)
    ).all()
    claimed = {str((r.payload or {}).get("duplicate_of")) for r in rows if r.status == "duplicate"}
    for row in rows:
        other = (row.payload or {}).get("data") or {}
        if row.status == "duplicate" or str(row.event_id) in claimed:
            continue
        if (other.get("_channel") == "poll") == polled:
            continue
        if event_type in ONE_TIME_EVENTS:
            return row
        text = data.get("reason") or data.get("description") or data.get("note")
        other_text = other.get("reason") or other.get("description") or other.get("note")
        if text and text == other_text:
            return row
        if abs((ensure_utc(row.occurred_at) - occurred_at).total_seconds()) <= 5:
            return row
    return None


def process_inbound_portline_event(session: Session, payload: dict) -> dict:
    """Store inbound event idempotently and advance logistics state machine.

    A uniqueness conflict is only reported as "already processed" when this event_id really is stored.
    Otherwise it was a race with a *different* event creating the same job, and processing is retried.
    """
    event_id = uuid.UUID(str(payload["event_id"]))
    for attempt in range(1, 4):
        try:
            return _apply_event(session, payload)
        except IntegrityError:
            session.rollback()
            if session.scalar(select(InboundEvent.id).where(InboundEvent.event_id == event_id)) is not None:
                return {"status": "already_processed", "event_id": str(event_id), "job_ref": payload["job_ref"],
                        "message": "Event has already been processed (idempotent)"}
            if attempt == 3:
                raise
    raise AssertionError("unreachable")


def _apply_event(session: Session, payload: dict) -> dict:
    event_id = uuid.UUID(str(payload["event_id"]))
    job_ref = payload["job_ref"]
    event_type = payload["event_type"]
    occurred_at = parse_iso_datetime(payload["occurred_at"])
    source = payload.get("source", "portline")
    data = payload.get("data", {})

    # Check deduplication
    existing = session.scalar(select(InboundEvent).where(InboundEvent.event_id == event_id))
    if existing:
        return {
            "status": "already_processed",
            "event_id": str(event_id),
            "job_ref": job_ref,
            "message": "Event has already been processed (idempotent)",
        }

    # Handle unknown event_type: store and flag, nothing crashes
    if event_type not in EVENT_TYPE_SCHEMA_MAP:
        inbound = InboundEvent(
            event_id=event_id,
            job_ref=job_ref,
            event_type=event_type,
            occurred_at=occurred_at,
            source=source,
            payload=payload,
            status="flagged",
            created_at=utcnow(),
        )
        session.add(inbound)
        session.commit()
        return {
            "status": "flagged",
            "event_id": str(event_id),
            "job_ref": job_ref,
            "event_type": event_type,
            "message": f"Unknown event type '{event_type}' stored and flagged",
        }

    twin = _cross_channel_twin(session, job_ref, event_type, occurred_at, data)
    if twin is not None:
        session.add(InboundEvent(
            event_id=event_id, job_ref=job_ref, event_type=event_type, occurred_at=occurred_at, source=source,
            payload={**payload, "duplicate_of": str(twin.event_id)}, status="duplicate", created_at=utcnow(),
        ))
        session.commit()
        return {"status": "already_processed", "event_id": str(event_id), "job_ref": job_ref,
                "message": "Same milestone already received on the other channel"}

    # Record into inbound_events table
    inbound = InboundEvent(
        event_id=event_id,
        job_ref=job_ref,
        event_type=event_type,
        occurred_at=occurred_at,
        source=source,
        payload=payload,
        status="processed",
        created_at=utcnow(),
    )
    session.add(inbound)

    # Locate PortlineJob, Leg, and RoadLegSnapshot
    job = session.scalar(select(PortlineJob).where(PortlineJob.job_ref == job_ref).with_for_update())
    road_leg = (
        session.scalar(
            select(Leg)
            .where(Leg.job_id == job.id, Leg.mode == "road")
            .order_by(Leg.seq)
        )
        if job
        else None
    )
    snapshot = session.scalar(select(RoadLegSnapshot).where(RoadLegSnapshot.job_ref == job_ref))

    # Out-of-order check: a late older event must never move a leg's status backwards
    is_older = False
    last_time = ensure_utc(snapshot.last_event_time) if snapshot else None
    if snapshot and last_time and occurred_at < last_time:
        is_older = True

    # 1. Job Creation / Attachment
    if event_type == "job.created":
        kind = str(data.get("type", "Export")).lower()
        if kind not in ("export", "import"):
            kind = "export"
        customer_id = str(data.get("customer_name") or "CUSTOMER")
        if not job:
            job = PortlineJob(
                job_ref=job_ref,
                customer_id=customer_id,
                kind=kind,
                status="created",
            )
            session.add(job)
            session.flush()

            road_leg = Leg(
                job_id=job.id,
                seq=1,
                mode="road",
                from_node=str(data.get("origin") or "ORIGIN"),
                to_node=str(data.get("port") or data.get("destination") or "PORT"),
                status="created",
                source_system="portline",
                details=data,
            )
            session.add(road_leg)
        else:
            job.customer_id = customer_id
            job.kind = kind
    elif not job:
        # Event arrived before job.created
        kind = "export"
        job = PortlineJob(
            job_ref=job_ref,
            customer_id="UNKNOWN",
            kind=kind,
            status="created",
        )
        session.add(job)
        session.flush()

        road_leg = Leg(
            job_id=job.id,
            seq=1,
            mode="road",
            from_node="ORIGIN",
            to_node="PORT",
            status="created",
            source_system="portline",
            details={},
        )
        session.add(road_leg)

    # 2. RoadLegSnapshot initialization
    if not snapshot:
        snapshot = RoadLegSnapshot(
            job_ref=job_ref,
            status="created",
            last_event_type=event_type,
            last_event_time=occurred_at,
            updated_at=utcnow(),
        )
        session.add(snapshot)

    # If event is chronological (not older), update last event metadata
    if not is_older:
        snapshot.last_event_type = event_type
        snapshot.last_event_time = occurred_at
        snapshot.updated_at = utcnow()

    current_rank = STATUS_RANK.get(snapshot.status or "created", 0)

    # 3. Handle specific event transitions
    if event_type == "truck.assigned":
        truck_name = (
            data.get("truck_name")
            or data.get("truck_id")
            or (data.get("truck", {}).get("reg_no") if isinstance(data.get("truck"), dict) else None)
        )
        driver_name = (
            data.get("driver_name")
            or (data.get("truck", {}).get("driver_name") if isinstance(data.get("truck"), dict) else None)
        )
        if truck_name:
            snapshot.truck_reg_no = str(truck_name)
        if driver_name:
            snapshot.driver_name = str(driver_name)

        if not is_older and current_rank < STATUS_RANK["truck_assigned"]:
            snapshot.status = "truck_assigned"

        if road_leg and not is_older:
            if road_leg.status in ("pending", "created"):
                road_leg.status = "in_progress"
            leg_details = dict(road_leg.details or {})
            leg_details.update({"truck_assigned": data})
            road_leg.details = leg_details

    elif event_type == "truck.departed_pickup":
        if not is_older and current_rank < STATUS_RANK["departed_pickup"]:
            snapshot.status = "departed_pickup"

        if road_leg and not is_older:
            if road_leg.status != "completed":
                road_leg.status = "in_transit"
            if not road_leg.actual_start:
                road_leg.actual_start = occurred_at
            leg_details = dict(road_leg.details or {})
            leg_details.update({"departed_pickup": data})
            road_leg.details = leg_details

    elif event_type == "road_leg.delayed":
        if data.get("revised_eta"):
            revised = parse_iso_datetime(str(data["revised_eta"]))
            if job and job.kind == "import":
                snapshot.eta_consignee = revised
            else:
                snapshot.eta_port = revised

        # Mark delayed only if not completed/delivered
        if not is_older and current_rank < STATUS_RANK["gated_in_port"]:
            snapshot.status = "delayed"

    elif event_type == "container.gated_in_port":
        if not is_older and current_rank < STATUS_RANK["gated_in_port"]:
            snapshot.status = "gated_in_port"

        if road_leg and not is_older:
            road_leg.status = "completed"
            if not road_leg.actual_end:
                road_leg.actual_end = occurred_at
            leg_details = dict(road_leg.details or {})
            leg_details.update({"gated_in": data})
            road_leg.details = leg_details

        # Link to ocean shipment if exists
        # The job reference is authoritative. Containers are reused, so match them only if unambiguous.
        container_no = data.get("container_no")
        shipment = session.scalar(select(Shipment).where(Shipment.job_ref == job_ref))
        if not shipment and container_no:
            matches = session.scalars(select(Shipment).where(
                Shipment.container_no == container_no, Shipment.job_ref.is_(None)).limit(2)).all()
            shipment = matches[0] if len(matches) == 1 else None

        if shipment:
            if container_no and not shipment.container_no:
                shipment.container_no = container_no
            if not shipment.job_ref:
                shipment.job_ref = job_ref

    elif event_type == "truck.arrived_consignee":
        if not is_older and current_rank < STATUS_RANK["arrived_consignee"]:
            snapshot.status = "arrived_consignee"

    elif event_type == "delivery.completed":
        if not is_older and current_rank < STATUS_RANK["delivered"]:
            snapshot.status = "delivered"

        if road_leg and not is_older:
            road_leg.status = "completed"
            if not road_leg.actual_end:
                road_leg.actual_end = occurred_at

    elif event_type == "pod.uploaded":
        if road_leg:
            leg_details = dict(road_leg.details or {})
            leg_details["pod"] = {
                "document_id": data.get("document_id"),
                "filename": data.get("filename"),
            }
            road_leg.details = leg_details

    elif event_type == "truck.compliance_issue":
        if not is_older and current_rank < STATUS_RANK["gated_in_port"]:
            snapshot.status = "compliance_issue"

    session.commit()

    return {
        "status": "processed",
        "event_id": str(event_id),
        "job_ref": job_ref,
        "event_type": event_type,
        "is_older": is_older,
    }
