"""Purchase order PDF (INV-04)."""

from __future__ import annotations

from decimal import Decimal
from io import BytesIO
from typing import Any

from reportlab.lib.pagesizes import LETTER
from reportlab.lib.units import inch
from reportlab.pdfgen import canvas


def _money(cents: int, currency: str) -> str:
    return f"{currency} {Decimal(cents) / 100:,.2f}"


def purchase_order_pdf(po: dict[str, Any]) -> bytes:
    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=LETTER)
    _, height = LETTER
    y = height - inch
    pdf.setFont("Helvetica-Bold", 16)
    pdf.drawString(inch, y, f"Purchase order #{po['number']}")
    pdf.setFont("Helvetica", 10)
    y -= 0.3 * inch
    pdf.drawString(inch, y, f"From: {po['location']}    To: {po['supplier']}")
    if po["expected_on"]:
        y -= 0.2 * inch
        pdf.drawString(inch, y, f"Deliver by: {po['expected_on']:%Y-%m-%d}")
    y -= 0.4 * inch
    pdf.setFont("Helvetica-Bold", 10)
    for x, label in (
        (inch, "Item"),
        (4 * inch, "Qty"),
        (5 * inch, "Unit price"),
        (6.4 * inch, "Total"),
    ):
        pdf.drawString(x, y, label)
    pdf.setFont("Helvetica", 10)
    for line in po["lines"]:
        y -= 0.22 * inch
        if y < inch:
            pdf.showPage()
            y = height - inch
        pdf.drawString(inch, y, str(line["ingredient"])[:48])
        pdf.drawString(4 * inch, y, f"{line['quantity'].normalize():f} {line['unit']}")
        pdf.drawString(5 * inch, y, _money(line["unit_price"], po["currency"]))
        pdf.drawString(6.4 * inch, y, _money(line["total"], po["currency"]))
    y -= 0.35 * inch
    pdf.setFont("Helvetica-Bold", 11)
    pdf.drawString(5 * inch, y, "Total")
    pdf.drawString(6.4 * inch, y, _money(po["total"], po["currency"]))
    if po["notes"]:
        y -= 0.4 * inch
        pdf.setFont("Helvetica", 10)
        pdf.drawString(inch, y, f"Notes: {po['notes'][:100]}")
    pdf.showPage()
    pdf.save()
    return buffer.getvalue()
