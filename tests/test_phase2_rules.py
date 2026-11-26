from datetime import date, timedelta
from uuid import uuid4

import pytest

from app.rules.engine import evaluate
from app.rules.types import EventView, ShipmentView


def view(**changes):
    base = ShipmentView(
        id=uuid4(), reference_no="SHP-RULE", supplier_name="Supplier", carrier="Carrier",
        destination_port="INNSA", expected_arrival_date=date.today(), agreed_currency="USD",
        shipper_name="Shipper", consignee_name="Consignee", origin_port="CNSZX",
    )
    for key, value in changes.items():
        setattr(base, key, value)
    return base


@pytest.mark.parametrize(
    ("changes", "expected", "absent"),
    [
        ({"events": []}, {"SHP_NO_UPDATE"}, set()),
        ({"events": [EventView("in_transit", event_time=f"{date.today().isoformat()}T00:00:00")]}, set(), {"SHP_NO_UPDATE"}),
        ({"events": [EventView("customs_hold", location="Nhava Sheva")]}, {"SHP_CUSTOMS_HOLD"}, set()),
        ({"consignee_name": ""}, {"SHP_MISSING_FIELDS"}, set()),
        ({"expected_arrival_date": date.today() + timedelta(days=1), "events": []}, {"SHP_NO_UPDATE"}, {"SHP_ETA_DELAY"}),
    ],
)
def test_canonical_shipment_rules(changes, expected, absent):
    findings = evaluate([view(**changes)], {"no_update_days": "7", "delay_days_medium": "1", "delay_days_high": "5"}, date.today())
    codes = {finding.rule_code for finding in findings}
    assert expected <= codes
    assert not absent & codes


def test_missing_fields_edge_when_all_required_fields_present():
    shipment = view()
    findings = evaluate([shipment], {}, date.today())
    assert "SHP_MISSING_FIELDS" not in {finding.rule_code for finding in findings}
