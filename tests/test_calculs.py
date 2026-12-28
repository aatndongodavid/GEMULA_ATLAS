"""Chaque calcul est comparé à un résultat posé à la main."""
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from core.forecast import _soften_outliers, compute_forecast
from core.formatting import round_money
from core.intelligence import AtlasIntelligenceEngine
from core.metrics import BusinessMetricsEngine
from tests.test_engines_v4 import customer, invoice

WEEK = np.array([1.3, 0.9, 0.8, 0.9, 1.6, 1.0, 0.0])


def sales(days=180, noise=0.0, seed=0):
    index = pd.date_range("2026-01-05", periods=days)
    values = 100_000 * WEEK[index.day_of_week] * np.random.default_rng(seed).lognormal(0, noise, days)
    return pd.Series(values, index=index)


def pay(app, inv, amount, day):
    app.db.execute("INSERT INTO payments (invoice_id, payment_date, amount, method) VALUES (?, ?, ?, 'Espèces')",
                   (inv, day.isoformat(), amount))
    app.db.commit()


@pytest.mark.parametrize("value, currency, expected", [
    (4542.5, "XAF", 4543), (4543.5, "XAF", 4544), (0.5, "XAF", 1), (1.005, "EUR", 1.01), (2.675, "EUR", 2.68), (10, "EUR", 10)])
def test_arrondi_commercial(value, currency, expected):
    assert round_money(value, currency) == expected


def health(growth):
    engine = BusinessMetricsEngine(None, None)
    engine.has_previous_period = lambda: True
    engine.get_growth_percentage = lambda: growth
    engine.get_inventory_stress = lambda: 0
    engine.get_unpaid_ratio = lambda: 0
    engine.get_cash_flow_stability = engine.get_sales_volatility = lambda: 100
    return engine.get_business_health_score()


def test_note_de_sante_suit_les_ventes():
    assert health(10) == 100
    assert health(0) == 94
    assert health(-20) == 82
    assert health(-60) == 65


def test_ventes_futures_encaissees_apres_le_delai(app):
    """90 jours à 900 par jour, payés 30 jours après : rien de nouveau n'arrive avant le 31e jour."""
    cid = customer(app)
    for n in range(90):
        inv = invoice(app, cid, 900, issued=-n, due=-n + 30)
        if n >= 30:
            pay(app, inv, 900, date.today() - timedelta(days=n - 30))
    engine = app.invoice_engine
    assert engine.daily_sales_average() == pytest.approx(900)
    assert engine.payment_delay() == 30
    flow = engine.cash_flow_projection(4)
    expected = dict.fromkeys(flow["month"], 0)
    day = date.today() + timedelta(days=31)
    while day.isoformat()[:7] in expected:
        expected[day.isoformat()[:7]] += 720
        day += timedelta(days=1)
    assert flow["estimated"].tolist() == pytest.approx(list(expected.values()))
    assert flow["due"].sum() == pytest.approx(30 * 900)


def test_activite_recente_pas_diluee_sur_trois_mois(app):
    cid = customer(app)
    for n in range(10):
        invoice(app, cid, 100, issued=-n, due=30)
    assert app.invoice_engine.daily_sales_average() == pytest.approx(100)


def test_marge_tient_compte_des_remises(app):
    app.db.execute("INSERT INTO products (code, name, unit_price, cost_price) VALUES ('M', 'Marge', 100, 60)")
    product, cid = app.db.cursor.lastrowid, customer(app)
    for issued, amount in ((-40, 100), (-5, 70)):
        inv = invoice(app, cid, amount, issued=issued, due=30)
        app.db.execute("DELETE FROM invoice_lines WHERE invoice_id = ?", (inv,))
        app.db.execute("INSERT INTO invoice_lines (invoice_id, product_id, description, quantity, unit_price, total_ht)"
                       " VALUES (?, ?, 'Marge', 1, 100, ?)", (inv, product, amount))
    app.db.commit()
    assert "14,3 %" in AtlasIntelligenceEngine(app.db, app).check_margin_decline()


def test_prevision_exacte_sur_une_semaine_parfaitement_reguliere():
    series = sales()
    result = compute_forecast(series, 28)
    assert result["total"] == pytest.approx(series.iloc[-28:].sum(), rel=0.03)
    assert result["check"]["error_pct"] < 3
    assert sum(m["weight"] for m in result["expert"]["ranking"]) == pytest.approx(1)


def test_vente_exceptionnelle_ne_gonfle_pas_la_prevision():
    series = sales(noise=0.3)
    normal = compute_forecast(series, 30)["total"]
    series.iloc[-10] *= 15
    result = compute_forecast(series, 30)
    assert result["softened"] == [series.index[-10].date().isoformat()]
    assert result["total"] == pytest.approx(normal, rel=0.25)


def test_activite_irreguliere_pas_rabotee():
    rng = np.random.default_rng(3)
    series = pd.Series(np.where(rng.random(180) < 0.2, rng.lognormal(13, 0.8, 180), 0), index=pd.date_range("2026-01-05", periods=180))
    assert (_soften_outliers(series) == series).all()
