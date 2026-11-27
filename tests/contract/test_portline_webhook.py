"""Contract and behavior tests for Fortline Portline inbound webhook receiver."""

from __future__ import annotations

import hashlib
import hmac
import json
import time
import uuid

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.db.session import get_session_factory
from app.models.entities import InboundEvent, Leg, PortlineJob, RoadLegSnapshot


@pytest.fixture
def db_session():
    factory = get_session_factory()
    session = factory()
    try:
        yield session
    finally:
        session.close()


def make_signed_headers(
    payload: dict,
    secret: str,
    api_key: str | None = None,
    timestamp: int | None = None,
    idempotency_key: str | None = None,
    corrupt_sig: bool = False,
) -> tuple[bytes, dict[str, str]]:
    """Helper to serialize payload and generate signed headers."""
    raw_body = json.dumps(payload).encode("utf-8")
    t = int(time.time()) if timestamp is None else timestamp
    to_sign = f"{t}.".encode("utf-8") + raw_body
    sig = hmac.new(secret.encode("utf-8"), to_sign, hashlib.sha256).hexdigest()
    if corrupt_sig:
        sig = "0" * 64

    actual_key = api_key if api_key is not None else (get_settings().portline_inbound_api_key or "portline-dev-key")
    headers = {
        "Content-Type": "application/json",
        "X-Api-Key": actual_key,
        "X-Signature": f"t={t},v1={sig}",
    }
    if idempotency_key is not None:
        headers["Idempotency-Key"] = idempotency_key
    elif "event_id" in payload:
        headers["Idempotency-Key"] = str(payload["event_id"])

    return raw_body, headers


def test_webhook_rejects_missing_signature(client):
    settings = get_settings()
    event_id = str(uuid.uuid4())
    payload = {
        "schema_version": "1",
        "event_id": event_id,
        "job_ref": "JOB-2026-000101",
        "event_type": "job.created",
        "occurred_at": "2026-11-26T12:00:00Z",
        "source": "portline",
        "data": {
            "job_ref": "JOB-2026-000101",
            "customer_name": "Acme Corp",
            "type": "Export",
            "origin": "Pune",
            "destination": "JNPT",
            "port": "JNPT",
        },
    }
    res = client.post(
        "/api/integrations/portline/events",
        json=payload,
        headers={"X-Api-Key": settings.portline_inbound_api_key or "portline-dev-key"},
    )
    assert res.status_code == 401
    assert "signature" in res.text.lower()


def test_webhook_rejects_invalid_api_key(client):
    settings = get_settings()
    event_id = str(uuid.uuid4())
    payload = {
        "schema_version": "1",
        "event_id": event_id,
        "job_ref": "JOB-2026-000109",
        "event_type": "job.created",
        "occurred_at": "2026-11-26T12:00:00Z",
        "source": "portline",
        "data": {
            "job_ref": "JOB-2026-000109",
            "customer_name": "Acme Corp",
            "type": "Export",
            "origin": "Pune",
            "destination": "JNPT",
            "port": "JNPT",
        },
    }
    raw_body, headers = make_signed_headers(
        payload, settings.portline_to_fortline_secret, api_key="totally-wrong-key"
    )
    res = client.post("/api/integrations/portline/events", content=raw_body, headers=headers)
    assert res.status_code == 401
    assert "api-key" in res.text.lower() or "api_key" in res.text.lower()


def test_webhook_rejects_corrupted_signature(client):
    settings = get_settings()
    event_id = str(uuid.uuid4())
    payload = {
        "schema_version": "1",
        "event_id": event_id,
        "job_ref": "JOB-2026-000102",
        "event_type": "job.created",
        "occurred_at": "2026-11-26T12:00:00Z",
        "source": "portline",
        "data": {
            "job_ref": "JOB-2026-000102",
            "customer_name": "Acme Corp",
            "type": "Export",
            "origin": "Pune",
            "destination": "JNPT",
            "port": "JNPT",
        },
    }
    raw_body, headers = make_signed_headers(
        payload, settings.portline_to_fortline_secret, corrupt_sig=True
    )
    res = client.post("/api/integrations/portline/events", content=raw_body, headers=headers)
    assert res.status_code == 401
    assert "signature" in res.text.lower()


