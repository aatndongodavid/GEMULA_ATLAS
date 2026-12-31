"""Commandes conseillées : prévision par produit, date limite et quantité."""
from datetime import date, timedelta

import numpy as np
import pytest

from core.reorder import forecast_product, load_history, order_plan, order_plans
from tests.test_engines_v4 import customer

TODAY = date(2026, 6, 15)  # un lundi


@pytest.fixture
def shop(app):
    cid, counter = customer(app), iter(range(1, 10_000))

    def product(stock, low=0, high=None, active=1):
        n = next(counter)
        app.db.execute("INSERT INTO products (code, name, unit_price, current_stock, min_stock, max_stock, active)"
                       " VALUES (?, ?, 100, ?, ?, ?, ?)", (f"P{n}", f"Produit {n}", stock, low, high, active))
        return app.db.cursor.lastrowid

    def sell(pid, quantity, days_ago, status="sent"):
        day = (TODAY - timedelta(days=days_ago)).isoformat()
        app.db.execute("INSERT INTO invoices (invoice_number, customer_id, invoice_date, due_date, total_ht, total_tax,"
                       " total_ttc, status) VALUES (?, ?, ?, ?, 0, 0, 0, ?)", (f"F{next(counter)}", cid, day, day, status))
        app.db.execute("INSERT INTO invoice_lines (invoice_id, product_id, description, quantity, unit_price, total_ht)"
                       " VALUES (?, ?, 'x', ?, 0, 0)", (app.db.cursor.lastrowid, pid, quantity))

    def move(pid, kind, quantity, days_ago):
        app.db.execute("INSERT INTO stock_movements (product_id, movement_type, quantity, created_at) VALUES (?, ?, ?, ?)",
                       (pid, kind, quantity, f"{TODAY - timedelta(days=days_ago)} 12:00:00"))

    shop = type("Shop", (), {})()
    shop.db, shop.product, shop.sell, shop.move = app.db, product, sell, move
    shop.plan = lambda pid, delay=7, cover=30, **k: order_plans(app.db, delay, cover, TODAY, **k)[pid]
    return shop


def regular(shop, stock, per_day=10, days=100, **kw):
    pid = shop.product(stock, **kw)
    for n in range(1, days + 1):
        shop.sell(pid, per_day, n)
    return pid


def test_ventes_regulieres_date_et_quantite(shop):
    """10 par jour, 200 en stock : 20 jours de stock, 370 ventes à couvrir en 7 + 30 jours."""
    plan = shop.plan(regular(shop, 200))
    assert plan["days_left"] == 20
    assert plan["stockout_on"] == (TODAY + timedelta(days=21)).isoformat()
    assert plan["expected"] == 370
    assert plan["suggested"] == 370 + plan["reserve"] - 200
    # La réserve avance la date limite : jamais après 20 - 7 jours
    assert TODAY < date.fromisoformat(plan["order_by"]) <= TODAY + timedelta(days=13)
    assert not plan["to_order"]


def test_commande_urgente_sans_seuil_fixe(shop):
    plan = shop.plan(regular(shop, 60))
    assert plan["to_order"] and plan["order_by"] == TODAY.isoformat()


def test_a_prevoir_dans_la_semaine(shop):
    plan = shop.plan(regular(shop, 140))
    assert plan["soon"] and not plan["to_order"]


def test_delai_plus_long_commande_plus_tot(shop):
    pid = regular(shop, 300)
    short, long = shop.plan(pid, delay=3), shop.plan(pid, delay=20)
    assert long["order_by"] < short["order_by"] and long["suggested"] > short["suggested"]


def test_semaine_type_du_produit(shop):
    """Vendu le vendredi seulement : 100 en stock suffisent pour les deux prochains vendredis, pas pour le troisième."""
    pid = shop.product(100)
    for n in range(1, 170):
        if (TODAY - timedelta(days=n)).weekday() == 4:
            shop.sell(pid, 50, n)
    plan = shop.plan(pid)
    assert date.fromisoformat(plan["stockout_on"]).weekday() == 4


