from __future__ import annotations

from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Query

from core.forecast import get_forecast
from core.report import build_report
from server.common import send_and_delete, temporary_file
from server.context import Member

router = APIRouter()
Horizon = Annotated[int, Query(ge=7, le=90)]


@router.get("/forecast")
def forecast(ctx: Member, metric: Literal["revenue", "quantity"] = "revenue", horizon: Horizon = 30):
    return get_forecast(ctx.db, metric, horizon)


@router.get("/cashflow")
def cashflow(ctx: Member):
    return ctx.invoice_engine.cash_flow_projection(4).to_dict("records")


@router.get("/monthly")
def monthly(ctx: Member):
    """Chiffre d'affaires des 12 derniers mois, mois sans vente compris."""
    today = date.today()
    index = today.year * 12 + today.month - 1
    months = [f"{i // 12}-{i % 12 + 1:02d}" for i in range(index - 11, index + 1)]
    data = {r["month"]: r["total"] for r in ctx.db.fetch_all("""
        SELECT strftime('%Y-%m', invoice_date) AS month, SUM(total_ttc) AS total FROM invoices
        WHERE status != 'draft' AND invoice_date >= ? GROUP BY month
    """, (months[0] + "-01",))}
    return [{"month": m, "total": data.get(m, 0)} for m in months]


@router.get("/report.pdf")
def report(ctx: Member, horizon: Horizon = 30):
    path = build_report(ctx, get_forecast(ctx.db, "revenue", horizon), temporary_file(".pdf"))
    ctx.log_action("analytics_export_pdf", "Rapport d'activité exporté")
    return send_and_delete(path, f"rapport_{date.today().isoformat()}.pdf", "application/pdf")