def test_webhook_rejects_expired_timestamp(client):
    settings = get_settings()
    event_id = str(uuid.uuid4())
    payload = {
        "schema_version": "1",
        "event_id": event_id,
        "job_ref": "JOB-2026-000103",
        "event_type": "job.created",
        "occurred_at": "2026-11-26T12:00:00Z",
        "source": "portline",
        "data": {
            "job_ref": "JOB-2026-000103",
            "customer_name": "Acme Corp",
            "type": "Export",
            "origin": "Pune",
            "destination": "JNPT",
            "port": "JNPT",
        },
    }
    # 600s in the past (> 300s limit)
    expired_ts = int(time.time()) - 600
    raw_body, headers = make_signed_headers(
        payload, settings.portline_to_fortline_secret, timestamp=expired_ts
    )
    res = client.post("/api/integrations/portline/events", content=raw_body, headers=headers)
    assert res.status_code == 401
    assert "tolerance" in res.text.lower() or "expired" in res.text.lower()


def test_webhook_rejects_idempotency_key_mismatch(client):
    settings = get_settings()
    event_id = str(uuid.uuid4())
    payload = {
        "schema_version": "1",
        "event_id": event_id,
        "job_ref": "JOB-2026-000104",
        "event_type": "job.created",
        "occurred_at": "2026-11-26T12:00:00Z",
        "source": "portline",
        "data": {
            "job_ref": "JOB-2026-000104",
            "customer_name": "Acme Corp",
            "type": "Export",
            "origin": "Pune",
            "destination": "JNPT",
            "port": "JNPT",
        },
    }
    raw_body, headers = make_signed_headers(
        payload,
        settings.portline_to_fortline_secret,
        idempotency_key="DIFFERENT-KEY-1234",
    )
    res = client.post("/api/integrations/portline/events", content=raw_body, headers=headers)
    assert res.status_code == 400
    assert "idempotency" in res.text.lower()


def test_webhook_rejects_missing_required_property(client):
    settings = get_settings()
    event_id = str(uuid.uuid4())
    # job_created requires origin, destination, port, customer_name, type, job_ref
    payload = {
        "schema_version": "1",
        "event_id": event_id,
        "job_ref": "JOB-2026-000105",
        "event_type": "job.created",
        "occurred_at": "2026-11-26T12:00:00Z",
        "source": "portline",
        "data": {
            "job_ref": "JOB-2026-000105",
            # Missing customer_name, origin, destination, port
        },
    }
    raw_body, headers = make_signed_headers(payload, settings.portline_to_fortline_secret)
    res = client.post("/api/integrations/portline/events", content=raw_body, headers=headers)
    assert res.status_code == 422
    assert "missing" in res.text.lower()


def test_webhook_happy_path_and_idempotency(client, db_session):
    settings = get_settings()
    event_id = str(uuid.uuid4())
    job_ref = "JOB-2026-000201"
    payload = {
        "schema_version": "1",
        "event_id": event_id,
        "job_ref": job_ref,
        "event_type": "job.created",
        "occurred_at": "2026-11-26T10:00:00Z",
        "source": "portline",
        "data": {
            "job_ref": job_ref,
            "customer_name": "Sahyadri Agro",
            "type": "Export",
            "origin": "Pune Warehouse",
            "destination": "JNPT Nhava Sheva",
            "port": "JNPT",
            "extra_unmodeled_field": "should_be_ignored",
        },
    }
    raw_body, headers = make_signed_headers(payload, settings.portline_to_fortline_secret)

    # First call: creates job and leg
    res1 = client.post("/api/integrations/portline/events", content=raw_body, headers=headers)
    assert res1.status_code == 200, res1.text
    data1 = res1.json()
    assert data1["status"] == "processed"
    assert data1["job_ref"] == job_ref

    # Verify DB state
    job = db_session.scalar(select(PortlineJob).where(PortlineJob.job_ref == job_ref))
    assert job is not None
    assert job.customer_id == "Sahyadri Agro"
    assert job.kind == "export"

    leg = db_session.scalar(select(Leg).where(Leg.job_id == job.id, Leg.mode == "road"))
    assert leg is not None
    assert leg.from_node == "Pune Warehouse"
    assert leg.to_node == "JNPT"

    inbound = db_session.scalar(select(InboundEvent).where(InboundEvent.event_id == uuid.UUID(event_id)))
    assert inbound is not None

    # Second call with identical event_id: idempotent response, no duplicate DB insertion
    res2 = client.post("/api/integrations/portline/events", content=raw_body, headers=headers)
    assert res2.status_code == 200
    data2 = res2.json()
    assert data2["status"] == "already_processed"


