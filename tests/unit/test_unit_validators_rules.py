"""Unit tests for pure logic: validators, rules, mapping, parsing, extraction helpers."""

from __future__ import annotations

from datetime import date
from uuid import uuid4

import pytest

from app.rules.currency_mismatch import check as check_currency
from app.rules.duplicate_invoice import check as check_duplicate_invoice
from app.rules.invoice_packing_qty import check as check_qty
from app.rules.invoice_total import check as check_total
from app.rules.shipment_delayed import check as check_delayed
from app.rules.types import EventView, LineView, RuleContext, ShipmentView
from app.rules.weight_anomaly import check as check_weight
from app.services.cleaning import parse_date, parse_number, sha256_text
from app.services.ingestion import _apply_map


def test_clean_date_indian_and_iso_formats():
    assert parse_date("12/03/2025") == date(2025, 3, 12)
    assert parse_date("2025-03-12") == date(2025, 3, 12)
    assert parse_date("01-04-2025") == date(2025, 4, 1)
    assert parse_date("") is None
    with pytest.raises(ValueError):
        parse_date("not-a-date")


def test_saved_mapping_profile_fills_omitted_required_aliases():
    """A partial saved profile must still use safe aliases from the uploaded CSV."""
    headers = ["BL Number", "Supplier", "POD"]
    rows = [{"BL Number": "BL-1", "Supplier": "Acme", "POD": "Mundra"}]

    mapped = _apply_map(
        headers,
        rows,
        {"reference_no": "BL Number"},
        "shipments",
    )

    assert mapped == [{"reference_no": "BL-1", "supplier_name": "Acme", "destination_port": "Mundra"}]


def test_clean_decimal_lakh_formatting_and_commas():
    assert parse_number("1,50,000.50") == 150000.50
    assert parse_number("12,75,500") == 1275500.0
    assert parse_number("₹ 45,000.00") == 45000.00
    assert parse_number("") is None
    assert parse_number(None) is None


def _make_view(**kwargs) -> ShipmentView:
    defaults = {
        "id": uuid4(),
        "reference_no": "SHP-TEST",
        "supplier_name": "Test Supplier",
        "carrier": "Oceanic Freight",
        "destination_port": "Mundra",
        "expected_arrival_date": date(2025, 3, 10),
        "agreed_currency": "USD",
    }
    defaults.update(kwargs)
    return ShipmentView(**defaults)


def test_shipment_delayed_rule_boundaries():
    today = date(2025, 3, 20)
    ctx = RuleContext(settings={"delay_days_medium": "1", "delay_days_high": "5"}, today=today, views=[])

    # Case 1: Arrived -> no finding
    v_arrived = _make_view(events=[EventView(event_type="arrived")])
    assert check_delayed(v_arrived, ctx) == []

    # Case 2: 2 days late -> medium severity (>= 1, < 5)
    v_med = _make_view(expected_arrival_date=date(2025, 3, 18))
    f_med = check_delayed(v_med, ctx)
    assert len(f_med) == 1
    assert f_med[0].severity == "medium"

    # Case 3: 10 days late -> high severity (>= 5)
    v_high = _make_view(expected_arrival_date=date(2025, 3, 10))
    f_high = check_delayed(v_high, ctx)
    assert len(f_high) == 1
    assert f_high[0].severity == "high"


def test_currency_mismatch_rule_boundaries():
    ctx = RuleContext(settings={}, today=date(2025, 3, 20), views=[])
    v_match = _make_view(agreed_currency="USD", invoice_currency="USD")
    assert check_currency(v_match, ctx) == []

    v_mismatch = _make_view(agreed_currency="USD", invoice_currency="EUR", invoice_no="INV-1")
    findings = check_currency(v_mismatch, ctx)
    assert len(findings) == 1
    assert findings[0].severity == "low"


def test_weight_anomaly_rule_boundaries():
    ctx = RuleContext(settings={"weight_tolerance_pct": "10"}, today=date(2025, 3, 20), views=[])
    v_match = _make_view(gross_weight_kg=1000.0, net_weight_kg=950.0)
    assert check_weight(v_match, ctx) == []

    # Net > Gross anomaly
    v_anomaly = _make_view(gross_weight_kg=1000.0, net_weight_kg=1200.0)
    findings = check_weight(v_anomaly, ctx)
    assert len(findings) == 1
    assert findings[0].rule_code == "WEIGHT_ANOMALY"


def test_invoice_total_mismatch():
    ctx = RuleContext(settings={}, today=date(2025, 3, 20), views=[])
    lines = [LineView(description="item1", hs_code="123", quantity=10, unit_price=10, line_total=100)]

    v_match = _make_view(invoice_total=100.0, invoice_lines=lines)
    assert check_total(v_match, ctx) == []

    v_mismatch = _make_view(invoice_total=150.0, invoice_lines=lines)
    findings = check_total(v_mismatch, ctx)
    assert len(findings) == 1
    assert findings[0].rule_code == "INVOICE_TOTAL_MISMATCH"


def test_invoice_packing_quantity_mismatch():
    ctx = RuleContext(settings={}, today=date(2025, 3, 20), views=[])
    inv_lines = [LineView(description="Widget", hs_code="123", quantity=100)]
    pack_match = [LineView(description="Widget", hs_code="123", quantity=100)]
    pack_mismatch = [LineView(description="Widget", hs_code="123", quantity=80)]

    v_match = _make_view(invoice_lines=inv_lines, packing_lines=pack_match)
    assert check_qty(v_match, ctx) == []

    v_mismatch = _make_view(invoice_lines=inv_lines, packing_lines=pack_mismatch)
    findings = check_qty(v_mismatch, ctx)
    assert len(findings) == 1
    assert findings[0].rule_code == "INVOICE_PACKING_QTY_MISMATCH"
