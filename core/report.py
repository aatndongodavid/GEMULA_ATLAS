"""
core/report.py
~~~~~~~~~~~~~~
Rapport d'activité en PDF : synthèse, trésorerie attendue et prévision des ventes.
"""
from __future__ import annotations

from datetime import datetime
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from config import AtlasConfig
from core.formatting import format_money

ORANGE = colors.HexColor("#C2410C")
LINE = colors.HexColor("#E6E5E0")


def _table(data, widths):
    table = Table(data, colWidths=widths, hAlign="LEFT", repeatRows=1)
    table.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("TEXTCOLOR", (0, 0), (-1, 0), ORANGE),
        ("FONTSIZE", (0, 0), (-1, -1), 9), ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
        ("LINEBELOW", (0, 0), (-1, -1), 0.5, LINE), ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    return table


def build_report(app, forecast: dict, path: str) -> str:
    base = getSampleStyleSheet()
    body = ParagraphStyle("AtlasBody", parent=base["Normal"], fontSize=10, leading=15, spaceAfter=6)
    title = ParagraphStyle("AtlasTitle", parent=base["Title"], fontSize=20, alignment=0, spaceAfter=2)
    heading = ParagraphStyle("AtlasHeading", parent=base["Heading2"], fontSize=13, textColor=ORANGE, spaceBefore=12)
    small = ParagraphStyle("AtlasSmall", parent=body, fontSize=8, textColor=colors.HexColor("#5F5F68"))

    def text(value):
        return Paragraph(escape(value), body)

    story = [Paragraph("Rapport d'activité", title),
             text(f"{AtlasConfig.settings['company_name']} · {datetime.now():%d/%m/%Y}"),
             Paragraph("Ventes et encaissements", heading), text(app.narrative.financial_summary()),
             Paragraph("Stock", heading), text(app.narrative.stock_summary()),
             Paragraph("Encaissements attendus", heading)]
    flow = app.invoice_engine.cash_flow_projection(4)
    story.append(_table([["Mois", "Factures émises", "Ventes estimées", "Total"]] + [
        [f"{r.month[5:]}/{r.month[:4]}", format_money(r.due), format_money(r.estimated), format_money(r.inflow)]
        for r in flow.itertuples()], [30 * mm, 45 * mm, 45 * mm, 45 * mm]))
    story.append(Spacer(1, 6))
    story.append(Paragraph(f"Prévision des ventes sur {forecast.get('horizon', 30)} jours", heading))
    if forecast["ready"]:
        story.append(text(f"Total attendu : {format_money(forecast['total'])}, probablement entre "
                          f"{format_money(forecast['total_low'])} et {format_money(forecast['total_high'])}."))
        weeks = [["Semaine du", "Ventes prévues"]]
        for i in range(0, len(forecast["forecast"]), 7):
            chunk = forecast["forecast"][i:i + 7]
            day = datetime.fromisoformat(chunk[0]["day"])
            weeks.append([f"{day:%d/%m/%Y}" + (f" ({len(chunk)} j)" if len(chunk) < 7 else ""),
                          format_money(sum(d["value"] for d in chunk))])
        story.append(_table(weeks, [45 * mm, 45 * mm]))
        story.append(Paragraph(escape("Méthode : moyenne de plusieurs modèles, dont le principal est "
                                      f"{forecast['expert']['model']}. Fourchette à 80 %."), small))
    else:
        story.append(text("Pas encore assez de ventes enregistrées pour établir une prévision."))
    SimpleDocTemplate(path, pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm, topMargin=18 * mm,
                      bottomMargin=18 * mm, title="Rapport d'activité").build(story)
    return path