def test_webhook_lifecycle_and_out_of_order_protection(client, db_session):
    settings = get_settings()
    job_ref = "JOB-2026-000301"

    # Step 1: job.created (T=10:00)
    e1 = str(uuid.uuid4())
    p1 = {
        "schema_version": "1",
        "event_id": e1,
        "job_ref": job_ref,
        "event_type": "job.created",
        "occurred_at": "2026-11-26T10:00:00Z",
        "source": "portline",
        "data": {
            "job_ref": job_ref,
            "customer_name": "Nashik Farms",
            "type": "Export",
            "origin": "Nashik",
            "destination": "JNPT",
            "port": "JNPT",
        },
    }
    raw1, h1 = make_signed_headers(p1, settings.portline_to_fortline_secret)
    r1 = client.post("/api/integrations/portline/events", content=raw1, headers=h1)
    assert r1.status_code == 200

    # Step 2: container.gated_in_port (T=14:00) arrives BEFORE truck.assigned (T=11:00)
    e2 = str(uuid.uuid4())
    p2 = {
        "schema_version": "1",
        "event_id": e2,
        "job_ref": job_ref,
        "event_type": "container.gated_in_port",
        "occurred_at": "2026-11-26T14:00:00Z",
        "source": "portline",
        "data": {
            "container_no": "MSCU1234567",
            "port_node": "JNPT",
            "gate_terminal": "GTI",
            "weight_kg": 24500,
            "gated_in_at": "2026-11-26T14:00:00Z",
        },
    }
    raw2, h2 = make_signed_headers(p2, settings.portline_to_fortline_secret)
    r2 = client.post("/api/integrations/portline/events", content=raw2, headers=h2)
    assert r2.status_code == 200

    # Snapshot should be gated_in_port
    snap = db_session.scalar(select(RoadLegSnapshot).where(RoadLegSnapshot.job_ref == job_ref))
    assert snap.status == "gated_in_port"
    assert snap.last_event_type == "container.gated_in_port"

    # Step 3: Now an older event arrives LATE: truck.assigned at T=11:00
    e3 = str(uuid.uuid4())
    p3 = {
        "schema_version": "1",
        "event_id": e3,
        "job_ref": job_ref,
        "event_type": "truck.assigned",
        "occurred_at": "2026-11-26T11:00:00Z",
        "source": "portline",
        "data": {
            "job_ref": job_ref,
            "truck_id": "TRK-009",
            "truck_name": "MH12AB9999",
            "truck_class": "Heavy Trailer",
            "driver_name": "Sunil Gavaskar",
        },
    }
    raw3, h3 = make_signed_headers(p3, settings.portline_to_fortline_secret)
    r3 = client.post("/api/integrations/portline/events", content=raw3, headers=h3)
    assert r3.status_code == 200
    data3 = r3.json()
    assert data3["is_older"] is True

    # Critical check: the late older event must NOT move status backwards!
    db_session.expire_all()
    snap = db_session.scalar(select(RoadLegSnapshot).where(RoadLegSnapshot.job_ref == job_ref))
    assert snap.status == "gated_in_port", "Status must NOT regress from gated_in_port to truck_assigned"
    # But missing truck details are enriched
    assert snap.truck_reg_no == "MH12AB9999"
    assert snap.driver_name == "Sunil Gavaskar"

    # Both events exist in inbound_events table for audit
    all_events = db_session.scalars(
        select(InboundEvent).where(InboundEvent.job_ref == job_ref).order_by(InboundEvent.occurred_at)
    ).all()
    assert len(all_events) == 3


def test_webhook_accepts_unknown_extra_fields(client, db_session):
    settings = get_settings()
    event_id = str(uuid.uuid4())
    job_ref = "JOB-2026-000350"
    payload = {
        "schema_version": "1",
        "event_id": event_id,
        "job_ref": job_ref,
        "event_type": "job.created",
        "occurred_at": "2026-11-26T10:00:00Z",
        "source": "portline",
        "future_envelope_field": "ignore_me",
        "data": {
            "job_ref": job_ref,
            "customer_name": "Modern Freight",
            "type": "Export",
            "origin": "Pune",
            "destination": "JNPT",
            "port": "JNPT",
            "telemetry_stream": "stream_v2",
            "temperature_celsius": 4.5,
        },
    }
    raw, headers = make_signed_headers(payload, settings.portline_to_fortline_secret)
    res = client.post("/api/integrations/portline/events", content=raw, headers=headers)
    assert res.status_code == 200, res.text
    assert res.json()["status"] == "processed"

    # Job created in DB
    job = db_session.scalar(select(PortlineJob).where(PortlineJob.job_ref == job_ref))
    assert job is not None
    assert job.customer_id == "Modern Freight"


