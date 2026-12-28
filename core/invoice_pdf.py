"""
core/invoice_pdf.py
~~~~~~~~~~~~~~~~~~~
Mise en page de la facture remise au client.
"""
from __future__ import annotations

import os
from datetime import datetime
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.platypus import Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from config import AtlasConfig
from core.formatting import format_money

ACCENT = colors.HexColor("#C2410C")
INK = colors.HexColor("#17120E")
MUTED = colors.HexColor("#5C564F")
LINE = colors.HexColor("#DDD8D0")
WIDTH = A4[0] - 40 * mm - 12  # 12 : marge interne de la page

BODY = ParagraphStyle("Corps", fontName="Helvetica", fontSize=9.5, leading=14, textColor=INK)
RIGHT = ParagraphStyle("Droite", parent=BODY, alignment=2)
SMALL = ParagraphStyle("Petit", parent=BODY, fontSize=8.5, leading=12, textColor=MUTED)
TITLE = ParagraphStyle("Titre", parent=BODY, fontName="Helvetica-Bold", fontSize=20, leading=24, alignment=2)
FINAL = ParagraphStyle("Total", parent=RIGHT, fontName="Helvetica-Bold", fontSize=12, leading=16)


def _day(value) -> str:
    return datetime.strptime(str(value)[:10], "%Y-%m-%d").strftime("%d/%m/%Y")


def _lines(*parts) -> str:
    """Lignes non vides, protégées, séparées par un retour."""
    return "<br/>".join(escape(str(p)) for p in parts if p)


def _logo():
    path = AtlasConfig.settings.get("logo_path")
    if not path or not os.path.exists(path):
        return None
    try:
        width, height = ImageReader(path).getSize()
        scale = min(45 * mm / width, 20 * mm / height)
        return Image(path, width * scale, height * scale, hAlign="LEFT")
    except Exception:  # logo illisible : la facture reste utilisable
        return None


def build_invoice(invoice, lines, payments, path: str) -> str:
    company = AtlasConfig.settings
    tel, mail, tax = company.get("company_phone"), company.get("company_email"), company.get("company_tax_id")
    seller = f"<b>{escape(str(company['company_name']))}</b><br/>" + _lines(
        company.get("company_address"), tel and f"Tél. : {tel}", mail, tax and f"N° fiscal : {tax}")
    logo = _logo()
    header = Table([[[logo, Spacer(1, 6), Paragraph(seller, BODY)] if logo else Paragraph(seller, BODY),
                     [Paragraph("Facture", TITLE), Paragraph(escape(invoice["invoice_number"]), RIGHT)]]],
                   colWidths=[WIDTH * .6, WIDTH * .4])

    town = " ".join(str(v) for v in (invoice["postal_code"], invoice["city"]) if v)
    buyer = f'<font color="#5C564F">Facturé à</font><br/><b>{escape(invoice["customer_name"])}</b><br/>' + _lines(
        invoice["address"], town, invoice["country"], invoice["email"],
        invoice["customer_tax_id"] and f"N° fiscal : {invoice['customer_tax_id']}")
    dates = (f'<font color="#5C564F">Date</font>&nbsp;&nbsp;{_day(invoice["invoice_date"])}<br/>'
             f'<font color="#5C564F">À régler avant le</font>&nbsp;&nbsp;<b>{_day(invoice["due_date"])}</b>')
    parties = Table([[Paragraph(buyer, BODY), Paragraph(dates, RIGHT)]], colWidths=[WIDTH * .6, WIDTH * .4])
    for table in (header, parties):
        table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (0, -1), 0),
                                   ("RIGHTPADDING", (-1, 0), (-1, -1), 0)]))

    discounted = any(line["discount"] for line in lines)
    head = ["Désignation", "Qté", "Prix unitaire HT", *(["Remise"] if discounted else []), "TVA", "Total HT"]
    rows = [[Paragraph(f'<font color="#5C564F">{h}</font>', BODY if i == 0 else RIGHT) for i, h in enumerate(head)]]
    for line in lines:
        rows.append([Paragraph(escape(line["description"] or ""), BODY)] + [Paragraph(v, RIGHT) for v in (
            f"{line['quantity']:g}", format_money(line["unit_price"]),
            *([f"{line['discount']:g} %".replace(".", ",")] if discounted else []),
            f"{line['tax_rate']:g} %".replace(".", ","), format_money(line["total_ht"]))])
    widths = [14 * mm, 34 * mm, *([18 * mm] if discounted else []), 18 * mm, 34 * mm]
    items = Table(rows, colWidths=[WIDTH - sum(widths), *widths], repeatRows=1)
    items.setStyle(TableStyle([
        ("LINEBELOW", (0, 0), (-1, 0), 1, INK), ("LINEBELOW", (0, 1), (-1, -1), .5, LINE), ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("LEFTPADDING", (0, 0), (0, -1), 0), ("RIGHTPADDING", (-1, 0), (-1, -1), 0)]))

    paid = sum(p["amount"] for p in payments)
    left = 0 if invoice["status"] == "paid" else max(0, invoice["total_ttc"] - paid)
    sums = [("Total HT", invoice["total_ht"], RIGHT), ("TVA", invoice["total_tax"], RIGHT), ("Total TTC", invoice["total_ttc"], FINAL)]
    if paid:
        sums += [("Déjà réglé", -paid, RIGHT), ("Reste à payer", left, FINAL)]
    totals = Table([[Paragraph(label, style), Paragraph(format_money(value), style)] for label, value, style in sums],
                   colWidths=[42 * mm, 44 * mm], hAlign="RIGHT")
    totals.setStyle(TableStyle([("LINEABOVE", (0, 2), (-1, 2), 1, INK), ("RIGHTPADDING", (-1, 0), (-1, -1), 0),
                                ("TEXTCOLOR", (0, 0), (-1, -1), INK)]))

    closing = [Spacer(1, 10), totals]
    if invoice["status"] == "paid":
        closing.append(Paragraph('<font color="#0C6B3C"><b>Facture réglée. Merci.</b></font>', RIGHT))
    if invoice["notes"]:
        closing += [Spacer(1, 14), Paragraph(escape(invoice["notes"]).replace("\n", "<br/>"), BODY)]
    signatures = Table([[Paragraph("Signature du client", SMALL), "", Paragraph("Cachet et signature du vendeur", SMALL)]],
                       colWidths=[WIDTH * .42, WIDTH * .16, WIDTH * .42])
    signatures.setStyle(TableStyle([("LINEABOVE", (0, 0), (0, 0), .5, MUTED), ("LINEABOVE", (2, 0), (2, 0), .5, MUTED),
                                    ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
    closing += [Spacer(1, 32 * mm), signatures]

    def page(canvas, doc):
        canvas.saveState()
        canvas.setFillColor(ACCENT)
        canvas.rect(0, A4[1] - 4 * mm, A4[0], 4 * mm, stroke=0, fill=1)
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(MUTED)
        canvas.drawString(20 * mm, 11 * mm, f"{company['company_name']} · {invoice['invoice_number']}")
        canvas.drawRightString(A4[0] - 20 * mm, 11 * mm, f"Page {doc.page}")
        canvas.restoreState()

    document = SimpleDocTemplate(path, pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm, topMargin=18 * mm, bottomMargin=22 * mm,
                                 title=f"Facture {invoice['invoice_number']}", author=str(company["company_name"]))
    document.build([header, Spacer(1, 14 * mm), parties, Spacer(1, 10 * mm), items, KeepTogether(closing)],
                   onFirstPage=page, onLaterPages=page)
    return path
