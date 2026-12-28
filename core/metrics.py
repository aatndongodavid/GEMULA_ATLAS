"""
core/metrics.py
~~~~~~~~~~~~~~~
Moteur de métriques métier.
"""
from __future__ import annotations
import os
import csv
import json
import hashlib
import sqlite3
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any, Tuple
import threading
import webbrowser

import pandas as pd
import numpy as np

from config   import AtlasConfig
from database import AtlasDatabase

class BusinessMetricsEngine:
    def __init__(self, db: AtlasDatabase, app):
        self.db = db
        self.app = app

    def get_today_revenue(self):
        today = datetime.now().strftime("%Y-%m-%d")
        row = self.db.fetch_one("SELECT SUM(total_ttc) as total FROM invoices WHERE invoice_date = ? AND status != 'draft'", (today,))
        return row['total'] or 0.0

    def get_last_30_days_revenue(self):
        row = self.db.fetch_one("SELECT SUM(total_ttc) as total FROM invoices WHERE invoice_date > date('now', 'localtime', '-30 days') AND invoice_date <= date('now', 'localtime') AND status != 'draft'")
        return row['total'] or 0.0

    def get_previous_30_days_revenue(self):
        row = self.db.fetch_one("SELECT SUM(total_ttc) as total FROM invoices WHERE invoice_date > date('now', 'localtime', '-60 days') AND invoice_date <= date('now', 'localtime', '-30 days') AND status != 'draft'")
        return row['total'] or 0.0

    def has_previous_period(self) -> bool:
        return self.get_previous_30_days_revenue() > 0

    def get_growth_percentage(self):
        current = self.get_last_30_days_revenue()
        prev = self.get_previous_30_days_revenue()
        if prev == 0:
            return 100.0 if current > 0 else 0.0
        return ((current - prev) / prev) * 100

    def get_top_products(self, limit=5):
        return self.db.fetch_all("""
            SELECT p.id, p.name, SUM(il.quantity) as total_qty, SUM(il.total_ht) as total_revenue
            FROM invoice_lines il
            JOIN products p ON il.product_id = p.id
            JOIN invoices i ON il.invoice_id = i.id
            WHERE i.status != 'draft'
            GROUP BY p.id
            ORDER BY total_qty DESC
            LIMIT ?
        """, (limit,))

    def get_top_customers(self, limit=5):
        return self.db.fetch_all("""
            SELECT c.id, c.name, SUM(i.total_ttc) as total_spent
            FROM customers c
            JOIN invoices i ON c.id = i.customer_id
            WHERE i.status != 'draft'
            GROUP BY c.id
            ORDER BY total_spent DESC
            LIMIT ?
        """, (limit,))

    def get_inventory_stress(self) -> float:
        products = self.db.fetch_all("SELECT current_stock, min_stock, max_stock FROM products WHERE active=1")
        if not products:
            return 0
        stress = 0
        for p in products:
            if p['min_stock'] and p['current_stock'] < p['min_stock']:
                stress += (p['min_stock'] - p['current_stock']) / (p['min_stock'] or 1) * 100
            if p['max_stock'] and p['current_stock'] > p['max_stock']:
                stress += (p['current_stock'] - p['max_stock']) / (p['max_stock'] or 1) * 100
        avg_stress = stress / len(products) if products else 0
        return min(100, avg_stress)

    def get_unpaid_ratio(self) -> float:
        total_unpaid = self.db.fetch_one("SELECT SUM(total_ttc - IFNULL((SELECT SUM(amount) FROM payments WHERE invoice_id=invoices.id),0)) as due FROM invoices WHERE status IN ('sent','partial')")['due'] or 0
        total_receivable = self.db.fetch_one("SELECT SUM(total_ttc) as total FROM invoices WHERE status!='draft'")['total'] or 1
        return (total_unpaid / total_receivable) * 100

    def get_cash_flow_stability(self) -> float:
        """Régularité des ventes sur les 6 derniers mois terminés (le mois en cours fausserait la mesure)."""
        rows = self.db.fetch_all("""
            SELECT strftime('%Y-%m', invoice_date) as month, SUM(total_ttc) as revenue
            FROM invoices
            WHERE invoice_date >= date('now', 'localtime', 'start of month', '-6 months')
              AND invoice_date < date('now', 'localtime', 'start of month') AND status!='draft'
            GROUP BY month
            ORDER BY month
        """)
        if not rows:
            return 50
        revenue = {r['month']: r['revenue'] or 0 for r in rows}
        now = datetime.now()
        index = now.year * 12 + now.month - 1
        months = [f"{i // 12}-{i % 12 + 1:02d}" for i in range(index - 6, index)]
        first = self.db.fetch_one("SELECT MIN(invoice_date) AS day FROM invoices WHERE status != 'draft'")['day']
        # Un mois sans vente compte pour zéro ; le mois d'ouverture, incomplet, est écarté
        revenues = [revenue.get(m, 0) for m in months if first <= f"{m}-01"]
        if len(revenues) < 3 or not sum(revenues):
            return 50
        return float(max(0, 100 - np.std(revenues) / np.mean(revenues) * 100))

    def get_sales_volatility(self) -> float:
        rows = self.db.fetch_all("""
            SELECT invoice_date, SUM(total_ttc) as revenue
            FROM invoices
            WHERE invoice_date > date('now', 'localtime', '-30 days') AND status!='draft'
            GROUP BY invoice_date
        """)
        if len(rows) < 5:
            return 50
        revenues = [r['revenue'] or 0 for r in rows]
        std = np.std(revenues)
        mean = np.mean(revenues)
        if mean == 0:
            return 0
        cv = std / mean
        volatility = min(100, cv * 100)
        return 100 - volatility

    def get_business_health_score(self) -> int:
        """Note sur 100 : évolution des ventes 35, impayés 20, régularité 20, stock 15, ventes au quotidien 10."""
        # 0 point à -50 %, 29 à l'équilibre, 35 à partir de +10 %
        growth = self.get_growth_percentage() if self.has_previous_period() else 0
        return int(sum((
            35 * min(1, max(0, (growth + 50) / 60)),
            0.20 * max(0, 100 - self.get_unpaid_ratio()),
            0.20 * self.get_cash_flow_stability(),
            0.15 * max(0, 100 - self.get_inventory_stress()),
            0.10 * self.get_sales_volatility(),
        )))

# ========================
# NARRATIVE ENGINE (inchangé)
# ========================