def test_webhook_rejects_unknown_schema_version(client):
    settings = get_settings()
    event_id = str(uuid.uuid4())
    payload = {
        "schema_version": "99",
        "event_id": event_id,
        "job_ref": "JOB-2026-000351",
        "event_type": "job.created",
        "occurred_at": "2026-11-26T10:00:00Z",
        "source": "portline",
        "data": {
            "job_ref": "JOB-2026-000351",
            "customer_name": "Future Corp",
            "type": "Export",
            "origin": "Pune",
            "destination": "JNPT",
            "port": "JNPT",
        },
    }
    raw, headers = make_signed_headers(payload, settings.portline_to_fortline_secret)
    res = client.post("/api/integrations/portline/events", content=raw, headers=headers)
    assert res.status_code == 422
    assert "schema_version" in res.text.lower()


def test_webhook_stores_and_flags_unknown_event_type(client, db_session):
    settings = get_settings()
    event_id = str(uuid.uuid4())
    job_ref = "JOB-2026-000352"
    payload = {
        "schema_version": "1",
        "event_id": event_id,
        "job_ref": job_ref,
        "event_type": "fleet.drone_inspected",
        "occurred_at": "2026-11-26T10:30:00Z",
        "source": "portline",
        "data": {
            "drone_id": "DRONE-01",
            "battery": 98,
        },
    }
    raw, headers = make_signed_headers(payload, settings.portline_to_fortline_secret)
    res = client.post("/api/integrations/portline/events", content=raw, headers=headers)
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["status"] == "flagged"
    assert data["event_type"] == "fleet.drone_inspected"

    # Stored in inbound_events table with status='flagged'
    inbound = db_session.scalar(select(InboundEvent).where(InboundEvent.event_id == uuid.UUID(event_id)))
    assert inbound is not None
    assert inbound.status == "flagged"
    assert inbound.event_type == "fleet.drone_inspected"


def test_webhook_concurrent_identical_events_produce_single_row(client, db_session):
    import concurrent.futures

    settings = get_settings()
    event_id = str(uuid.uuid4())
    job_ref = "JOB-2026-000353"
    payload = {
        "schema_version": "1",
        "event_id": event_id,
        "job_ref": job_ref,
        "event_type": "job.created",
        "occurred_at": "2026-11-26T10:00:00Z",
        "source": "portline",
        "data": {
            "job_ref": job_ref,
            "customer_name": "Concurrent Logistics",
            "type": "Export",
            "origin": "Pune",
            "destination": "JNPT",
            "port": "JNPT",
        },
    }
    raw, headers = make_signed_headers(payload, settings.portline_to_fortline_secret)

    def send():
        return client.post("/api/integrations/portline/events", content=raw, headers=headers)

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
        f1 = executor.submit(send)
        f2 = executor.submit(send)
        r1 = f1.result()
        r2 = f2.result()

    # Both calls succeed (one processed, one already_processed)
    assert r1.status_code == 200, r1.text
    assert r2.status_code == 200, r2.text
    statuses = {r1.json()["status"], r2.json()["status"]}
    assert "already_processed" in statuses or statuses == {"processed"}

    # Exactly 1 row in inbound_events
    rows = db_session.scalars(select(InboundEvent).where(InboundEvent.event_id == uuid.UUID(event_id))).all()
    assert len(rows) == 1


