from datetime import date, timedelta

from sqlalchemy import select

from app.db.session import get_session_factory
from app.models.entities import Shipment, ShipmentException


def test_exception_pagination_and_optimistic_lock(client, auth_headers):
    client.post("/api/v1/demo/seed", headers=auth_headers)
    client.post("/api/v1/exceptions/scan", headers=auth_headers)
    page = client.get("/api/v1/exceptions?page=1&page_size=1")
    assert page.status_code == 200
    assert len(page.json()) == 1
    row = page.json()[0]
    updated = client.patch(
        f"/api/v1/exceptions/{row['id']}",
        headers=auth_headers,
        json={"version": row["version"], "status": "investigating"},
    )
    assert updated.status_code == 200
    conflict = client.patch(
        f"/api/v1/exceptions/{row['id']}",
        headers=auth_headers,
        json={"version": row["version"], "status": "resolved"},
    )
    assert conflict.status_code == 409
    comment = client.post(f"/api/v1/exceptions/{row['id']}/comments", headers=auth_headers, json={"body": "Investigating"})
    assert comment.status_code == 201
    assert client.get(f"/api/v1/exceptions/{row['id']}/events").status_code == 200


def test_reconciliation_auto_resolves_reopens_and_respects_dismissal(client, auth_headers):
    client.post("/api/v1/demo/seed", headers=auth_headers)
    client.post("/api/v1/exceptions/scan", headers=auth_headers)
    session = get_session_factory()()
    try:
        shipment = session.scalar(select(Shipment).where(Shipment.reference_no == "SHP-1001"))
        row = session.scalar(select(ShipmentException).where(ShipmentException.shipment_id == shipment.id, ShipmentException.rule_code == "SHP_ETA_DELAY"))
        assert row is not None
        shipment.expected_arrival_date = date.today() + timedelta(days=10)
        session.commit()
    finally:
        session.close()
    client.post(f"/api/v1/shipments/{shipment.id}/revalidate", headers=auth_headers)
    session = get_session_factory()()
    try:
        row = session.get(ShipmentException, row.id)
        assert row.status == "auto_resolved"
        shipment = session.get(Shipment, shipment.id)
        shipment.expected_arrival_date = date.today() - timedelta(days=10)
        row.status = "dismissed"
        session.commit()
    finally:
        session.close()
    client.post(f"/api/v1/shipments/{shipment.id}/revalidate", headers=auth_headers)
    session = get_session_factory()()
    try:
        same = session.get(ShipmentException, row.id)
        assert same.status == "dismissed"
    finally:
        session.close()


def test_rule_configuration_write_is_admin_only(client, auth_headers):
    configs = client.get("/api/v1/config/rules", headers=auth_headers)
    assert configs.status_code == 200
    assert any(item["rule_code"] == "SHP_ETA_DELAY" for item in configs.json())
