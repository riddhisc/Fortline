import io
from pathlib import Path

from reportlab.pdfgen import canvas


def _pdf_bytes(lines: list[str]) -> bytes:
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer)
    y = 800
    for line in lines:
        pdf.drawString(72, y, line)
        y -= 18
    pdf.save()
    return buffer.getvalue()


def test_dashboard_and_impact_preview(client, auth_headers):
    client.post("/api/v1/demo/seed", headers=auth_headers)
    client.post("/api/v1/exceptions/scan", headers=auth_headers)
    summary = client.get("/api/v1/dashboard/summary").json()
    assert summary["kpis"]["shipments"] == 201
    assert summary["kpis"]["open_exceptions"] >= 60
    assert summary["exceptions_by_rule"]
    impact = client.post(
        "/api/v1/rule-settings/impact",
        headers=auth_headers,
        json={"settings": {"delay_days_high": "100"}},
    ).json()
    assert "before_total" in impact
    assert impact["after_total"] <= impact["before_total"]


def test_break_it_mode_and_aliases(client, auth_headers):
    from app.services.carrier_sim import reset_sim, set_break_mode

    reset_sim()
    set_break_mode("flaky")
    client.post("/api/v1/demo/seed", headers=auth_headers)
    broken = client.put("/api/v1/integration/mode", headers=auth_headers, json={"break_it": True})
    assert broken.json()["mode"] == "error"
    synced = client.post("/api/v1/integrations/sync", headers=auth_headers, json={"references": ["SHP-1001"]})
    assert synced.status_code == 200
    assert synced.json()["successes"] == 0
    assert synced.json()["attempts"] == 3
    health = client.get("/api/v1/integrations/health").json()
    assert health["break_it"] is True
    fixed = client.put("/api/v1/integration/mode", headers=auth_headers, json={"break_it": False})
    assert fixed.json()["mode"] == "ok"
    ok = client.post("/api/v1/integrations/sync", headers=auth_headers, json={"references": ["SHP-1001"]})
    assert ok.json()["successes"] == 1


def test_pdf_invoice_ingest(client, auth_headers):
    client.post("/api/v1/demo/seed", headers=auth_headers)
    pdf = _pdf_bytes(
        [
            "reference_no: SHP-1019",
            "invoice_no: INV-PDF-1019",
            "currency: INR",
            "total_amount: 1000",
            "description: Cotton fabric roll 40s",
            "hs_code: 520842",
            "quantity: 100",
            "unit_price: 10",
            "line_total: 1000",
        ]
    )
    # SHP-1019 already has an invoice from seed; use a shipment without forcing unique conflict on ingest of another invoice
    result = client.post(
        "/api/v1/ingest/invoices",
        headers=auth_headers,
        files={"file": ("invoice.pdf", io.BytesIO(pdf), "application/pdf")},
    )
    assert result.status_code == 200, result.text
    body = result.json()
    assert body["row_count"] == 1
    assert body["error_count"] == 0


def test_sample_pdf_file_exists_or_buildable():
    sample = Path("data/samples/invoice_SHP-1001.pdf")
    if not sample.exists():
        from scripts.make_sample_pdf import main

        main()
    assert sample.exists()
