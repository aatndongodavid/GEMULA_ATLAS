"""
core/reorder.py
~~~~~~~~~~~~~~~
Prévision des ventes de chaque produit, pour savoir quand commander et combien.

Le niveau de vente est une moyenne où les jours récents comptent plus, répartie selon la semaine type.
Les jours de rupture sont écartés : un rayon vide ne veut pas dire que personne n'achète.
Un produit vendu trop rarement n'est pas prévisible : il garde la règle simple du seuil.
"""
from __future__ import annotations

import math
from datetime import date, timedelta

import numpy as np
from scipy.stats import gamma

HISTORY_DAYS = 180
MIN_DAYS = 28
MIN_ACTIVE_DAYS = 8
HALF_LIFE = 28       # une vente d'il y a 28 jours compte deux fois moins qu'une vente d'hier
LOOK_AHEAD = 120
CONFIDENCE = 0.9     # la réserve suffit 9 fois sur 10
LEVEL_DRIFT = 0.15   # glissement habituel du niveau des ventes d'un mois à l'autre
SHAPE_PRIOR = 6      # semaines d'observation avant que la semaine du produit l'emporte sur celle du magasin
WEEK = 7


def load_history(db, today: date) -> tuple[list[int], np.ndarray]:
    """Ventes par produit (lignes) et par jour (colonnes) jusqu'à hier. NaN : avant la première vente, ou en rupture."""
    start = today - timedelta(days=HISTORY_DAYS)
    stock = {r["id"]: r["current_stock"] or 0 for r in db.fetch_all("SELECT id, current_stock FROM products")}
    ids = list(stock)
    index = {product: i for i, product in enumerate(ids)}
    sales = np.zeros((len(ids), HISTORY_DAYS))
    for r in db.fetch_all("""
        SELECT il.product_id AS product, i.invoice_date AS day, SUM(il.quantity) AS sold
        FROM invoice_lines il JOIN invoices i ON i.id = il.invoice_id
        WHERE i.status != 'draft' AND il.product_id IS NOT NULL AND i.invoice_date >= ? AND i.invoice_date < ?
        GROUP BY il.product_id, i.invoice_date
    """, (start.isoformat(), today.isoformat())):
        if r["product"] in index:
            sales[index[r["product"]], (date.fromisoformat(r["day"]) - start).days] = max(0.0, r["sold"] or 0)
    known = np.cumsum(sales, axis=1) > 0
    known &= ~_out_of_stock(db, stock, index, start, today) | (sales > 0)
    return ids, np.where(known, sales, np.nan)


def _out_of_stock(db, stock: dict, index: dict, start: date, today: date) -> np.ndarray:
    """Jours commencés sans stock, retrouvés en remontant les mouvements depuis le stock actuel."""
    empty = np.zeros((len(index), HISTORY_DAYS), dtype=bool)
    level, cursor = dict(stock), dict.fromkeys(stock, HISTORY_DAYS)
    closed = set()   # avant un inventaire, le niveau n'est plus connu
    for m in db.fetch_all("""
        SELECT product_id AS product, movement_type AS kind, quantity, date(created_at, 'localtime') AS day
        FROM stock_movements WHERE created_at >= ? ORDER BY id DESC
    """, (start.isoformat(),)):
        product = m["product"]
        if product not in index or product in closed:
            continue
        column = min(max((date.fromisoformat(m["day"]) - start).days, 0), HISTORY_DAYS)
        if level[product] <= 0:
            empty[index[product], column + 1:cursor[product]] = True
        cursor[product] = min(cursor[product], column + 1)
        if m["kind"] == "adjustment":
            closed.add(product)
        else:
            level[product] += m["quantity"] if m["kind"] == "out" else -m["quantity"]
    for product in level.keys() - closed:
        if level[product] <= 0 and cursor[product] < HISTORY_DAYS:
            empty[index[product], :cursor[product]] = True
    return empty


def _shop_week(sales: np.ndarray, weekdays: np.ndarray) -> np.ndarray:
    """Semaine type du magasin : chaque produit y compte autant, quel que soit son volume."""
    level = np.nansum(sales, axis=1) / np.maximum((~np.isnan(sales)).sum(axis=1), 1)
    ratios = sales[level > 0] / level[level > 0][:, None]
    week = np.array([np.nansum(ratios[:, weekdays == d]) / max((~np.isnan(ratios[:, weekdays == d])).sum(), 1)
                     for d in range(WEEK)])
    return week / week.mean() if week.sum() else np.ones(WEEK)


