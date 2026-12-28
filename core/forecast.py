"""
core/forecast.py
~~~~~~~~~~~~~~~~
Prévision des ventes journalières.

Plusieurs modèles (deux références simples et des SARIMA à cycle hebdomadaire) sont comparés sur les
14 derniers jours, qu'ils n'ont pas vus. Le moins mauvais est gardé, même si c'est une simple moyenne :
un modèle savant qui se trompe davantage n'apporte rien.
"""
from __future__ import annotations

import inspect
import threading
import warnings
from datetime import date, timedelta

import numpy as np
import pandas as pd

from core.analytics import AtlasTimeSeriesAnalyzer

HISTORY_DAYS = 180
HOLDOUT = 14
MIN_DAYS = 42
MIN_ACTIVE_DAYS = 10
DRAWS = 400
WEEK = 7
METRICS = {
    "revenue": ("SUM(i.total_ttc)", ""),
    "quantity": ("SUM(il.quantity)", "JOIN invoice_lines il ON il.invoice_id = i.id"),
}
ORDERS = [(1, 0, 0), (1, 0, 1), (0, 1, 1), (1, 1, 1)]
SEASONAL = [None, (1, 0, 1, WEEK), (0, 1, 1, WEEK)]

_cache: dict = {}
_lock = threading.Lock()


def daily_sales(db, metric: str = "revenue") -> pd.Series:
    """Ventes par jour jusqu'à hier (la journée en cours est incomplète), zéros compris."""
    field, join = METRICS[metric]
    end = date.today() - timedelta(days=1)
    rows = db.fetch_all(f"""
        SELECT i.invoice_date AS day, {field} AS value FROM invoices i {join}
        WHERE i.status != 'draft' AND i.invoice_date > ? AND i.invoice_date <= ?
        GROUP BY i.invoice_date ORDER BY i.invoice_date
    """, ((end - timedelta(days=HISTORY_DAYS)).isoformat(), end.isoformat()))
    if not rows:
        return pd.Series(dtype=float)
    series = pd.Series([float(r["value"] or 0) for r in rows], index=pd.to_datetime([r["day"] for r in rows]))
    return series.reindex(pd.date_range(series.index[0], end, freq="D"), fill_value=0.0)


def _mean_draws(train, steps, rng):
    recent = train.values[-28:]
    return recent.mean() + rng.choice(recent - recent.mean(), size=(steps, DRAWS)), None


def _weekday_draws(train, steps, rng):
    recent = train.iloc[-56:]
    means = recent.groupby(recent.index.day_of_week).mean()
    residuals = recent.values - means.loc[recent.index.day_of_week].values
    days = pd.date_range(train.index[-1] + timedelta(days=1), periods=steps).day_of_week
    return means.loc[days].values[:, None] + rng.choice(residuals, size=(steps, DRAWS)), None


def _sarima_draws(order, seasonal):
    def draw(train, steps, rng):
        from statsmodels.tsa.statespace.sarimax import SARIMAX, SARIMAXResults

        # statsmodels 0.15 a renommé « random_state » en « rng »
        seed = "rng" if "rng" in inspect.signature(SARIMAXResults.simulate).parameters else "random_state"
        scale = train.std() or 1.0
        trend = "c" if order[1] == 0 and not (seasonal and seasonal[1]) else None
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            fit = SARIMAX(train / scale, order=order, seasonal_order=seasonal or (0, 0, 0, 0), trend=trend).fit(
                disp=False, maxiter=60)
            draws = np.asarray(fit.simulate(steps, anchor="end", repetitions=DRAWS, **{seed: rng}))
        return draws.reshape(steps, DRAWS) * scale, fit
    return draw


def _candidates():
    yield "Moyenne des 4 dernières semaines", _mean_draws
    yield "Moyenne par jour de la semaine", _weekday_draws
    for order in ORDERS:
        for seasonal in SEASONAL:
            name = f"SARIMA {order}" + (f" × {seasonal}" if seasonal else "")
            yield name, _sarima_draws(order, seasonal)


def _usable(draws, train) -> bool:
    return bool(np.isfinite(draws).all() and np.abs(draws.mean(axis=1)).max() <= 10 * max(train.max(), 1))


