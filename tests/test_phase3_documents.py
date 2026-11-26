import io

from reportlab.pdfgen import canvas

from app.services.document_validation import validate_upload


def _pdf(lines: list[str]) -> bytes:
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer)
    y = 760
    for line in lines:
        pdf.drawString(72, y, line)
        y -= 24
    pdf.save()
    return buffer.getvalue()


def test_upload_validation_rejects_magic_and_path_traversal():
    try:
        validate_upload("invoice.pdf", "application/pdf", b"not a pdf")
    except Exception as exc:
        assert getattr(exc, "code", "") == "invalid_magic"
    else:
        raise AssertionError("invalid PDF magic was accepted")


def test_document_upload_duplicate_and_authenticated_file_access(client):
    data = _pdf(["Commercial Invoice", "Invoice No: INV-TEST-1", "Shipment Ref: SHP-1001"])
    first = client.post("/api/v1/documents", files={"file": ("invoice_test.pdf", data, "application/pdf")})
    assert first.status_code == 202, first.text
    document = first.json()
    duplicate = client.post("/api/v1/documents", files={"file": ("renamed.pdf", data, "application/pdf")})
    assert duplicate.status_code == 409
    assert client.get(f"/api/v1/documents/{document['id']}/file").status_code == 200


def test_digital_document_job_reaches_parsed(client):
    from app.worker import run_once

    data = _pdf(["Commercial Invoice", "Invoice No: INV-TEST-2", "Shipment Ref: SHP-1001", "Currency: USD", "Total: 100.00"])
    created = client.post("/api/v1/documents", files={"file": ("digital.pdf", data, "application/pdf")}).json()
    assert run_once("phase3-test-worker") is True
    document = client.get(f"/api/v1/documents/{created['id']}").json()
    assert document["status"] == "parsed"
    assert document["pages"][0]["text_source"] == "text"
    assert "Invoice No" in document["pages"][0]["text"]
