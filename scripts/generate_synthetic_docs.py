"""Generate synthetic, non-production shipping documents for Phase 3 tests."""

import argparse
import json
from pathlib import Path

from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

DOCS = {
    "commercial_invoice": {
        "title": "COMMERCIAL INVOICE",
        "fields": {"Invoice No": "INV-SYN-1001", "Shipment Ref": "SHP-SYN-1001", "Currency": "USD", "Total": "12500.00"},
    },
    "bill_of_lading": {
        "title": "BILL OF LADING",
        "fields": {"B/L No": "BL-SYN-1001", "Shipment Ref": "SHP-SYN-1001", "Vessel": "NEXUS STAR", "Voyage": "NS-42"},
    },
    "packing_list": {
        "title": "PACKING LIST",
        "fields": {"Shipment Ref": "SHP-SYN-1001", "Packages": "40", "Gross Weight KG": "820.5", "Net Weight KG": "780.0"},
    },
}


def make_pdf(path: Path, kind: str, pages: int) -> dict:
    spec = DOCS[kind]
    lines = [spec["title"], *[f"{key}: {value}" for key, value in spec["fields"].items()], "Synthetic fixture only; no real shipping data."]
    pdf = canvas.Canvas(str(path), pagesize=letter)
    for page_no in range(pages):
        y = 740
        for line in lines:
            pdf.drawString(72, y, line)
            y -= 24
        pdf.drawString(72, 100, f"Page {page_no + 1} of {pages}")
        pdf.showPage()
    pdf.save()
    return {"document_type": kind, "intended_fields": spec["fields"], "source_text": "\n".join(lines), "page_count": pages}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=Path("tests/fixtures/synthetic_docs"))
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    for kind in DOCS:
        for pages in (1, 2):
            path = args.output / f"{kind}_{pages}page.pdf"
            truth = make_pdf(path, kind, pages)
            (path.with_suffix(".ground_truth.json")).write_text(json.dumps(truth, indent=2), encoding="utf-8")
    print(f"Generated synthetic documents in {args.output}")


if __name__ == "__main__":
    main()
