import uuid

import pytest

from app.api.v1.router import PickupRequestInput, request_pickup
from app.core.config import get_settings
from app.core.errors import AppError
from app.db.session import get_engine, get_session_factory, reset_engine
from app.models.entities import ExceptionEvent, Shipment, ShipmentException, Supplier, User


@pytest.fixture
def session(tmp_path, monkeypatch):
    import app.models.entities  # noqa: F401
    from app.db.base import Base

    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'pickup.db').as_posix()}")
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


def _setup(session, job_ref="JOB-2026-000200"):
    supplier = Supplier(name=f"S-{uuid.uuid4().hex[:6]}")
    session.add(supplier)
    session.flush()
    shipment = Shipment(reference_no=f"R-{uuid.uuid4().hex[:6]}", supplier_id=supplier.id, carrier="MSC",
                        destination_port="Nhava Sheva", job_ref=job_ref, container_no="MSCU1234567")
    session.add(shipment)
    session.flush()
    row = ShipmentException(shipment_id=shipment.id, rule_code="free_days_pickup_gap", severity="high", status="open")
    session.add(row)
    user = User(email=f"u{uuid.uuid4().hex[:6]}@x.test", password_hash="x", full_name="A", role="analyst")
    session.add(user)
    session.flush()
    return row, user


def test_pickup_request_is_sent_to_portline(session, monkeypatch):
    calls = []

    class Fake:
        def request(self, method, path, json_data=None, idempotency_key=None, **_):
            calls.append((method, path, json_data, idempotency_key))
            return {"id": "p1", "status": "pending"}

    monkeypatch.setattr("app.services.portline_client.PortlineClient", Fake)
    row, user = _setup(session)
    out = request_pickup(row.id, PickupRequestInput(to_address="Plot 4, Nashik MIDC"), session, user)
    assert out == {"job_ref": "JOB-2026-000200", "container_no": "MSCU1234567", "status": "pending"}
    method, path, body, key = calls[0]
    assert (method, path) == ("POST", "/api/pickup-requests")
    assert body["job_ref"] == "JOB-2026-000200" and body["from_node"] == "Nhava Sheva" and body["to_address"] == "Plot 4, Nashik MIDC"
    request_pickup(row.id, PickupRequestInput(to_address="Plot 4, Nashik MIDC"), session, user)
    assert calls[0][3] == calls[1][3]
    assert session.query(ExceptionEvent).filter_by(exception_id=row.id).count() == 2


def test_pickup_request_needs_a_portline_job(session):
    row, user = _setup(session, job_ref=None)
    with pytest.raises(AppError) as err:
        request_pickup(row.id, PickupRequestInput(to_address="Somewhere"), session, user)
    assert err.value.code == "no_portline_job"
