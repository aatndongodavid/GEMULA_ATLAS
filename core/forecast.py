"""
core/forecast.py
~~~~~~~~~~~~~~~~
Prévision des ventes journalières.

Deux références simples et trois SARIMA à cycle hebdomadaire rejouent plusieurs périodes passées sans les voir.
La prévision est leur moyenne, où chacun pèse selon sa précision : choisir un seul gagnant sur une seule
période reviendrait à suivre la chance. La fourchette reprend les écarts constatés sur ces mêmes périodes.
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
FOLDS = 4
MIN_DAYS = 42
MIN_ACTIVE_DAYS = 10
DRAWS = 400
WEEK = 7
METRICS = {
    "revenue": ("SUM(i.total_ttc)", ""),
    "quantity": ("SUM(il.quantity)", "JOIN invoice_lines il ON il.invoice_id = i.id"),
}
SARIMA = [((1, 0, 1), (1, 0, 1, WEEK)), ((0, 1, 1), (0, 1, 1, WEEK)), ((0, 1, 1), (1, 0, 1, WEEK))]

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


def _soften_outliers(series: pd.Series) -> pd.Series:
    """Ramène une vente exceptionnelle (chantier unique, erreur de saisie) au plafond des ventes habituelles.

    L'écart est mesuré en logarithme : une activité naturellement irrégulière n'est donc pas rabotée.
    """
    logs = np.log(series[series > 0])
    middle = logs.median()
    spread = max(1.4826 * (logs - middle).abs().median(), 0.25)
    return series.clip(upper=float(np.exp(middle + 4 * spread)))


def _mean_draws(train, steps, rng):
    recent = train.values[-28:]
    return recent.mean() + rng.choice(recent - recent.mean(), size=(steps, DRAWS)), None


def _weekday_draws(train, steps, rng):
    """Forme de la semaine sur 12 semaines, niveau des 4 dernières."""
    recent = train.iloc[-84:]
    means = recent.groupby(recent.index.day_of_week).mean().reindex(range(WEEK), fill_value=recent.mean())
    level = train.iloc[-28:].mean() / (means.mean() or 1.0)
    fitted = means * level
    last = train.iloc[-28:]
    residuals = last.values - fitted.loc[last.index.day_of_week].values
    days = pd.date_range(train.index[-1] + timedelta(days=1), periods=steps).day_of_week
    return fitted.loc[days].values[:, None] + rng.choice(residuals, size=(steps, DRAWS)), None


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
    yield "Semaine type au niveau récent", _weekday_draws
    for order, seasonal in SARIMA:
        yield f"SARIMA {order} × {seasonal}", _sarima_draws(order, seasonal)


def _usable(draws, train) -> bool:
    return bool(np.isfinite(draws).all() and np.abs(draws.mean(axis=1)).max() <= 10 * max(train.max(), 1))


def _simulate(draw, train, steps):
    """Tirages d'un modèle, ou None s'il ne sait pas traiter ces ventes."""
    try:
        draws, fit = draw(train, steps, np.random.default_rng(0))
    except (ValueError, np.linalg.LinAlgError):
        return None
    if not _usable(draws, train):
        return None
    # Pas de vente négative, sans pour autant gonfler la moyenne
    center, draws = draws.mean(axis=1, keepdims=True).clip(min=0), draws.clip(min=0)
    return draws * center / np.maximum(draws.mean(axis=1, keepdims=True), 1e-9), fit


def _backtest(series: pd.Series) -> tuple[dict, list]:
    """Rejoue le passé : à plusieurs dates, chaque modèle prévoit la suite sans la voir."""
    length = 28 if len(series) >= 28 + MIN_DAYS else HOLDOUT
    cuts = [len(series) - length - i * HOLDOUT for i in range(FOLDS)]
    cuts = [cut for cut in cuts if cut >= WEEK * 4]
    means: dict = {}
    for name, draw in _candidates():
        runs = [_simulate(draw, series.iloc[:cut], length) for cut in cuts]
        if all(runs):
            means[name] = [run[0].mean(axis=1) for run in runs]
    return means, [series.values[cut:cut + length] for cut in cuts]


def _weights(means: dict, actuals: list) -> tuple[dict, dict]:
    """Un modèle pèse d'autant plus qu'il s'est peu trompé, par jour comme sur le total de la période."""
    daily = {n: float(np.mean([np.abs(p - a).mean() for p, a in zip(ps, actuals)])) for n, ps in means.items()}
    total = {n: float(np.mean([abs(p.sum() - a.sum()) / len(a) for p, a in zip(ps, actuals)])) for n, ps in means.items()}
    # Plancher : un modèle sans la moindre erreur ne doit ni diviser par zéro, ni écraser tous les autres
    floor = 0.01 * float(np.mean([a.mean() for a in actuals])) or 1.0
    best_daily = max(min(daily.values()), floor)
    best_total = max(min(total.values()), best_daily * 0.1)
    raw = {n: max(daily[n] / best_daily + total[n] / best_total, 1.0) ** -2.0 for n in means}
    scale = sum(raw.values())
    return {n: w / scale for n, w in raw.items()}, daily


