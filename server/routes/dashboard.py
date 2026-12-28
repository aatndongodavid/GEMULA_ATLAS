from __future__ import annotations

import re
from datetime import date, timedelta

from fastapi import APIRouter

from config import AtlasConfig
from server.common import rows
from server.context import Member
from server.routes.stock import LOW_STOCK, reorder_quantities

router = APIRouter()


def overdue(ctx) -> list[dict]:
    today = date.today()
    result = []
    for r in ctx.db.fetch_all("""
        SELECT i.id, i.invoice_number, i.due_date, i.total_ttc, c.name AS customer_name, c.phone, c.email,
               i.total_ttc - IFNULL((SELECT SUM(amount) FROM payments WHERE invoice_id = i.id), 0) AS remaining
        FROM invoices i JOIN customers c ON c.id = i.customer_id
        WHERE i.status IN ('sent', 'partial') AND i.due_date < ? ORDER BY i.due_date
    """, (today.isoformat(),)):
        result.append({**dict(r), "days_late": (today - date.fromisoformat(r["due_date"])).days})
    return result


@router.get("/counts")
def counts(ctx: Member):
    """Compteurs du menu."""
    return {
        "stock": ctx.db.fetch_one(f"SELECT COUNT(*) n FROM products WHERE {LOW_STOCK}")["n"],
        "invoices": ctx.db.fetch_one("SELECT COUNT(*) n FROM invoices WHERE status IN ('sent','partial') AND due_date < ?",
                                     (date.today().isoformat(),))["n"],
    }


@router.get("/dashboard")
def dashboard(ctx: Member):
    metrics, intelligence = ctx.metrics, ctx.intelligence_engine
    late = overdue(ctx)
    delay = int(AtlasConfig.settings.get("reminder_delay", 7))
    today = date.today()
    start = today - timedelta(days=29)
    by_day = {r["day"]: r for r in ctx.db.fetch_all("""
        SELECT invoice_date AS day, SUM(total_ttc) AS issued FROM invoices
        WHERE status != 'draft' AND invoice_date BETWEEN ? AND ? GROUP BY invoice_date
    """, (start.isoformat(), today.isoformat()))}
    received = {r["day"]: r["amount"] for r in ctx.db.fetch_all("""
        SELECT payment_date AS day, SUM(amount) AS amount FROM payments
        WHERE payment_date BETWEEN ? AND ? GROUP BY payment_date
    """, (start.isoformat(), today.isoformat()))}
    days = [(start + timedelta(days=i)).isoformat() for i in range(30)]
    receivable = ctx.db.fetch_one("""
        SELECT SUM(total_ttc - IFNULL((SELECT SUM(amount) FROM payments WHERE invoice_id = invoices.id), 0)) AS due
        FROM invoices WHERE status IN ('sent', 'partial')
    """)["due"] or 0
    # Les retards et le stock bas ont déjà leur propre liste
    signals = [rule() for rule in (intelligence.check_growth_decline, intelligence.check_margin_decline,
                                   intelligence.check_seasonality_campaign, intelligence.check_anomaly,
                                   intelligence.check_cashflow_risk)]
    has_sales = ctx.db.fetch_one("SELECT 1 FROM invoices WHERE status != 'draft' LIMIT 1") is not None
    return {
        "has_sales": has_sales,
        "has_products": ctx.db.fetch_one("SELECT 1 FROM products LIMIT 1") is not None,
        "has_customers": ctx.db.fetch_one("SELECT 1 FROM customers LIMIT 1") is not None,
        "to_remind": [i for i in late if i["days_late"] >= delay],
        "late_total": sum(i["remaining"] for i in late),
        "late_count": len(late),
        "reminder_delay": delay,
        "to_order": reorder_quantities(ctx),
        "signals": [re.sub(r"^[^\w(]+", "", s) for s in signals if s],
        "kpis": {
            "today": metrics.get_today_revenue(),
            "month": metrics.get_last_30_days_revenue(),
            "growth": metrics.get_growth_percentage() if metrics.has_previous_period() else None,
            "receivable": receivable,
            "health": metrics.get_business_health_score() if has_sales else None,
        },
        "chart": [{"day": d, "issued": by_day[d]["issued"] if d in by_day else 0, "received": received.get(d, 0)}
                  for d in days],
        "summary": ctx.narrative.financial_summary() if has_sales else "",
        "top_products": rows(metrics.get_top_products(5)),
        "top_customers": rows(metrics.get_top_customers(5)),
    }


@router.get("/search")
def search(q: str, ctx: Member):
    like = "%" + re.sub(r"([%_\\])", r"\\\1", q.strip()[:80]) + "%"
    if len(q.strip()) < 2:
        return {"products": [], "customers": [], "invoices": []}
    return {
        "products": rows(ctx.db.fetch_all(
            "SELECT id, code, name, current_stock FROM products WHERE active = 1 AND (name LIKE ? ESCAPE '\\'"
            " OR code LIKE ? ESCAPE '\\') ORDER BY name LIMIT 5", (like, like))),
        "customers": rows(ctx.db.fetch_all(
            "SELECT id, code, name, city FROM customers WHERE active = 1 AND (name LIKE ? ESCAPE '\\'"
            " OR code LIKE ? ESCAPE '\\' OR phone LIKE ? ESCAPE '\\') ORDER BY name LIMIT 5", (like, like, like))),
        "invoices": rows(ctx.db.fetch_all(
            "SELECT i.id, i.invoice_number, i.total_ttc, c.name AS customer_name FROM invoices i"
            " JOIN customers c ON c.id = i.customer_id WHERE i.invoice_number LIKE ? ESCAPE '\\'"
            " OR c.name LIKE ? ESCAPE '\\' ORDER BY i.id DESC LIMIT 5", (like, like))),
    }
