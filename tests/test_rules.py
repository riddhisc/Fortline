from datetime import date
from uuid import uuid4

from app.rules.currency_mismatch import check as currency
from app.rules.invoice_packing_qty import check as qty
from app.rules.invoice_total import check as total
from app.rules.missing_document import check as missing_doc
from app.rules.missing_hs import check as hs
from app.rules.shipment_delayed import check as delayed
from app.rules.types import EventView, LineView, RuleContext, ShipmentView
from app.rules.weight_anomaly import check as weight


def view(**kwargs) -> ShipmentView:
    base = dict(
        id=uuid4(),
        reference_no="SHP-1",
        supplier_name="Acme",
        carrier="Oceanic Freight",
        destination_port="Mundra",
        expected_arrival_date=date(2026, 11, 1),
        agreed_currency="INR",
        has_invoice=True,
        has_packing=True,
        invoice_lines=[LineView("Cotton fabric roll 40s", "520842", 100, 10, 1000)],
        packing_lines=[LineView("Cotton fabric roll 40s", "520842", 100)],
        invoice_total=1000,
        invoice_currency="INR",
        invoice_no="INV-1",
        gross_weight_kg=1000,
        net_weight_kg=900,
        events=[EventView("departed")],
    )
    base.update(kwargs)
    return ShipmentView(**base)


def ctx(views, **settings):
    defaults = {
        "delay_days_medium": "1",
        "delay_days_high": "5",
        "invoice_total_tolerance_pct": "1.0",
        "qty_mismatch_tolerance_pct": "0",
        "weight_anomaly_pct": "15",
        "hs_code_pattern": r"^\d{4,8}$",
    }
    defaults.update(settings)
    return RuleContext(defaults, date(2026, 11, 14), views)


def test_qty_mismatch_and_pass():
    bad = view(packing_lines=[LineView("Cotton fabric roll 40s", "520842", 80)])
    assert qty(bad, ctx([bad]))[0].rule_code == "INVOICE_PACKING_QTY_MISMATCH"
    good = view()
    assert qty(good, ctx([good])) == []


def test_invoice_total_tolerance():
    bad = view(invoice_total=700)
    assert total(bad, ctx([bad]))
    close = view(invoice_total=995)
    assert total(close, ctx([close])) == []


def test_missing_hs_and_delay_severity():
    bad = view(invoice_lines=[LineView("Cotton fabric roll 40s", "", 100, 10, 1000)])
    assert hs(bad, ctx([bad]))
    late = view(expected_arrival_date=date(2026, 11, 1), events=[EventView("departed")])
    found = delayed(late, ctx([late]))
    assert found[0].severity == "high"
    soon = view(expected_arrival_date=date(2026, 11, 12), events=[])
    assert delayed(soon, ctx([soon]))[0].severity == "medium"
    arrived = view(events=[EventView("arrived")])
    assert delayed(arrived, ctx([arrived])) == []


def test_missing_document_weight_and_currency():
    doc = view(has_packing=False, packing_lines=[], gross_weight_kg=None, net_weight_kg=None)
    assert missing_doc(doc, ctx([doc]))[0].evidence["missing"] == "packing_list"
    heavy = view(gross_weight_kg=800, net_weight_kg=900)
    assert weight(heavy, ctx([heavy]))[0].evidence["reason"] == "gross_below_net"
    money = view(invoice_currency="USD")
    assert currency(money, ctx([money]))