def compute_forecast(series: pd.Series, horizon: int) -> dict:
    active = int((series > 0).sum())
    if len(series) < MIN_DAYS or active < MIN_ACTIVE_DAYS:
        return {"ready": False, "days": len(series), "days_needed": MIN_DAYS,
                "active_days": active, "active_needed": MIN_ACTIVE_DAYS}

    clean = _soften_outliers(series)
    means, actuals = _backtest(clean)
    weights, daily_errors = _weights(means, actuals)

    rng = np.random.default_rng(1)
    parts, fits = [], {}
    for name, draw in _candidates():
        run = _simulate(draw, clean, horizon) if name in weights else None
        if run:
            parts.append((name, run[0]))
            fits[name] = run[1]
    share = np.array([weights[name] for name, _ in parts])
    share /= share.sum()
    # Prévision : moyenne pondérée des modèles. Fourchette : tirages mélangés dans les mêmes proportions
    counts = np.round(share * DRAWS * 5).astype(int)
    draws = np.concatenate([part[:, rng.integers(DRAWS, size=n)] for (_, part), n in zip(parts, counts)], axis=1)

    # Le niveau des ventes peut glisser : l'incertitude ajoutée est celle constatée en rejouant le passé
    blended = [sum(weights[n] * means[n][k] for n in means) for k in range(len(actuals))]
    misses = [(a.sum() - p.sum()) / max(p.sum(), 1e-9) for p, a in zip(blended, actuals)]
    drift = float(np.clip(np.sqrt(np.mean(np.square(misses))), 0.05, 0.6)) * max(1.0, horizon / len(actuals[0])) ** 0.5
    level = np.maximum(0, 1 + drift * rng.standard_normal(draws.shape[1]))
    draws = draws * level
    center = np.average([part.mean(axis=1) for _, part in parts], axis=0, weights=share)
    low, high = np.quantile(draws, [0.1, 0.9], axis=1)
    totals = draws.sum(axis=0)

    name = max(weights, key=weights.get)
    ranking = sorted(((e, n) for n, e in daily_errors.items()), key=lambda r: r[0])
    predicted_total, actual_total = float(blended[0].sum()), float(actuals[0].sum())
    gaps = [abs(p.sum() - a.sum()) / a.sum() * 100 for p, a in zip(blended, actuals) if a.sum()]
    future = pd.date_range(series.index[-1] + timedelta(days=1), periods=horizon)
    weekday = series.groupby(series.index.day_of_week).mean()
    return {
        "ready": True,
        "history": [{"day": d.date().isoformat(), "value": float(v)} for d, v in series.items()],
        "forecast": [{"day": d.date().isoformat(), "value": float(m), "low": float(min(a, m)), "high": float(max(b, m))}
                     for d, m, a, b in zip(future, center, low, high)],
        "total": float(center.sum()),
        "total_low": float(np.quantile(totals, 0.1)),
        "total_high": float(np.quantile(totals, 0.9)),
        "previous_total": float(series.iloc[-horizon:].sum()) if len(series) >= horizon else None,
        "horizon": horizon,
        "softened": [d.date().isoformat() for d in series.index[series > clean]],
        "check": {"days": len(actuals[0]), "periods": len(actuals), "predicted": predicted_total, "actual": actual_total,
                  "error_pct": float(np.mean(gaps)) if gaps else None},
        "weekday": [float(weekday.get(i, 0)) for i in range(7)],
        "expert": _expert(clean, name, fits.get(name), ranking, weights),
    }


def _expert(series, name, fit, ranking, weights) -> dict:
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
        "ranking": [{"model": n, "mae": e, "weight": weights[n]} for e, n in ranking],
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
