"""
core/invoice_payment.py
~~~~~~~~~~~~~~~~~~~~~~~
Moteurs de facturation et de paiement.
"""
from __future__ import annotations
import os
import csv
import json
import math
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
from core.formatting import format_money, round_money
from core.invoice_pdf import build_invoice

class InvoiceEngine:
    def __init__(self, db: AtlasDatabase, app):
        self.db = db
        self.app = app

    def generate_invoice_number(self) -> str:
        """Numéro suivant de l'année ; les numéros d'un autre format sont ignorés."""
        prefix = f"FAC-{datetime.now():%Y}-"
        rows = self.db.fetch_all("SELECT invoice_number FROM invoices WHERE invoice_number LIKE ?", (prefix + '%',))
        numbers = [int(r['invoice_number'][len(prefix):]) for r in rows if r['invoice_number'][len(prefix):].isdigit()]
        return f"{prefix}{max(numbers, default=0) + 1:04d}"

    def create_invoice(self, customer_id: int, lines: List[Dict], invoice_date: str = None,
                       due_date: str = None, notes: str = "") -> int:
        customer = self.db.fetch_one("SELECT id, payment_terms FROM customers WHERE id = ? AND active = 1", (customer_id,))
        if not customer:
            raise ValueError("Client invalide ou inactif")

        if not lines:
            raise ValueError("La facture doit contenir au moins une ligne")

        if not invoice_date:
            invoice_date = datetime.now().strftime("%Y-%m-%d")
        if not due_date:
            due_days = customer['payment_terms']
            if due_days is None:
                due_days = AtlasConfig.settings.get("payment_terms", 30)
            due_date = (datetime.strptime(invoice_date, "%Y-%m-%d") + timedelta(days=due_days)).strftime("%Y-%m-%d")
        if due_date < invoice_date:
            raise ValueError("L'échéance ne peut pas précéder la date de facture")

        total_ht = 0.0
        total_tax = 0.0
        for line in lines:
            if line['quantity'] <= 0:
                raise ValueError("La quantité doit être positive")
            if line['unit_price'] < 0:
                raise ValueError("Le prix unitaire ne peut être négatif")
            if line.get('discount', 0) < 0 or line.get('discount', 0) > 100:
                raise ValueError("La remise doit être entre 0 et 100")

            line_ht = round_money(line['quantity'] * line['unit_price'] * (1 - line.get('discount', 0)/100))
            line_tax = line_ht * line.get('tax_rate', 0) / 100
            total_ht += line_ht
            total_tax += line_tax
            line['total_ht'] = line_ht

        total_ht = round_money(total_ht)
        total_tax = round_money(total_tax)
        total_ttc = round_money(total_ht + total_tax)

        # Transaction : tout est validé à la sortie du bloc, ou annulé en cas d'erreur
        with self.db.conn:
            self.db.begin_write()
            invoice_number = self.generate_invoice_number()

            self.db.execute("""
                INSERT INTO invoices (invoice_number, customer_id, invoice_date, due_date,
                                      total_ht, total_tax, total_ttc, notes, status, created_by)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'sent', ?)
            """, (invoice_number, customer_id, invoice_date, due_date, total_ht, total_tax, total_ttc, notes, self.app.current_user['id']))
            invoice_id = self.db.cursor.lastrowid

            for line in lines:
                self.db.execute("""
                    INSERT INTO invoice_lines (invoice_id, product_id, description, quantity, unit_price,
                                               tax_rate, discount, total_ht)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """, (invoice_id, line.get('product_id'), line['description'], line['quantity'],
                      line['unit_price'], line.get('tax_rate', 0), line.get('discount', 0), line['total_ht']))

                if line.get('product_id'):
                    product = self.db.fetch_one("SELECT current_stock FROM products WHERE id = ?", (line['product_id'],))
                    if product and product['current_stock'] < line['quantity']:
                        raise ValueError(f"Stock insuffisant pour le produit {line['description']}")

                    self.db.execute("""
                        INSERT INTO stock_movements (product_id, movement_type, quantity, unit_price, reason, reference, user_id)
                        VALUES (?, 'out', ?, ?, 'Vente', ?, ?)
                    """, (line['product_id'], line['quantity'], line['unit_price'], invoice_number, self.app.current_user['id']))
                    self.db.execute("UPDATE products SET current_stock = current_stock - ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                                    (line['quantity'], line['product_id']))

        self.app.log_action("invoice_created", f"Facture {invoice_number} créée")
        return invoice_id

    def get_invoices(self, status: Optional[str] = None, limit: int = 100):
        query = "SELECT i.*, c.name as customer_name, u.full_name as creator_name FROM invoices i JOIN customers c ON i.customer_id = c.id LEFT JOIN users u ON i.created_by = u.id"
        params = []
        if status:
            query += " WHERE i.status = ?"
            params.append(status)
        query += " ORDER BY i.invoice_date DESC LIMIT ?"
        params.append(limit)
        return self.db.fetch_all(query, tuple(params))

    def get_invoice_payment_summary(self, days: int = 30):
        rows = self.db.fetch_all("""
            SELECT date(invoice_date) as day,
                   SUM(total_ttc) as total_issued,
                   SUM(CASE WHEN status='paid' THEN total_ttc ELSE 0 END) as total_paid
            FROM invoices
            WHERE invoice_date >= date('now', 'localtime', ?) AND status != 'draft'
            GROUP BY day
            ORDER BY day
        """, (f'-{days} days',))
        return rows

    def mark_as_paid(self, invoice_id: int, amount: float, method: str, payment_date: str = None):
        if not payment_date:
            payment_date = datetime.now().strftime("%Y-%m-%d")

        paid_total = self.db.fetch_one("SELECT SUM(amount) as total FROM payments WHERE invoice_id = ?", (invoice_id,))
        paid = paid_total['total'] or 0.0
        invoice = self.db.fetch_one("SELECT total_ttc FROM invoices WHERE id = ?", (invoice_id,))
        if not invoice:
            raise ValueError("Facture introuvable")

        new_paid = paid + amount
        if new_paid > invoice['total_ttc'] + 0.01:
            raise ValueError("Le montant total payé dépasse le montant de la facture")

        self.db.execute("""
            INSERT INTO payments (invoice_id, payment_date, amount, method)
            VALUES (?, ?, ?, ?)
        """, (invoice_id, payment_date, amount, method))

        if abs(new_paid - invoice['total_ttc']) < 0.01:
            status = 'paid'
        else:
            status = 'partial'

        self.db.execute("UPDATE invoices SET status = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                        (status, invoice_id))
        self.db.commit()
        self.app.log_action("payment_recorded", f"Facture {invoice_id} - {amount} {method}")

    def get_overdue_invoices(self):
        today = datetime.now().strftime("%Y-%m-%d")
        return self.db.fetch_all("""
            SELECT i.*, c.name as customer_name,
                   i.total_ttc - IFNULL((SELECT SUM(amount) FROM payments WHERE invoice_id = i.id), 0) as remaining
            FROM invoices i
            JOIN customers c ON i.customer_id = c.id
            WHERE i.due_date < ? AND i.status IN ('sent', 'partial')
        """, (today,))

    def export_invoice_txt(self, invoice_id: int, output_path: str = None):
        invoice = self.db.fetch_one("""
            SELECT i.*, c.name as customer_name, c.address, c.city, c.postal_code, c.country, c.email, u.full_name as creator_name
            FROM invoices i
            JOIN customers c ON i.customer_id = c.id
            LEFT JOIN users u ON i.created_by = u.id
            WHERE i.id = ?
        """, (invoice_id,))
        if not invoice:
            raise ValueError("Facture introuvable")

        lines = self.db.fetch_all("SELECT * FROM invoice_lines WHERE invoice_id = ?", (invoice_id,))

        if not output_path:
            os.makedirs(AtlasConfig.REPORTS_DIR, exist_ok=True)
            output_path = os.path.join(AtlasConfig.REPORTS_DIR, f"facture_{invoice['invoice_number']}.txt")

        with open(output_path, 'w', encoding='utf-8') as f:
            f.write("="*60 + "\n")
            f.write(f"FACTURE {invoice['invoice_number']}\n".center(60) + "\n")
            f.write("="*60 + "\n\n")

            f.write(f"Émetteur : {AtlasConfig.settings['company_name']}\n\n")

            f.write("Client :\n")
            f.write(f"  {invoice['customer_name']}\n")
            if invoice['address']:
                f.write(f"  {invoice['address']}\n")
            if invoice['city']:
                f.write(f"  {invoice['postal_code']} {invoice['city']}\n")
            if invoice['country']:
                f.write(f"  {invoice['country']}\n")
            f.write(f"  Email : {invoice['email'] or ''}\n\n")

            f.write(f"Date de facture : {invoice['invoice_date']}\n")
            f.write(f"Date d'échéance : {invoice['due_date']}\n\n")

            f.write(f"Créée par : {invoice['creator_name'] or 'Inconnu'}\n\n")

            f.write("-"*60 + "\n")
            f.write(f"{'Description':<30} {'Qté':>5} {'Prix U.':>10} {'TVA':>6} {'Total HT':>10}\n")
            f.write("-"*60 + "\n")

            for line in lines:
                desc = line['description'][:28] + ".." if len(line['description']) > 28 else line['description']
                f.write(f"{desc:<30} {line['quantity']:>5} {line['unit_price']:>10.2f} {line['tax_rate']:>5.1f}% {line['total_ht']:>10.2f}\n")

            f.write("-"*60 + "\n")
            f.write(f"{'Total HT':>52} {invoice['total_ht']:.2f} {AtlasConfig.settings['currency']}\n")
            f.write(f"{'TVA':>52} {invoice['total_tax']:.2f} {AtlasConfig.settings['currency']}\n")
            f.write(f"{'Total TTC':>52} {invoice['total_ttc']:.2f} {AtlasConfig.settings['currency']}\n")
            f.write("="*60 + "\n")

            if invoice['notes']:
                f.write(f"\nNotes : {invoice['notes']}\n")

        return output_path

    def export_invoice_pdf(self, invoice_id: int, output_path: str = None):
        invoice = self.db.fetch_one("""
            SELECT i.*, c.name as customer_name, c.address, c.city, c.postal_code, c.country, c.email,
                   c.tax_id as customer_tax_id
            FROM invoices i
            JOIN customers c ON i.customer_id = c.id
            WHERE i.id = ?
        """, (invoice_id,))
        if not invoice:
            raise ValueError("Facture introuvable")

        if not output_path:
            os.makedirs(AtlasConfig.REPORTS_DIR, exist_ok=True)
            output_path = os.path.join(AtlasConfig.REPORTS_DIR, f"facture_{invoice['invoice_number']}.pdf")
        build_invoice(invoice,
                      self.db.fetch_all("SELECT * FROM invoice_lines WHERE invoice_id = ? ORDER BY id", (invoice_id,)),
                      self.db.fetch_all("SELECT * FROM payments WHERE invoice_id = ? ORDER BY payment_date, id", (invoice_id,)),
                      output_path)
        self.app.log_action("invoice_export_pdf", f"Facture {invoice['invoice_number']} exportée")
        return output_path

    def client_score(self, customer_id: int) -> float:
        """Note sur 100 : ponctualité (50), poids dans les ventes (30), ancienneté (20).

        Une facture est ponctuelle si son dernier paiement date au plus tard de l'échéance.
        Une facture encore ouverte et non échue ne dit rien : elle ne compte pas.
        """
        invoices = self.db.fetch_all("""
            SELECT i.*, (SELECT MAX(payment_date) FROM payments WHERE invoice_id = i.id) AS last_payment
            FROM invoices i WHERE customer_id = ? AND status != 'draft'
        """, (customer_id,))
        if not invoices:
            return 50
        today = datetime.now().strftime("%Y-%m-%d")
        judged = [i for i in invoices if i['status'] == 'paid' or i['due_date'] < today]
        on_time = [i for i in judged if i['status'] == 'paid' and (i['last_payment'] or i['due_date']) <= i['due_date']]
        reliability = len(on_time) / len(judged) * 50 if judged else 25

        # Relatif au meilleur client, donc valable dans toutes les monnaies
        best = self.db.fetch_one("""
            SELECT MAX(total) AS best FROM (SELECT SUM(total_ttc) AS total FROM invoices
                                            WHERE status != 'draft' GROUP BY customer_id)
        """)['best'] or 1
        volume = 30 * sum(i['total_ttc'] for i in invoices) / best
        first = min(i['invoice_date'] for i in invoices)
        tenure = min(20, max(0, (datetime.now() - datetime.strptime(first, "%Y-%m-%d")).days) / 30)
        return min(100, reliability + volume + tenure)

    def unpaid_severity(self, invoice_id: int) -> str:
        inv = self.db.fetch_one("SELECT due_date, total_ttc FROM invoices WHERE id=?", (invoice_id,))
        if not inv:
            return "N/A"
        due = datetime.strptime(inv['due_date'], "%Y-%m-%d")
        days_overdue = (datetime.now() - due).days
        if days_overdue <= 0:
            return "Aucun retard"
        elif days_overdue <= 15:
            return "Faible"
        elif days_overdue <= 30:
            return "Modéré"
        elif days_overdue <= 60:
            return "Élevé"
        else:
            return "Critique"

    def daily_sales_average(self) -> float:
        """Ventes TTC par jour sur 90 jours, ou depuis la première vente si l'activité est plus récente."""
        row = self.db.fetch_one("""
            SELECT SUM(total_ttc) AS total, julianday('now', 'localtime', 'start of day') - julianday(MIN(invoice_date)) + 1 AS days
            FROM invoices WHERE status != 'draft' AND invoice_date > date('now', 'localtime', '-90 days')
              AND invoice_date <= date('now', 'localtime')
        """)
        if not row['total']:
            return 0.0
        older = self.db.fetch_one("SELECT 1 FROM invoices WHERE status != 'draft' "
                                  "AND invoice_date <= date('now', 'localtime', '-90 days') LIMIT 1")
        return row['total'] / (90 if older else row['days'])

    def payment_delay(self) -> int:
        """Jours entre la facture et l'argent reçu, en moyenne pondérée sur 6 mois ; sinon le délai des réglages."""
        delay = self.db.fetch_one("""
            SELECT SUM(p.amount * MAX(0, julianday(p.payment_date) - julianday(i.invoice_date))) / SUM(p.amount) AS days
            FROM payments p JOIN invoices i ON i.id = p.invoice_id
            WHERE p.payment_date > date('now', 'localtime', '-180 days')
        """)['days']
        return round(delay) if delay is not None else int(AtlasConfig.settings.get("payment_terms", 30))

    def cash_flow_projection(self, months: int = 3) -> pd.DataFrame:
        """Encaissements attendus par mois.

        due : reste dû des factures émises (les retards sont comptés dans le premier mois)
        estimated : ventes futures, 80 % de la moyenne des 90 derniers jours, encaissées après le délai de paiement
        """
        today = datetime.now()
        labels = []
        for i in range(months):
            index = today.year * 12 + today.month - 1 + i
            labels.append(f"{index // 12}-{index % 12 + 1:02d}")
        due, estimated = dict.fromkeys(labels, 0.0), dict.fromkeys(labels, 0.0)
        for row in self.db.fetch_all("""
            SELECT strftime('%Y-%m', due_date) AS month,
                   SUM(total_ttc - IFNULL((SELECT SUM(amount) FROM payments WHERE invoice_id = invoices.id), 0)) AS due
            FROM invoices WHERE status IN ('sent', 'partial') GROUP BY month
        """):
            month = max(row['month'], labels[0])
            if month in due:
                due[month] += row['due'] or 0.0
        # Jour par jour à partir de demain : les ventes passées sont déjà dans « due »
        daily, received = self.daily_sales_average() * 0.8, today + timedelta(days=1 + self.payment_delay())
        while (month := received.strftime("%Y-%m")) <= labels[-1]:
            estimated[month] += daily
            received += timedelta(days=1)
        df = pd.DataFrame({"month": labels, "due": list(due.values()), "estimated": list(estimated.values())})
        df["inflow"] = df["due"] + df["estimated"]
        return df

    def comparative_analytics(self, period1: str, period2: str) -> Dict:
        def get_data(period):
            start = datetime.strptime(period + "-01", "%Y-%m-%d")
            end = (start.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
            revenue = self.db.fetch_one("SELECT SUM(total_ttc) as total FROM invoices WHERE invoice_date BETWEEN ? AND ?", (start.strftime("%Y-%m-%d"), end.strftime("%Y-%m-%d")))['total'] or 0
            return {"revenue": revenue}
        return {"period1": get_data(period1), "period2": get_data(period2)}

class PaymentEngine:
    def __init__(self, db: AtlasDatabase, app):
        self.db = db
        self.app = app

    def record_payment(self, invoice_id: int, amount: float, method: str, reference: str = "", notes: str = ""):
        # Le paiement et le statut de la facture sont enregistrés ensemble, ou pas du tout
        if not math.isfinite(amount) or amount <= 0:
            raise ValueError("Le montant doit être supérieur à zéro")
        with self.db.conn:
            self.db.begin_write()
            invoice = self.db.fetch_one("""
                SELECT total_ttc - IFNULL((SELECT SUM(amount) FROM payments WHERE invoice_id = invoices.id), 0) AS remaining
                FROM invoices WHERE id = ?
            """, (invoice_id,))
            if not invoice:
                raise ValueError("Facture introuvable")
            if amount > invoice['remaining'] + 0.01:
                raise ValueError(f"Le montant dépasse le reste à payer ({format_money(invoice['remaining'])})")
            self.db.execute("""
                INSERT INTO payments (invoice_id, payment_date, amount, method, reference, notes)
                VALUES (?, date('now', 'localtime'), ?, ?, ?, ?)
            """, (invoice_id, amount, method, reference, notes))
            self.update_invoice_status(invoice_id)
        self.app.log_action("payment_recorded", f"Facture {invoice_id} - {amount}")

    def update_invoice_status(self, invoice_id: int):
        """Recalcule le statut ; la validation (commit) revient à l'appelant."""
        total_paid = self.db.fetch_one("SELECT SUM(amount) as total FROM payments WHERE invoice_id = ?", (invoice_id,))
        invoice = self.db.fetch_one("SELECT total_ttc FROM invoices WHERE id = ?", (invoice_id,))
        if invoice and total_paid['total']:
            if total_paid['total'] >= invoice['total_ttc'] - 0.01:
                self.db.execute("UPDATE invoices SET status = 'paid', updated_at = CURRENT_TIMESTAMP WHERE id = ?", (invoice_id,))
            elif total_paid['total'] > 0:
                self.db.execute("UPDATE invoices SET status = 'partial', updated_at = CURRENT_TIMESTAMP WHERE id = ?", (invoice_id,))

