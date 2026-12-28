"""Non-régression des calculs corrigés en v4."""
from __future__ import annotations

from datetime import date, timedelta

import pytest

from config import AtlasConfig
from core.formatting import format_money
from core.intelligence import AtlasIntelligenceEngine
from core.invoice_payment import InvoiceEngine, PaymentEngine
from core.stock import StockEngine
from database import AtlasDatabase
from utils.security import hash_password, needs_rehash, verify_password


class App:
    def __init__(self, db):
        self.db = db
        self.current_user = {"id": 1}
        self.stock_engine = StockEngine(db, self)
        self.invoice_engine = InvoiceEngine(db, self)
        self.payment_engine = PaymentEngine(db, self)

    def log_action(self, action, details=""):
        pass


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(AtlasConfig, "DB_FILE", str(tmp_path / "t.db"))
    monkeypatch.setattr(AtlasConfig, "settings", {**AtlasConfig.settings, "currency": "€", "payment_terms": 30})
    db = AtlasDatabase()
    yield App(db)
    db.close()


def day(offset: int) -> str:
    return (date.today() + timedelta(days=offset)).isoformat()


def customer(app, code="C1", terms=None) -> int:
    app.db.execute("INSERT INTO customers (code, name, payment_terms) VALUES (?, ?, ?)", (code, code, terms))
    app.db.commit()
    return app.db.cursor.lastrowid


def invoice(app, cid, amount, issued=0, due=None) -> int:
    return app.invoice_engine.create_invoice(
        cid, [{"description": "Service", "quantity": 1, "unit_price": amount}],
        invoice_date=day(issued), due_date=day(due) if due is not None else None)


def test_trois_mois_de_hausse_ne_declenchent_pas_alerte_de_baisse(app):
    cid = customer(app)
    for offset, amount in ((-75, 100), (-45, 200), (-10, 300)):
        invoice(app, cid, amount, offset)
    assert AtlasIntelligenceEngine(app.db, app).check_growth_decline() is None


def test_trois_mois_de_baisse_declenchent_alerte(app):
    cid = customer(app)
    for offset, amount in ((-75, 300), (-45, 200), (-10, 100)):
        invoice(app, cid, amount, offset)
    assert "baisse" in AtlasIntelligenceEngine(app.db, app).check_growth_decline()


def test_projection_deduit_les_acomptes(app):
    cid = customer(app)
    app.payment_engine.record_payment(invoice(app, cid, 50, due=0), 50, "Espèces")
    app.payment_engine.record_payment(invoice(app, cid, 1000, due=0), 400, "Espèces")
    assert app.invoice_engine.cash_flow_projection(3)["due"].iloc[0] == pytest.approx(600)


def test_projection_inclut_les_retards_et_des_mois_distincts(app):
    invoice(app, customer(app), 500, issued=-100, due=-70)
    df = app.invoice_engine.cash_flow_projection(6)
    assert df["due"].iloc[0] == pytest.approx(500)
    assert df["month"].is_unique


def test_retard_compte_le_reste_du(app):
    inv = invoice(app, customer(app), 1000, issued=-60, due=-30)
    app.payment_engine.record_payment(inv, 400, "Espèces")
    row = app.invoice_engine.get_overdue_invoices()[0]
    assert row["remaining"] == pytest.approx(600)
    assert "600" in AtlasIntelligenceEngine(app.db, app).check_overdue_invoices()


def test_score_client_distingue_a_temps_et_en_retard(app):
    good, late = customer(app, "BON"), customer(app, "RETARD")
    app.payment_engine.record_payment(invoice(app, good, 100, -40, 5), 100, "Espèces")
    app.payment_engine.record_payment(invoice(app, late, 100, -40, -20), 100, "Espèces")
    assert app.invoice_engine.client_score(good) > app.invoice_engine.client_score(late)


@pytest.mark.parametrize("amount", [0, -5, float("nan"), float("inf"), 100.02])
def test_paiement_invalide_refuse(app, amount):
    inv = invoice(app, customer(app), 100)
    with pytest.raises(ValueError):
        app.payment_engine.record_payment(inv, amount, "Espèces")
    assert app.db.fetch_one("SELECT COUNT(*) n FROM payments")["n"] == 0


def test_echeance_suit_la_date_de_facture_et_le_client(app):
    inv = invoice(app, customer(app, terms=15), 100, issued=-10)
    assert app.db.fetch_one("SELECT due_date FROM invoices WHERE id=?", (inv,))["due_date"] == day(5)


def test_numerotation_ignore_les_numeros_hors_format(app):
    cid = customer(app)
    first = invoice(app, cid, 1)
    app.db.execute("INSERT INTO invoices (invoice_number, customer_id, invoice_date, due_date, total_ht, total_tax,"
                   " total_ttc) VALUES ('ANCIEN', ?, ?, ?, 1, 0, 1)", (cid, day(0), day(0)))
    app.db.commit()
    second = invoice(app, cid, 1)
    numbers = [app.db.fetch_one("SELECT invoice_number n FROM invoices WHERE id=?", (i,))["n"] for i in (first, second)]
    assert [n[-4:] for n in numbers] == ["0001", "0002"]


def test_inventaire_peut_ramener_le_stock_a_zero(app):
    app.db.execute("INSERT INTO products (code, name, unit_price, current_stock) VALUES ('P', 'P', 1, 4)")
    app.db.commit()
    assert app.stock_engine.add_movement(1, "adjustment", 0) == 0
    with pytest.raises(ValueError):
        app.stock_engine.add_movement(1, "in", 0)


def test_montants_lisibles():
    assert format_money(772609302, "XAF") == "772\u00a0609\u00a0302\u00a0XAF"
    assert format_money(1234.5, "€") == "1\u00a0234,50\u00a0€"
    assert format_money(-1500, "FCFA") == "-1\u00a0500\u00a0FCFA"


def test_mots_de_passe():
    hashed = hash_password("secret-1")
    assert verify_password("secret-1", hashed) and not verify_password("autre", hashed)
    assert hashed != hash_password("secret-1")
    legacy = "8c6976e5b5410415bde908bd4dee15dfb167a9c873fc4bb8a81f6f2ab448a918"  # sha256("admin")
    assert verify_password("admin", legacy) and needs_rehash(legacy) and not needs_rehash(hashed)


def test_admin_par_defaut_doit_changer_son_mot_de_passe(app):
    assert app.db.fetch_one("SELECT must_change_password m FROM users WHERE username='admin'")["m"] == 1