def forecast_product(sales: np.ndarray, weekdays: np.ndarray, shop_week: np.ndarray, first_weekday: int,
                     days: int = LOOK_AHEAD) -> dict | None:
    """Ventes cumulées attendues et prudentes pour les jours à venir, ou None si les ventes sont trop rares."""
    known = ~np.isnan(sales)
    if known.sum() < MIN_DAYS or (sales[known] > 0).sum() < MIN_ACTIVE_DAYS:
        return None
    values, week_days = sales[known], weekdays[known]
    weights = 0.5 ** ((len(sales) - 1 - np.flatnonzero(known)) / HALF_LIFE)

    counts = np.bincount(week_days, minlength=WEEK)
    base = values.mean()
    week = (np.bincount(week_days, values, WEEK) + SHAPE_PRIOR * base * shop_week) / (counts + SHAPE_PRIOR) / base
    fitted = week[week_days]
    level = float((weights * values).sum() / max((weights * fitted).sum(), 1e-9))
    if level <= 0:
        return None

    expected = level * week[(first_weekday + np.arange(days)) % WEEK]
    mean = np.cumsum(expected)
    # Dispersion constatée d'un jour à l'autre, puis incertitude sur le niveau lui-même, qui grandit avec le temps
    model = np.maximum(level * fitted, 1e-9)
    busy = fitted > 0.02
    noise = max(1.0, float((weights * (values - model) ** 2)[busy].sum() / (weights * model)[busy].sum()))
    seen = float(weights.sum() ** 2 / (weights ** 2).sum())
    drift = LEVEL_DRIFT ** 2 * np.maximum(1.0, np.arange(1, days + 1) / 30)
    variance = noise * mean + mean ** 2 * (noise / (level * seen) + drift)
    with np.errstate(divide="ignore", invalid="ignore"):
        careful = np.where(mean > 0, gamma.ppf(CONFIDENCE, mean ** 2 / variance, scale=variance / mean), 0.0)
    return {"daily": level, "mean": mean, "careful": np.maximum.accumulate(np.maximum(careful, mean))}


def order_plan(stock: float, low: int, high: int | None, sold_30: float, forecast: dict | None,
               today: date, delay: int, cover: int) -> dict:
    """Quand commander et combien. « delay » : jours de livraison. « cover » : jours à couvrir après la livraison."""
    low = low or 0
    below = 0 < low and stock <= low
    if forecast is None:
        target = high or low + max(sold_30, low)
        return {"forecast": False, "to_order": below, "order_by": None, "stockout_on": None, "days_left": None,
                "expected": None, "reserve": None, "suggested": max(1, math.ceil(target - stock)) if below else 0}

    mean, careful = forecast["mean"], forecast["careful"]
    left = int(np.searchsorted(mean, stock + 1e-6, side="right"))
    safe = int(np.searchsorted(careful, stock + 1e-6, side="right"))   # jours couverts même si les ventes sont fortes
    margin = max(0, safe - delay) if safe < len(careful) else None
    if low:   # le seuil fixé par l'entreprise déclenche aussi la commande, s'il est atteint plus tôt
        reached = 0 if below else int(np.searchsorted(mean, stock - low - 1e-6)) + 1
        if reached <= len(mean):
            margin = reached if margin is None else min(margin, reached)
    end = min(delay + cover, len(mean)) - 1
    expected = float(mean[end])
    reserve = max(low, float(careful[end] - mean[end]))
    quantity = expected + reserve - stock
    if high:   # la livraison ne doit pas dépasser la place disponible le jour où elle arrive
        arrival = max(0.0, stock - (float(mean[delay - 1]) if delay else 0.0))
        quantity = min(quantity, high - arrival)
    suggested = max(0, math.ceil(quantity - 1e-9))
    known = left < len(mean)
    return {
        "forecast": True,
        "to_order": margin == 0 and suggested > 0,
        "order_by": (today + timedelta(days=margin)).isoformat() if margin is not None else None,
        "stockout_on": (today + timedelta(days=left + 1)).isoformat() if known else None,
        "days_left": left if known else None,
        "expected": math.ceil(expected - 1e-9),
        "reserve": math.ceil(reserve - 1e-9),
        "suggested": suggested,
    }


def order_plans(db, delay: int, cover: int, today: date | None = None, detail: int | None = None) -> dict[int, dict]:
    """Plan de commande de chaque produit. « detail » : produit dont on veut aussi le stock prévu jour par jour."""
    today = today or date.today()
    ids, sales = load_history(db, today)
    weekdays = (today.weekday() - HISTORY_DAYS + np.arange(HISTORY_DAYS)) % WEEK
    shop_week = _shop_week(sales, weekdays)
    sold_30 = np.nansum(sales[:, -30:], axis=1)
    rows = {r["id"]: r for r in db.fetch_all("SELECT id, current_stock, min_stock, max_stock, active FROM products")}
    plans = {}
    for i, product in enumerate(ids):
        row = rows[product]
        stock = row["current_stock"] or 0
        forecast = forecast_product(sales[i], weekdays, shop_week, (today.weekday() + 1) % WEEK) if row["active"] else None
        plan = order_plan(stock, row["min_stock"], row["max_stock"], float(sold_30[i]), forecast, today, delay, cover)
        plan["to_order"] = bool(plan["to_order"] and row["active"])
        plan["soon"] = bool(not plan["to_order"] and plan["order_by"] and plan["suggested"] and row["active"]
                            and plan["order_by"] <= (today + timedelta(days=WEEK)).isoformat())
        if forecast and product == detail:
            days = min(delay + cover, LOOK_AHEAD)
            plan["projection"] = [{"day": today.isoformat(), "stock": stock, "careful": stock}] + [
                {"day": (today + timedelta(days=d + 1)).isoformat(), "stock": max(0.0, float(stock - forecast["mean"][d])),
                 "careful": max(0.0, float(stock - forecast["careful"][d]))} for d in range(days)]
        plans[product] = plan
    return plans
