import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.db.session import get_engine, get_session_factory, reset_engine
from app.models.entities import OutboxEvent, Shipment, ShipmentException, Supplier
from app.services.portline_outbox import emit_exception_event


@pytest.fixture
def session(tmp_path, monkeypatch):
    import app.models.entities  # noqa: F401
    from app.db.base import Base

    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'exc_events.db').as_posix()}")
    monkeypatch.setenv("PORTLINE_API_KEY", "test-key-for-portline")
    get_settings.cache_clear()
    reset_engine()
    Base.metadata.create_all(get_engine())
    s = get_session_factory()()
    try:
        yield s
    finally:
        s.close()
        reset_engine()
        get_settings.cache_clear()


def _exception(session, job_ref):
    supplier = Supplier(name=f"S-{uuid.uuid4().hex[:6]}")
    session.add(supplier)
    session.flush()
    shipment = Shipment(reference_no=f"R-{uuid.uuid4().hex[:6]}", supplier_id=supplier.id, carrier="MSC",
                        destination_port="Rotterdam", job_ref=job_ref)
    session.add(shipment)
    session.flush()
    row = ShipmentException(shipment_id=shipment.id, rule_code="cutoff_risk", severity="high", status="open",
                            summary="Road ETA is after gate cut-off", resolved_at=datetime.now(UTC))
    session.add(row)
    session.flush()
    return row


def test_opened_and_resolved_events_are_queued_for_linked_jobs(session):
    row = _exception(session, "JOB-2026-000101")
    emit_exception_event(session, row, "opened")
    emit_exception_event(session, row, "resolved", "Truck re-assigned")
    session.commit()
    events = session.scalars(select(OutboxEvent).order_by(OutboxEvent.created_at)).all()
    assert {e.event_type for e in events} == {"exception.opened", "exception.resolved"}
    opened = next(e for e in events if e.event_type == "exception.opened")
    assert opened.job_ref == "JOB-2026-000101"
    assert opened.payload["data"]["category"] == "cutoff_risk"
    assert next(e for e in events if e.event_type == "exception.resolved").payload["data"]["resolution"] == "Truck re-assigned"


def test_nothing_is_queued_without_a_job_ref(session):
    row = _exception(session, None)
    assert emit_exception_event(session, row, "opened") is None
    assert session.scalars(select(OutboxEvent)).all() == []