def test_jours_de_rupture_ecartes(shop):
    """20 jours sans stock ne font pas baisser la demande estimée."""
    pid = shop.product(500)
    shop.move(pid, "in", 940, 120)
    for n in range(119, 25, -1):        # vendu jusqu'à la rupture, 26 jours avant aujourd'hui
        shop.sell(pid, 10, n)
        shop.move(pid, "out", 10, n)
    shop.move(pid, "in", 550, 6)
    for n in range(5, 0, -1):
        shop.sell(pid, 10, n)
        shop.move(pid, "out", 10, n)
    ids, sales = load_history(shop.db, TODAY)
    row = sales[ids.index(pid)]
    assert np.isnan(row[-25:-6]).all() and not np.isnan(row[-5:]).any()
    assert shop.plan(pid)["expected"] == pytest.approx(370, rel=0.03)


def test_inventaire_ne_remonte_pas_plus_loin(shop):
    """Avant un inventaire le niveau est inconnu : aucun jour n'est écarté à tort."""
    pid = regular(shop, 0)
    shop.move(pid, "adjustment", 0, 0)
    ids, sales = load_history(shop.db, TODAY)
    assert not np.isnan(sales[ids.index(pid)][-100:]).any()
    assert shop.plan(pid)["to_order"]


def test_ventes_rares_gardent_la_regle_du_seuil(shop):
    pid = shop.product(3, low=5)
    for n in (10, 60, 90):
        shop.sell(pid, 2, n)
    plan = shop.plan(pid)
    assert not plan["forecast"] and plan["to_order"]
    assert plan["suggested"] == 5 + 5 - 3
    assert plan["days_left"] is None and plan["order_by"] is None


def test_seuil_fixe_reste_respecte(shop):
    plan = shop.plan(regular(shop, 280, low=300))
    assert plan["to_order"] and plan["reserve"] == 300
    assert plan["suggested"] == 370 + 300 - 280


def test_maximum_jamais_depasse_a_la_livraison(shop):
    """100 en stock, 70 vendus avant la livraison : il en reste 30, donc 170 au plus pour un maximum de 200."""
    assert shop.plan(regular(shop, 100, high=200))["suggested"] == 170


def test_brouillons_et_produits_archives_ignores(shop):
    pid = regular(shop, 1000)
    before = shop.plan(pid)
    shop.sell(pid, 5000, 3, status="draft")
    assert shop.plan(pid) == before
    archived = shop.plan(regular(shop, 0, low=5, active=0))
    assert not archived["to_order"] and not archived["soon"]


def test_produit_sans_vente_ni_seuil(shop):
    plan = shop.plan(shop.product(0))
    assert not plan["to_order"] and plan["suggested"] == 0


def test_projection_jour_par_jour(shop):
    pid = regular(shop, 200)
    points = shop.plan(pid, detail=pid)["projection"]
    assert [round(p["stock"]) for p in points[:3]] == [200, 190, 180]
    assert points[0]["day"] == TODAY.isoformat() and points[-1]["stock"] == 0
    assert all(p["careful"] <= p["stock"] for p in points)


def test_reserve_suffisante_neuf_fois_sur_dix():
    """Demande simulée dont on connaît la suite : la réserve promise à 90 % tient sa promesse."""
    week = np.array([1.3, 1, .9, 1, 1.5, 1.1, 0])
    week, enough = week / week.mean(), []
    for seed in range(200):
        rng = np.random.default_rng(seed)
        level = np.exp(rng.uniform(0, 3)) * np.exp(np.cumsum(rng.normal(0, .012, 217)))
        days = np.arange(217) % 7
        sold = rng.poisson(level * week[days] * rng.gamma(1.5, 1 / 1.5, 217)).astype(float)
        forecast = forecast_product(sold[:180], days[:180], week, int(days[180]))
        enough.append(sold[180:217].sum() <= forecast["careful"][36])
    assert 0.83 <= np.mean(enough) <= 0.97


def test_delai_nul_et_stock_enorme():
    forecast = {"mean": np.arange(1, 121) * 10.0, "careful": np.arange(1, 121) * 12.0}
    assert order_plan(0, 0, None, 0, forecast, TODAY, 0, 30)["suggested"] == 360
    huge = order_plan(9000, 0, None, 0, forecast, TODAY, 7, 30)
    assert huge["order_by"] is None and huge["suggested"] == 0 and not huge["to_order"]


def test_seuil_fixe_avance_la_date(shop):
    """1 000 en stock et un seuil de 950 : le seuil est atteint dans 5 jours, bien avant la rupture."""
    plan = shop.plan(regular(shop, 1000, low=950))
    assert plan["order_by"] == (TODAY + timedelta(days=5)).isoformat()
    assert plan["soon"] and not plan["to_order"]
