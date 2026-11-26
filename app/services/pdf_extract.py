"""Extract tabular text from PDF invoices/packing lists into CSV-like rows."""

import csv
import io
import re

from app.core.errors import AppError


def _extract_text(data: bytes) -> str:
    error = "PDF has no extractable text."
    try:
        try:
            import fitz

            with fitz.open(stream=data, filetype="pdf") as reader:
                text = "\n".join((page.get_text("text") or "") for page in reader)
        except (ImportError, ModuleNotFoundError):
            from pypdf import PdfReader

            reader = PdfReader(io.BytesIO(data))
            text = "\n".join((page.extract_text() or "") for page in reader.pages)
        if text.strip():
            return text
    except Exception as exc:  # noqa: BLE001
        error = str(exc)
    raise AppError(
        "pdf_extract_failed",
        "Could not extract text from this PDF.",
        details={"errors": [error]},
    )


_FIELD_ALIASES = {
    "reference_no": r"(?:reference_no|shipment_ref|bl\s*number|bl\s*no|reference)\s*[:=]\s*([A-Za-z0-9\-_/]+)",
    "invoice_no": r"(?:invoice_no|invoice\s*number|inv\s*no)\s*[:=]\s*([A-Za-z0-9\-_/]+)",
    "currency": r"(?:currency|ccy)\s*[:=]\s*([A-Z]{3})",
    "total_amount": r"(?:total_amount|invoice\s*total|total)\s*[:=]\s*([0-9,\.]+)",
    "description": r"(?:description|goods|item)\s*[:=]\s*(.+)",
    "hs_code": r"(?:hs_code|hs\s*code)\s*[:=]\s*([0-9A-Za-z]+)",
    "quantity": r"(?:quantity|qty)\s*[:=]\s*([0-9,\.]+)",
    "unit_price": r"(?:unit_price|unit\s*price|rate)\s*[:=]\s*([0-9,\.]+)",
    "line_total": r"(?:line_total|line\s*total|amount)\s*[:=]\s*([0-9,\.]+)",
    "gross_weight_kg": r"(?:gross_weight_kg|gross\s*weight)\s*[:=]\s*([0-9,\.]+)",
    "net_weight_kg": r"(?:net_weight_kg|net\s*weight)\s*[:=]\s*([0-9,\.]+)",
    "total_packages": r"(?:total_packages|packages|cartons)\s*[:=]\s*([0-9,\.]+)",
}


def pdf_to_csv_bytes(data: bytes, entity_type: str) -> bytes:
    text = _extract_text(data)
    if not text.strip():
        raise AppError("pdf_empty", "PDF has no extractable text layer. Marked needs_review.")

    # Prefer an embedded CSV-looking block.
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    csv_like = [line for line in lines if "," in line and not line.lower().startswith("page ")]
    if len(csv_like) >= 2 and re.search(r"(reference|invoice|bl|shipment)", csv_like[0], re.I):
        return ("\n".join(csv_like) + "\n").encode("utf-8")

    row: dict[str, str] = {}
    joined = "\n".join(lines)
    for field, pattern in _FIELD_ALIASES.items():
        match = re.search(pattern, joined, re.I)
        if match:
            row[field] = match.group(1).strip()

    if entity_type == "invoices":
        headers = [
            "reference_no",
            "invoice_no",
            "currency",
            "total_amount",
            "description",
            "hs_code",
            "quantity",
            "unit_price",
            "line_total",
        ]
        if "reference_no" not in row or "invoice_no" not in row:
            raise AppError(
                "pdf_needs_review",
                "Could not find invoice fields in the PDF text.",
                details={"extracted": row},
            )
    elif entity_type == "packing_lists":
        headers = ["reference_no", "description", "hs_code", "quantity", "total_packages", "gross_weight_kg", "net_weight_kg"]
        if "reference_no" not in row:
            raise AppError(
                "pdf_needs_review",
                "Could not find packing-list fields in the PDF text.",
                details={"extracted": row},
            )
    else:
        raise AppError("pdf_unsupported", "PDF upload is supported for invoices and packing lists only.")

    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=headers, extrasaction="ignore")
    writer.writeheader()
    writer.writerow({header: row.get(header, "") for header in headers})
    return buffer.getvalue().encode("utf-8")
