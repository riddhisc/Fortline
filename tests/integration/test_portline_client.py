"""Tests for PortlineClient, transactional outbox, circuit breaker, replay, and poll repair."""

from __future__ import annotations

import time
import uuid
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import httpx
import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.db.session import get_session_factory
from app.models.entities import InboundEvent, OutboxEvent, PortlineJob, RoadLegSnapshot
from app.services.portline_client import (
    CircuitBreaker,
    CircuitBreakerOpenError,
    CircuitState,
    PortlineClient,
)
from app.services.portline_outbox import (
    dispatch_outbox_events,
    enqueue_outbound_event,
    poll_repair_portline_jobs,
    replay_outbox_event,
)


@pytest.fixture
def db_session(tmp_path, monkeypatch):
    import app.models.entities  # noqa: F401
    from app.db.base import Base
    from app.db.session import get_engine, reset_engine

    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'portline_client.db').as_posix()}")
    get_settings.cache_clear()
    reset_engine()
    Base.metadata.create_all(get_engine())
    factory = get_session_factory()
    session = factory()
    try:
        yield session
    finally:
        session.close()
        reset_engine()
        get_settings.cache_clear()


def test_portline_client_request_signing():
    secret = "test-secret-32-bytes-long-key-1"
    client = PortlineClient(
        base_url="http://localhost:8080",
        api_key="test-api-key",
        secret=secret,
    )
    headers = client._sign_request(b'{"key": "value"}', request_id="req-123", idempotency_key="idem-456")

    assert headers["X-Api-Key"] == "test-api-key"
    assert headers["X-Request-ID"] == "req-123"
    assert headers["Idempotency-Key"] == "idem-456"
    assert "X-Signature" in headers
    assert headers["X-Signature"].startswith("t=")
    assert ",v1=" in headers["X-Signature"]


def test_portline_client_retry_and_backoff_on_transient_failure():
    cb = CircuitBreaker(failure_threshold=5)
    client = PortlineClient(
        base_url="http://testserver",
        api_key="key",
        secret="secret",
        circuit_breaker=cb,
        max_retries=3,
    )

    mock_resp_503 = MagicMock()
    mock_resp_503.status_code = 503
    mock_resp_503.text = "Service Unavailable"

    mock_resp_200 = MagicMock()
    mock_resp_200.status_code = 200
    mock_resp_200.content = b'{"status": "ok"}'
    mock_resp_200.json.return_value = {"status": "ok"}

    call_count = 0

    def fake_request(*args, **kwargs):
        nonlocal call_count
        call_count += 1
        if call_count < 3:
            return mock_resp_503
        return mock_resp_200

    with patch("httpx.Client.request", side_effect=fake_request):
        res = client.get_health()
        assert res == {"status": "ok"}
        assert call_count == 3
        assert cb.state == CircuitState.CLOSED


def test_portline_client_circuit_breaker_transitions():
    cb = CircuitBreaker(failure_threshold=3, recovery_timeout_seconds=0.1)
    client = PortlineClient(
        base_url="http://testserver",
        api_key="key",
        secret="secret",
        circuit_breaker=cb,
        max_retries=1,
    )

    mock_fail = MagicMock()
    mock_fail.status_code = 500
    mock_fail.text = "Internal Error"

    with patch("httpx.Client.request", return_value=mock_fail):
        for _ in range(3):
            with pytest.raises(Exception):
                client.get_health()

    assert cb.state == CircuitState.OPEN

    # While OPEN, call fast-fails without hitting network
    with patch("httpx.Client.request") as mock_req:
        with pytest.raises(CircuitBreakerOpenError):
            client.get_health()
        mock_req.assert_not_called()

    # Wait for cooldown timeout
    time.sleep(0.15)
    assert cb.can_execute() is True
    assert cb.state == CircuitState.HALF_OPEN

    # Success in HALF_OPEN closes the breaker
    mock_ok = MagicMock()
    mock_ok.status_code = 200
    mock_ok.content = b'{"status": "ok"}'
    mock_ok.json.return_value = {"status": "ok"}

    with patch("httpx.Client.request", return_value=mock_ok):
        res = client.get_health()
        assert res == {"status": "ok"}
        assert cb.state == CircuitState.CLOSED


def test_outbox_transactional_safety(db_session):
    job_ref = "JOB-2026-000501"
    event_id = uuid.uuid4()

    try:
        # Enqueue in a transaction that will fail and roll back
        enqueue_outbound_event(
            db_session,
            job_ref=job_ref,
            event_type="shipment.held",
            data={
                "job_ref": job_ref,
                "reason": "Customs inspection order",
                "held_by": "customs",
            },
            event_id=event_id,
        )
        raise RuntimeError("Simulated transaction crash")
    except RuntimeError:
        db_session.rollback()

    # The outbox event was NEVER committed
    row = db_session.scalar(select(OutboxEvent).where(OutboxEvent.event_id == event_id))
    assert row is None


