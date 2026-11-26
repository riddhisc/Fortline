"""Create a tiny invoice PDF sample for tests and demos."""

from pathlib import Path

from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

OUT = Path(__file__).resolve().parents[1] / "data" / "samples" / "invoice_SHP-1001.pdf"


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    pdf = canvas.Canvas(str(OUT), pagesize=letter)
    pdf.setFont("Helvetica", 12)
    y = 720
    for line in [
        "Commercial Invoice",
        "reference_no: SHP-1001",
        "invoice_no: INV-PDF-1001",
        "currency: INR",
        "total_amount: 5000",
        "description: Cotton fabric roll 40s",
        "hs_code: 520842",
        "quantity: 500",
        "unit_price: 10",
        "line_total: 5000",
    ]:
        pdf.drawString(72, y, line)
        y -= 22
    pdf.save()
    print(OUT)


if __name__ == "__main__":
    main()
