"""L'API : connexion, droits par rôle, saisies et exports."""
from __future__ import annotations

import io
import sqlite3
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from config import AtlasConfig
from core.forecast import compute_forecast
from server import create_app
from server.routes import auth
from utils import demo

NEW = "nouveau-secret"


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(AtlasConfig, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(AtlasConfig, "DB_FILE", str(tmp_path / "t.db"))
    monkeypatch.setattr(AtlasConfig, "CONFIG_FILE", str(tmp_path / "settings.json"))
    monkeypatch.setattr(AtlasConfig, "UPLOADS_DIR", str(tmp_path / "uploads"))
    monkeypatch.setattr(AtlasConfig, "settings", {**AtlasConfig.settings, "currency": "XAF"})
    auth._failures.clear()
    return create_app()


@pytest.fixture
def admin(app):
    client = TestClient(app)
    assert client.post("/api/login", json={"username": "admin", "password": "admin"}).status_code == 200
    assert client.post("/api/password", json={"current": "admin", "new": NEW}).status_code == 200
    return client


def member(app, admin, role):
    body = {"username": role, "full_name": role, "role": role, "password": "provisoire"}
    assert admin.post("/api/users", json=body).status_code == 201
    client = TestClient(app)
    client.post("/api/login", json={"username": role, "password": "provisoire"})
    assert client.post("/api/password", json={"current": "provisoire", "new": NEW}).status_code == 200
    return client


def product(client, code="P1", stock=10):
    return client.post("/api/products", json={"code": code, "name": code, "unit_price": 1000, "min_stock": 5,
                                              "initial_stock": stock})


def customer(client):
    return client.post("/api/customers", json={"code": "C1", "name": "Client & <Fils>"}).json()["id"]


def sale(client, quantity=2, **extra):
    pid, cid = product(client).json()["id"], customer(client)
    line = {"product_id": pid, "description": "P1", "quantity": quantity, "unit_price": 1000, "tax_rate": 19.25}
    return client.post("/api/invoices", json={"customer_id": cid, "lines": [line], **extra})


GETS = ["/api/dashboard", "/api/counts", "/api/search?q=ab", "/api/products", "/api/products/1", "/api/products.csv",
        "/api/customers", "/api/customers/1", "/api/customers.csv", "/api/invoices", "/api/invoices/1",
        "/api/invoices/1/pdf", "/api/invoices.csv", "/api/forecast", "/api/cashflow", "/api/monthly",
        "/api/report.pdf", "/api/logo"]
ADMIN_GETS = ["/api/users", "/api/activity", "/api/settings", "/api/backup"]


@pytest.mark.parametrize("path", GETS + ADMIN_GETS + ["/api/me"])
def test_rien_sans_connexion(app, path):
    assert TestClient(app).get(path).status_code == 401


def test_mot_de_passe_usine_bloque_tout(app):
    client = TestClient(app)
    client.post("/api/login", json={"username": "admin", "password": "admin"})
    assert client.get("/api/me").json()["user"]["must_change_password"] == 1
    assert client.get("/api/dashboard").status_code == 403
    assert client.post("/api/password", json={"current": "admin", "new": "court"}).status_code == 400


def test_essais_limites(app):
    client = TestClient(app)
    codes = [client.post("/api/login", json={"username": "admin", "password": "x"}).status_code for _ in range(6)]
    assert codes == [401] * 5 + [429]


def test_ancienne_empreinte_renforcee(app):
    db = sqlite3.connect(AtlasConfig.DB_FILE)
    db.execute("UPDATE users SET password_hash = '8c6976e5b5410415bde908bd4dee15dfb167a9c873fc4bb8a81f6f2ab448a918'")
    db.commit()
    assert TestClient(app).post("/api/login", json={"username": "admin", "password": "admin"}).status_code == 200
    assert db.execute("SELECT password_hash FROM users").fetchone()[0].startswith("pbkdf2")
    db.close()


def test_autre_site_refuse(app, admin):
    assert admin.post("/api/logout", headers={"Origin": "https://exemple.com"}).status_code == 403
    assert TestClient(app, base_url="http://exemple.com").get("/").status_code == 400


@pytest.mark.parametrize("role,stock,sell", [("manager", 201, 201), ("commercial", 403, 201), ("stock_manager", 201, 403)])
def test_droits_par_role(app, admin, role, stock, sell):
    client = member(app, admin, role)
    assert product(client).status_code == stock
    assert client.post("/api/customers", json={"code": "C9", "name": "X"}).status_code == sell
    assert sale(admin).status_code == 201 if stock == 403 else True
    for path in ADMIN_GETS:
        assert client.get(path).status_code == 403
    if sell == 403:
        assert client.post("/api/invoices/1/payments", json={"amount": 1, "method": "Espèces"}).status_code == 403
        assert client.post("/api/invoices", json={"customer_id": 1, "lines": [
            {"description": "x", "quantity": 1, "unit_price": 1}]}).status_code == 403
    if stock == 403:
        assert client.post("/api/products/1/movements", json={"type": "in", "quantity": 1}).status_code == 403


def test_vente_complete(admin):
    created = sale(admin)
    assert created.status_code == 201
    invoice = admin.get(f"/api/invoices/{created.json()['id']}").json()
    assert (invoice["total_ht"], invoice["total_tax"], invoice["total_ttc"]) == (2000, 385, 2385)
    assert admin.get("/api/products/1").json()["current_stock"] == 8
    pay = "/api/invoices/1/payments"
    assert admin.post(pay, json={"amount": 385, "method": "Espèces"}).json()["status"] == "partial"
    assert admin.get("/api/customers/1").json()["balance"] == 2000
    refused = admin.post(pay, json={"amount": 2001, "method": "Espèces"})
    assert refused.status_code == 400 and "reste à payer" in refused.json()["detail"]
    assert admin.post(pay, json={"amount": 2000, "method": "Mobile Money"}).json()["status"] == "paid"
    assert admin.get("/api/invoices?status=paid").json()["count"] == 1


def test_stock_insuffisant_n_enregistre_rien(admin):
    assert sale(admin, quantity=11).status_code == 400
    assert admin.get("/api/invoices").json()["count"] == 0
    assert admin.get("/api/products/1").json()["current_stock"] == 10


@pytest.mark.parametrize("extra", [{"invoice_date": "2026-02-31"}, {"invoice_date": "2026-05-02", "due_date": "2026-05-01"}])
def test_dates_invalides(admin, extra):
    assert sale(admin, **extra).status_code == 400


def test_saisies_invalides(admin):
    assert product(admin).status_code == 201
    assert product(admin).status_code == 409
    assert admin.post("/api/products", json={"code": "N", "name": "N", "unit_price": -1}).status_code == 422
    assert admin.get("/api/products/999").status_code == 404
    assert admin.post("/api/products/999/movements", json={"type": "in", "quantity": 1}).status_code == 400


def test_toujours_un_administrateur(app, admin):
    body = {"full_name": "A", "role": "manager", "active": True}
    assert admin.put("/api/users/1", json=body).status_code == 400
    client = member(app, admin, "manager")
    admin.put("/api/users/2", json={**body, "active": False})
    assert client.get("/api/dashboard").status_code == 401


def test_exports(admin):
    sale(admin, notes="Remise <10% & merci")
    assert admin.get("/api/invoices/1/pdf").content[:4] == b"%PDF"
    assert admin.get("/api/report.pdf").content[:4] == b"%PDF"
    admin.post("/api/customers", json={"code": "C2", "name": "=1+1"})
    assert "'=1+1" in admin.get("/api/customers.csv").text
    assert admin.get("/api/backup").content[:15] == b"SQLite format 3"


def test_reglages_et_logo(admin):
    from PIL import Image

    values = admin.get("/api/settings").json()
    values.pop("has_logo")
    assert admin.put("/api/settings", json={**values, "company_name": "Ma Boutique"}).status_code == 200
    assert admin.get("/api/me").json()["settings"]["company_name"] == "Ma Boutique"
    assert admin.put("/api/logo", content=b"<svg/>").status_code == 400
    buffer = io.BytesIO()
    Image.new("RGB", (20, 10), "red").save(buffer, "PNG")
    assert admin.put("/api/logo", content=buffer.getvalue()).status_code == 200
    assert admin.get("/api/logo").status_code == 200


def test_base_vide(admin):
    data = admin.get("/api/dashboard").json()
    assert data["has_sales"] is False and data["kpis"]["growth"] is None
    assert admin.get("/api/forecast").json()["ready"] is False


def test_prevision_retrouve_un_cycle_hebdomadaire():
    index = pd.date_range(end=date.today() - timedelta(days=1), periods=120)
    pattern = np.array([100, 80, 80, 90, 200, 50, 0.0])
    noise = np.random.default_rng(1).normal(0, 5, 120)
    series = pd.Series(np.maximum(0, pattern[index.day_of_week] + noise * (index.day_of_week != 6)), index=index)
    result = compute_forecast(series, 28)
    assert result["ready"] and result["total"] == pytest.approx(2400, rel=0.1)
    assert result["total_low"] <= result["total"] <= result["total_high"]
    days = {pd.Timestamp(d["day"]).day_of_week: d["value"] for d in result["forecast"][:7]}
    assert days[4] > days[0] > days[6]


def test_demonstration_coherente(app, admin):
    db = sqlite3.connect(AtlasConfig.DB_FILE)
    db.close()
    demo.prepare_demo()
    client = TestClient(app)
    assert client.post("/api/login", json={"username": "admin", "password": demo.PASSWORD}).status_code == 200
    data = client.get("/api/dashboard").json()
    assert data["to_remind"] and len(data["to_order"]) >= 3
    urgent = [p for p in data["to_order"] if p["plan"]["to_order"]]
    assert client.get("/api/counts").json()["stock"] == len(urgent) >= 3
    assert all(p["current_stock"] >= 0 for p in client.get("/api/products").json())
