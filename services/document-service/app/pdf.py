"""PDF rendering (reportlab — pure Python, no system libraries). Templates are code-defined layouts fed by event data."""
from __future__ import annotations

import io
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from xml.sax.saxutils import escape

BRAND = colors.HexColor("#0B5FFF")
INK = colors.HexColor("#1F2937")
_ss = getSampleStyleSheet()
H1 = ParagraphStyle("h1", parent=_ss["Heading1"], textColor=BRAND, fontSize=18, spaceAfter=4)
H2 = ParagraphStyle("h2", parent=_ss["Heading2"], textColor=INK, fontSize=12.5, spaceBefore=10, spaceAfter=4)
BODY = ParagraphStyle("body", parent=_ss["BodyText"], fontSize=10, leading=14, textColor=INK)
SMALL = ParagraphStyle("small", parent=BODY, fontSize=8, textColor=colors.HexColor("#6B7280"))

Section = tuple[str, list[Any]]  # (heading, [str | list[tuple[str,str]] (key/value table) | list[list[str]] (grid)])


def _footer(canvas: Any, doc: Any) -> None:
    canvas.saveState()
    canvas.setFont("Helvetica", 7.5)
    canvas.setFillColor(colors.HexColor("#6B7280"))
    canvas.drawString(18 * mm, 10 * mm, "InsuraSafe - this document was generated electronically and does not require a signature.")
    canvas.drawRightString(192 * mm, 10 * mm, f"Page {doc.page}")
    canvas.restoreState()


def render(title: str, subtitle: str, sections: list[Section], reference: str = "") -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=18 * mm,
                            title=title, author="InsuraSafe", subject=subtitle)
    story: list[Any] = [Paragraph("InsuraSafe", ParagraphStyle("brand", parent=BODY, textColor=BRAND, fontSize=11, fontName="Helvetica-Bold")),
                        Paragraph(escape(title), H1), Paragraph(escape(subtitle), SMALL)]
    if reference:
        story.append(Paragraph(f"Reference: {escape(reference)}", SMALL))
    story.append(Spacer(1, 6))
    for heading, blocks in sections:
        story.append(Paragraph(escape(heading), H2))
        for b in blocks:
            if isinstance(b, str):
                story.append(Paragraph(escape(b), BODY))
                story.append(Spacer(1, 2))
            elif b and isinstance(b[0], tuple):  # key/value table
                t = Table([[Paragraph(f"<b>{escape(str(k))}</b>", BODY), Paragraph(escape(str(v)), BODY)] for k, v in b], colWidths=[55 * mm, 119 * mm])
                t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#D1D5DB")), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                                       ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F3F4F6"))]))
                story.append(t)
            elif b:  # grid with header row
                t = Table([[Paragraph(escape(str(c)), BODY) for c in row] for row in b], repeatRows=1)
                t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#D1D5DB")),
                                       ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E8EEFF"))]))
                story.append(t)
    doc.build(story, onFirstPage=_footer, onLaterPages=_footer)
    return buf.getvalue()