def compute_forecast(series: pd.Series, horizon: int) -> dict:
    active = int((series > 0).sum())
    if len(series) < MIN_DAYS or active < MIN_ACTIVE_DAYS:
        return {"ready": False, "days": len(series), "days_needed": MIN_DAYS,
                "active_days": active, "active_needed": MIN_ACTIVE_DAYS}

    train, test = series.iloc[:-HOLDOUT], series.iloc[-HOLDOUT:]
    ranking = []
    for name, draw in _candidates():
        try:
            draws, _ = draw(train, HOLDOUT, np.random.default_rng(0))
        except (ValueError, np.linalg.LinAlgError):
            continue
        if _usable(draws, train):
            predicted = draws.clip(min=0).mean(axis=1)
            ranking.append((float(np.abs(predicted - test.values).mean()), name, draw, float(predicted.sum())))
    ranking.sort(key=lambda r: r[0])

    for _error, name, draw, predicted_total in ranking:
        try:
            draws, fit = draw(series, horizon, np.random.default_rng(0))
        except (ValueError, np.linalg.LinAlgError):
            continue
        if _usable(draws, series):
            break
    else:  # la moyenne simple est toujours utilisable
        raise RuntimeError("Aucun modèle utilisable")

    draws = draws.clip(min=0)
    low, high = np.quantile(draws, [0.1, 0.9], axis=1)
    totals = draws.sum(axis=0)
    actual_total = float(test.sum())
    future = pd.date_range(series.index[-1] + timedelta(days=1), periods=horizon)
    weekday = series.groupby(series.index.day_of_week).mean()
    return {
        "ready": True,
        "history": [{"day": d.date().isoformat(), "value": float(v)} for d, v in series.items()],
        "forecast": [{"day": d.date().isoformat(), "value": float(m), "low": float(a), "high": float(b)}
                     for d, m, a, b in zip(future, draws.mean(axis=1), low, high)],
        "total": float(totals.mean()),
        "total_low": float(np.quantile(totals, 0.1)),
        "total_high": float(np.quantile(totals, 0.9)),
        "previous_total": float(series.iloc[-horizon:].sum()) if len(series) >= horizon else None,
        "horizon": horizon,
        "check": {"days": HOLDOUT, "predicted": predicted_total, "actual": actual_total,
                  "error_pct": abs(predicted_total - actual_total) / actual_total * 100 if actual_total else None},
        "weekday": [float(weekday.get(i, 0)) for i in range(7)],
        "expert": _expert(series, name, fit, ranking),
    }


def _expert(series, name, fit, ranking) -> dict:
    from statsmodels.stats.diagnostic import acorr_ljungbox
    from statsmodels.tsa.stattools import acf

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        stats = AtlasTimeSeriesAnalyzer(series).test_stationarity() if series.nunique() > 1 else {}
        correlations = acf(series, nlags=21) if series.nunique() > 1 else []
        ljung = float(acorr_ljungbox(fit.resid[WEEK:], lags=[10])["lb_pvalue"].iloc[0]) if fit else None

    def clean(value):
        return float(value) if value is not None and np.isfinite(value) else None

    return {
        "model": name,
        "aic": clean(fit.aic) if fit else None,
        "ljung_box_p": clean(ljung),
        "adf_p": clean(stats.get("adf_pvalue")),
        "kpss_p": clean(stats.get("kpss_pvalue")),
        "stationary": bool(stats.get("is_stationary", False)),
        "acf": [clean(v) for v in correlations],
        "ranking": [{"model": n, "mae": e} for e, n, _, _ in ranking[:5]],
    }


def get_forecast(db, metric: str, horizon: int) -> dict:
    """Résultat gardé en mémoire tant que les ventes n'ont pas changé."""
    series = daily_sales(db, metric)
    key = (metric, horizon)
    fingerprint = (series.index[-1] if len(series) else None, len(series), hash(series.values.tobytes()))
    with _lock:
        cached = _cache.get(key)
        if cached and cached[0] == fingerprint:
            return cached[1]
        result = compute_forecast(series, horizon)
        _cache[key] = (fingerprint, result)
        return result
