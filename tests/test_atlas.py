"""
tests/test_atlas.py
~~~~~~~~~~~~~~~~~~~
Tests unitaires pour Dataikos Atlas.
Lancer avec :  python main.py --test
          ou : python -m pytest tests/
"""
from __future__ import annotations
import os
import sys
import hashlib
import sqlite3
import tempfile
import unittest
from types import SimpleNamespace

import numpy as np
import pandas as pd
from matplotlib.figure import Figure

# Ajout du répertoire racine au path pour les imports relatifs
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config      import AtlasConfig
from database    import AtlasDatabase
from core.stock          import StockEngine
from core.invoice_payment import InvoiceEngine, PaymentEngine
from core.analytics       import AtlasTimeSeriesAnalyzer

class TestAtlas(unittest.TestCase):
    def setUp(self):
        self.temp_db = tempfile.NamedTemporaryFile(delete=False)
        self.temp_db.close()  # sinon Windows refuse de supprimer le fichier ensuite
        AtlasConfig.DB_FILE = self.temp_db.name
        self.db = AtlasDatabase()
        self.db.execute("INSERT INTO users (username, password_hash, full_name, role) VALUES (?, ?, ?, ?)",
                        ("test", hashlib.sha256("test".encode()).hexdigest(), "Test User", "manager"))
        self.user_id = self.db.cursor.lastrowid
        self.app = type('App', (), {'db': self.db, 'current_user': {'id': self.user_id}})()
        self.app.log_action = lambda a, d: None

    def tearDown(self):
        self.db.close()
        os.unlink(self.temp_db.name)

    def test_product_crud(self):
        self.db.execute("INSERT INTO products (code, name, unit_price) VALUES (?, ?, ?)",
                        ("TEST001", "Produit test", 10.0))
        self.db.commit()
        prod = self.db.fetch_one("SELECT * FROM products WHERE code='TEST001'")
        self.assertIsNotNone(prod)
        self.assertEqual(prod['name'], "Produit test")

    def test_stock_movement(self):
        self.db.execute("INSERT INTO products (code, name, unit_price, current_stock) VALUES (?, ?, ?, ?)",
                        ("STOCK001", "Test Stock", 5.0, 10))
        self.db.commit()
        prod_id = self.db.cursor.lastrowid

        engine = StockEngine(self.db, self.app)
        new_stock = engine.add_movement(prod_id, 'out', 3, user_id=self.user_id)
        self.assertEqual(new_stock, 7)

        mov = self.db.fetch_one("SELECT * FROM stock_movements WHERE product_id=?", (prod_id,))
        self.assertIsNotNone(mov)
        self.assertEqual(mov['quantity'], 3)

    def test_invoice_creation(self):
        self.db.execute("INSERT INTO customers (code, name) VALUES (?, ?)", ("CLI001", "Client Test"))
        self.db.commit()
        cust_id = self.db.cursor.lastrowid
        self.db.execute("INSERT INTO products (code, name, unit_price, current_stock) VALUES (?, ?, ?, ?)",
                        ("PROD001", "Article test", 10.0, 5))
        prod_id = self.db.cursor.lastrowid

        engine = InvoiceEngine(self.db, self.app)
        lines = [{'product_id': prod_id, 'description': 'Article 1', 'quantity': 2, 'unit_price': 10.0, 'tax_rate': 20.0}]
        invoice_id = engine.create_invoice(cust_id, lines)

        inv = self.db.fetch_one("SELECT * FROM invoices WHERE id=?", (invoice_id,))
        self.assertIsNotNone(inv)
        self.assertEqual(inv['total_ht'], 20.0)
        self.assertEqual(inv['total_tax'], 4.0)
        self.assertEqual(inv['total_ttc'], 24.0)

        prod = self.db.fetch_one("SELECT current_stock FROM products WHERE id=?", (prod_id,))
        self.assertEqual(prod['current_stock'], 3)

    def test_user_creation(self):
        self.db.execute("INSERT INTO users (username, password_hash, role) VALUES (?, ?, ?)",
                        ("newuser", "hash", "commercial"))
        self.db.commit()
        user = self.db.fetch_one("SELECT * FROM users WHERE username='newuser'")
        self.assertIsNotNone(user)
        self.assertEqual(user['role'], "commercial")

    def test_activity_log(self):
        self.app.log_action = lambda a, d: self.db.execute("INSERT INTO activity_log (user_id, action, details) VALUES (?, ?, ?)",
                                                           (self.user_id, a, d)) or self.db.commit()
        self.app.log_action("test_action", "detail")
        log = self.db.fetch_one("SELECT * FROM activity_log WHERE user_id=?", (self.user_id,))
        self.assertIsNotNone(log)
        self.assertEqual(log['action'], "test_action")

    # ── Non-régression : facturation ──────────────────────────────────────────

    def _create_customer(self):
        self.db.execute("INSERT INTO customers (code, name) VALUES (?, ?)", ("CLI002", "Client Test"))
        self.db.commit()
        return self.db.cursor.lastrowid

    def _create_product(self, code, stock):
        self.db.execute("INSERT INTO products (code, name, unit_price, current_stock) VALUES (?, ?, ?, ?)",
                        (code, code, 10.0, stock))
        self.db.commit()
        return self.db.cursor.lastrowid

    def _create_service_invoice(self):
        line = {'description': 'Prestation', 'quantity': 1, 'unit_price': 100.0}
        return InvoiceEngine(self.db, self.app).create_invoice(self._create_customer(), [line])

    def _count(self, table):
        return self.db.fetch_one(f"SELECT COUNT(*) AS cnt FROM {table}")['cnt']

    def test_invoice_rollback_on_insufficient_stock(self):
        cust_id = self._create_customer()
        available = self._create_product("OK001", 10)
        missing = self._create_product("KO001", 1)
        lines = [
            {'product_id': available, 'description': 'Disponible', 'quantity': 2, 'unit_price': 10.0},
            {'product_id': missing, 'description': 'Insuffisant', 'quantity': 5, 'unit_price': 10.0},
        ]
        with self.assertRaises(ValueError):
            InvoiceEngine(self.db, self.app).create_invoice(cust_id, lines)
        self.db.commit()  # une action ultérieure ne doit rien faire réapparaître

        for table in ("invoices", "invoice_lines", "stock_movements"):
            self.assertEqual(self._count(table), 0, table)
        stocks = [r['current_stock'] for r in self.db.fetch_all("SELECT current_stock FROM products ORDER BY id")]
        self.assertEqual(stocks, [10, 1])

    def test_payment_updates_status(self):
        invoice_id = self._create_service_invoice()
        engine = PaymentEngine(self.db, self.app)
        for amount, expected in ((40.0, "partial"), (60.0, "paid")):
            engine.record_payment(invoice_id, amount, "Carte")
            inv = self.db.fetch_one("SELECT status FROM invoices WHERE id=?", (invoice_id,))
            self.assertEqual(inv['status'], expected)

    def test_payment_rollback_on_error(self):
        invoice_id = self._create_service_invoice()
        engine = PaymentEngine(self.db, self.app)

        def fail(_):
            raise RuntimeError("panne simulée")

        engine.update_invoice_status = fail
        with self.assertRaises(RuntimeError):
            engine.record_payment(invoice_id, 40.0, "Carte")
        self.db.commit()
        self.assertEqual(self._count("payments"), 0)

    # ── Non-régression : exports et prévisions ────────────────────────────────

    def test_invoice_pdf_export(self):
        invoice_id = self._create_service_invoice()
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "facture.pdf")
            InvoiceEngine(self.db, self.app).export_invoice_pdf(invoice_id, path)
            with open(path, "rb") as f:
                self.assertEqual(f.read(4), b"%PDF")

    def test_forecast_plot(self):
        index = pd.date_range("2026-01-01", periods=40, freq="D")
        analyzer = AtlasTimeSeriesAnalyzer(pd.Series(np.arange(40.0) % 7 + 10, index=index))
        analyzer.fit_sarimax((1, 0, 0), (0, 0, 0, 0))
        result = analyzer.forecast(steps=5)
        self.assertEqual(result['conf_int'].shape, (5, 2))
        analyzer.plot_components(Figure(), 'forecast')

    def test_diverging_model_is_rejected(self):
        analyzer = AtlasTimeSeriesAnalyzer(pd.Series(np.arange(40.0)))

        def fake_fit(level):
            prediction = SimpleNamespace(predicted_mean=np.full(30, level),
                                         conf_int=lambda: np.zeros((30, 2)))
            return SimpleNamespace(mle_retvals={'converged': True}, aic=10.0,
                                   get_forecast=lambda steps: prediction)

        self.assertTrue(analyzer._is_usable(fake_fit(50.0)))
        self.assertFalse(analyzer._is_usable(fake_fit(1e51)))
        self.assertFalse(analyzer._is_usable(fake_fit(np.nan)))

# ========================
# MAIN ENTRY POINT
# ========================