def test_late_older_events_never_regress_status_all_types(client, db_session):
    settings = get_settings()
    job_ref = "JOB-2026-000401"

    # Step 1: Initial job.created (T=09:00)
    e0 = str(uuid.uuid4())
    p0 = {
        "schema_version": "1",
        "event_id": e0,
        "job_ref": job_ref,
        "event_type": "job.created",
        "occurred_at": "2026-11-26T09:00:00Z",
        "source": "portline",
        "data": {
            "job_ref": job_ref,
            "customer_name": "Terminal Test",
            "type": "Export",
            "origin": "Nashik",
            "destination": "JNPT",
            "port": "JNPT",
        },
    }
    raw0, h0 = make_signed_headers(p0, settings.portline_to_fortline_secret)
    assert client.post("/api/integrations/portline/events", content=raw0, headers=h0).status_code == 200

    # Step 2: Fast-forward to delivery.completed (T=20:00, rank=6)
    e_delivered = str(uuid.uuid4())
    p_delivered = {
        "schema_version": "1",
        "event_id": e_delivered,
        "job_ref": job_ref,
        "event_type": "delivery.completed",
        "occurred_at": "2026-11-26T20:00:00Z",
        "source": "portline",
        "data": {
            "delivered_at": "2026-11-26T20:00:00Z",
            "received_by": "Station Master",
            "signature_ref": "SIG-44",
        },
    }
    raw_del, h_del = make_signed_headers(p_delivered, settings.portline_to_fortline_secret)
    assert client.post("/api/integrations/portline/events", content=raw_del, headers=h_del).status_code == 200

    db_session.expire_all()
    snap = db_session.scalar(select(RoadLegSnapshot).where(RoadLegSnapshot.job_ref == job_ref))
    assert snap.status == "delivered"

    job = db_session.scalar(select(PortlineJob).where(PortlineJob.job_ref == job_ref))
    road_leg = db_session.scalar(select(Leg).where(Leg.job_id == job.id, Leg.mode == "road"))
    assert road_leg.status == "completed"

    # Step 3: Now send older events for EVERY status-changing type (occurred_at at T=10:00..15:00 < T=20:00)
    older_events = [
        (
            "job.created",
            {
                "job_ref": job_ref,
                "customer_name": "Terminal Test",
                "type": "Export",
                "origin": "Nashik",
                "destination": "JNPT",
                "port": "JNPT",
            },
        ),
        (
            "truck.assigned",
            {
                "job_ref": job_ref,
                "truck_id": "TRK-01",
                "truck_name": "MH04AB1000",
                "truck_class": "Container truck",
                "driver_name": "Raju Shinde",
            },
        ),
        (
            "truck.departed_pickup",
            {
                "container_no": "TCLU1234567",
                "location": {"lat": 19.1, "lng": 72.8},
            },
        ),
        (
            "road_leg.delayed",
            {
                "reason": "Traffic jam at Kasara Ghat",
                "revised_eta": "2026-11-26T16:00:00Z",
            },
        ),
        (
            "truck.compliance_issue",
            {
                "issue_type": "PUC Expired",
                "severity": "warning",
                "description": "Pollution certificate expired",
            },
        ),
        (
            "container.gated_in_port",
            {
                "container_no": "TCLU1234567",
                "port_node": "JNPT",
                "gate_terminal": "GTI",
                "weight_kg": 22000,
                "gated_in_at": "2026-11-26T15:00:00Z",
            },
        ),
        (
            "truck.arrived_consignee",
            {
                "consignee_address": "Gate 2, JNPT CFS",
                "arrived_at": "2026-11-26T15:30:00Z",
            },
        ),
    ]

    for idx, (etype, edata) in enumerate(older_events, start=1):
        older_id = str(uuid.uuid4())
        older_payload = {
            "schema_version": "1",
            "event_id": older_id,
            "job_ref": job_ref,
            "event_type": etype,
            "occurred_at": f"2026-11-26T1{idx}:00:00Z",
            "source": "portline",
            "data": edata,
        }
        r_raw, r_h = make_signed_headers(older_payload, settings.portline_to_fortline_secret)
        res = client.post("/api/integrations/portline/events", content=r_raw, headers=r_h)
        assert res.status_code == 200, f"Failed for {etype}: {res.text}"
        assert res.json()["is_older"] is True, f"Expected is_older=True for {etype}"

        db_session.expire_all()
        snap = db_session.scalar(select(RoadLegSnapshot).where(RoadLegSnapshot.job_ref == job_ref))
        assert snap.status == "delivered", f"Status regressed from 'delivered' to '{snap.status}' after {etype}"

        road_leg = db_session.scalar(select(Leg).where(Leg.job_id == job.id, Leg.mode == "road"))
        assert road_leg.status == "completed", f"Leg status regressed from 'completed' to '{road_leg.status}' after {etype}"


def test_portline_webhook_routes_registered_once():
    from app.main import app

    paths = []
    for r in app.routes:
        if hasattr(r, "path"):
            paths.append(r.path)
        elif hasattr(r, "original_router"):
            for sub in r.original_router.routes:
                if hasattr(sub, "path"):
                    paths.append(sub.path)

    assert paths.count("/api/integrations/portline/events") == 1
    assert paths.count("/api/v1/integrations/portline/events") == 1