def test_outbox_dead_letter_and_replay(db_session):
    job_ref = "JOB-2026-000502"
    event_id = uuid.uuid4()

    ev = enqueue_outbound_event(
        db_session,
        job_ref=job_ref,
        event_type="shipment.held",
        data={
            "job_ref": job_ref,
            "reason": "Missing export documentation",
            "held_by": "carrier",
        },
        event_id=event_id,
    )
    db_session.commit()

    # Failing client
    mock_failing_client = MagicMock()
    mock_failing_client.post_event.side_effect = httpx.ConnectError("Connection refused")

    # Dispatch 5 times to trigger dead-letter
    for _ in range(5):
        dispatch_outbox_events(db_session, client=mock_failing_client, limit=1)
        db_session.expire_all()
        row = db_session.scalar(select(OutboxEvent).where(OutboxEvent.event_id == event_id))
        row.next_retry_at = None
        db_session.commit()

    db_session.expire_all()
    ev_dead = db_session.scalar(select(OutboxEvent).where(OutboxEvent.event_id == event_id))
    assert ev_dead.status == "dead_letter"
    assert ev_dead.attempts >= 5

    # Replay with succeeding client
    mock_success_client = MagicMock()
    mock_success_client.post_event.return_value = {"status": "ok"}

    ev_replayed = replay_outbox_event(db_session, event_id=event_id, client=mock_success_client)
    assert ev_replayed.status == "delivered"
    assert ev_replayed.sent_at is not None
    assert ev_replayed.attempts == 1  # Reset to 0 on replay, then incremented to 1 on attempt


def test_outbox_successful_dispatch_increments_attempts(db_session):
    job_ref = "JOB-2026-000504"
    event_id = uuid.uuid4()

    enqueue_outbound_event(
        db_session,
        job_ref=job_ref,
        event_type="document.approved",
        data={
            "job_ref": job_ref,
            "document_id": "DOC-99",
            "document_type": "shipping_bill",
            "approved_by": "Compliance Manager",
            "approved_at": "2026-11-27T12:00:00Z",
        },
        event_id=event_id,
    )
    db_session.commit()

    # Pre-condition: attempts starts at 0
    row_init = db_session.scalar(select(OutboxEvent).where(OutboxEvent.event_id == event_id))
    assert row_init.attempts == 0
    assert row_init.status == "pending"

    mock_client = MagicMock()
    mock_client.post_event.return_value = {"status": "processed"}

    count = dispatch_outbox_events(db_session, client=mock_client, limit=1)
    assert count == 1

    db_session.expire_all()
    row_done = db_session.scalar(select(OutboxEvent).where(OutboxEvent.event_id == event_id))
    assert row_done.status == "delivered"
    assert row_done.attempts == 1  # Incremented to 1 on success!


def test_portline_worker_loop_execution():
    import asyncio
    from app.main import _portline_worker_loop

    stop_event = asyncio.Event()

    async def _runner():
        mock_settings = MagicMock()
        mock_settings.outbox_poll_interval_seconds = 0.01
        mock_settings.poll_repair_interval_seconds = 60.0

        with patch("app.main.get_settings", return_value=mock_settings), \
             patch("app.services.portline_outbox.dispatch_outbox_events") as mock_dispatch:
            task = asyncio.create_task(_portline_worker_loop(stop_event))
            await asyncio.sleep(0.05)
            stop_event.set()
            await task
            assert mock_dispatch.called

    asyncio.run(_runner())


def test_poll_repair_after_portline_down(db_session):
    job_ref = "JOB-2026-000503"
    event_id = str(uuid.uuid4())

    mock_client = MagicMock()
    mock_client.get_jobs.return_value = {
        "items": [
            {
                "job_ref": job_ref,
                "type": "Export",
                "customer_name": "Agro Fresh",
                "status": "In transit",
            }
        ]
    }
    mock_client.get_job_events.return_value = [
        {
            "schema_version": "1",
            "event_id": event_id,
            "job_ref": job_ref,
            "event_type": "truck.assigned",
            "occurred_at": "2026-11-26T12:00:00Z",
            "source": "portline",
            "data": {
                "job_ref": job_ref,
                "truck_id": "TRK-007",
                "truck_name": "MH04XY1234",
                "truck_class": "Flatbed",
                "driver_name": "Kishore Kumar",
            },
        }
    ]

    res1 = poll_repair_portline_jobs(db_session, client=mock_client)
    assert res1["jobs_inspected"] == 1
    assert res1["events_ingested"] == 1

    # Verify state in DB
    db_session.expire_all()
    snap = db_session.scalar(select(RoadLegSnapshot).where(RoadLegSnapshot.job_ref == job_ref))
    assert snap is not None
    assert snap.truck_reg_no == "MH04XY1234"
    assert snap.driver_name == "Kishore Kumar"

    # Second poll repair run does not ingest duplicate events
    res2 = poll_repair_portline_jobs(db_session, client=mock_client)
    assert res2["events_ingested"] == 0
