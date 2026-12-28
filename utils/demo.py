"""Entreprise fictive pour essayer Atlas sans toucher à de vraies données."""
from __future__ import annotations

import random
from datetime import date, timedelta

from config import AtlasConfig
from database import AtlasDatabase
from utils.security import hash_password

PASSWORD = "demo-atlas"
USERS = [("admin", "Awa Démo", "admin"), ("manager", "Paul Démo", "manager"),
         ("commercial", "Lina Démo", "commercial"), ("stock", "Eric Démo", "stock_manager")]
PRODUCTS = [  # nom, catégorie, prix, coût, stock, seuil, maximum, poids dans les ventes
    ("Ciment 50 kg", "Gros œuvre", 5200, 4300, 1500, 300, 2500, 9), ("Fer à béton 10 mm", "Gros œuvre", 3900, 3100, 1300, 200, 2000, 7),
    ("Tôle bac alu 3 m", "Toiture", 9800, 7600, 500, 80, 700, 5), ("Peinture blanche 20 L", "Finition", 28500, 21000, 260, 40, 300, 4),
    ("Carreau sol 60×60", "Finition", 7500, 5400, 900, 150, 1200, 5), ("Robinet mélangeur", "Plomberie", 16500, 11200, 130, 25, 160, 2),
    ("Tuyau PVC 110", "Plomberie", 6200, 4500, 380, 60, 500, 3), ("Câble électrique 2,5 mm²", "Électricité", 38000, 29500, 120, 20, 150, 2),
    ("Disjoncteur 20 A", "Électricité", 4800, 3200, 300, 50, 400, 2), ("Brouette", "Outillage", 32000, 24000, 60, 10, 80, 1),
    ("Perceuse à percussion", "Outillage", 54000, 39000, 34, 8, 40, 1), ("Porte isoplane", "Menuiserie", 42000, 31000, 48, 10, 60, 1)]
CUSTOMERS = [("Bâtir Plus SARL", "Douala"), ("Quincaillerie du Rond-Point", "Yaoundé"), ("Résidences Mbappè", "Kribi"),
             ("Chantiers du Littoral", "Douala"), ("Atelier Nkolo", "Bafoussam"), ("École Les Lauriers", "Yaoundé"),
             ("Hôtel La Falaise", "Limbé"), ("Coopérative de l'Ouest", "Dschang"), ("Studio Archi 237", "Douala")]


def prepare_demo() -> None:
    AtlasConfig.settings.update(company_name="Maison Démo Matériaux", company_address="Rue des Essais, Douala",
                                company_phone="+237 600 00 00 00", currency="FCFA", vat_rate=19.25)
    db = AtlasDatabase()
    try:
        if not db.fetch_one("SELECT 1 FROM products LIMIT 1"):
            with db.conn:
                fill(db, random.Random(7))
            AtlasConfig.save_settings()
    finally:
        db.close()
    print(f"\n  Démonstration : identifiants {', '.join(u[0] for u in USERS)} · mot de passe {PASSWORD}")


def fill(db, rng: random.Random) -> None:
    db.execute("DELETE FROM users")
    for username, name, role in USERS:
        db.execute("INSERT INTO users (username, password_hash, full_name, role, active) VALUES (?, ?, ?, ?, 1)",
                   (username, hash_password(PASSWORD), name, role))
    admin = db.fetch_one("SELECT id FROM users WHERE username = 'admin'")["id"]
    today = date.today()
    first = today - timedelta(days=170)
    stock = {}
    for i, (name, category, price, cost, start, low, high, _) in enumerate(PRODUCTS, 1):
        db.execute("""INSERT INTO products (id, code, name, category, unit_price, cost_price, min_stock, max_stock, location,
                      created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                   (i, f"P{i:03d}", name, category, price, cost, low, high, f"Allée {1 + i % 4}", first.isoformat()))
        move(db, i, "in", start, cost, "Stock initial", "", first, admin)
        stock[i] = start
    for i, (name, city) in enumerate(CUSTOMERS, 1):
        db.execute("""INSERT INTO customers (id, code, name, city, country, phone, email, payment_terms, created_at)
                      VALUES (?, ?, ?, ?, 'Cameroun', ?, ?, ?, ?)""",
                   (i, f"C{i:03d}", name, city, f"+237 600 00 00 {i:02d}", f"client{i}@example.com",
                    rng.choice([15, 30, 30, 45]), first.isoformat()))
    number = {}
    weights = [p[7] for p in PRODUCTS]
    for offset in range(171):
        day = first + timedelta(days=offset)
        busy = (1.4, 1.2, 1.0, 1.1, 1.7, 0.8, 0.0)[day.weekday()] * (0.8 + offset / 420)
        for _ in range(int(busy) + (rng.random() < busy % 1)):
            lines = []
            for index in sorted(set(rng.choices(range(len(PRODUCTS)), weights, k=rng.randint(1, 3)))):
                quantity = max(1, int(rng.uniform(0.5, 1.6) * PRODUCTS[index][7] * 2))
                # La dernière semaine sans réassort : quelques produits passent sous le seuil
                if stock[index + 1] - quantity < PRODUCTS[index][5] and offset < 163:
                    refill = PRODUCTS[index][6] - stock[index + 1]
                    move(db, index + 1, "in", refill, PRODUCTS[index][3], "Réassort", "", day, admin)
                    stock[index + 1] += refill
                if stock[index + 1] >= quantity:
                    lines.append((index, quantity))
            if not lines:
                continue
            number[day.year] = number.get(day.year, 0) + 1
            reference = f"FAC-{day.year}-{number[day.year]:04d}"
            customer = rng.choices(range(1, len(CUSTOMERS) + 1), [9, 7, 5, 6, 3, 2, 2, 3, 2])[0]
            terms = db.fetch_one("SELECT payment_terms t FROM customers WHERE id = ?", (customer,))["t"]
            due = day + timedelta(days=terms)
            ht = sum(PRODUCTS[i][2] * q for i, q in lines)
            tax = round(ht * 0.1925)
            late = customer in (4, 7)
            paid_on = due + timedelta(days=rng.randint(-14, 3) + (rng.randint(8, 30) if late else 0))
            settled = paid_on <= today and not (late and offset > 90 and rng.random() < 0.6)
            deposit = not settled and rng.random() < 0.35
            db.execute("""INSERT INTO invoices (invoice_number, customer_id, invoice_date, due_date, total_ht, total_tax,
                          total_ttc, status, created_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                       (reference, customer, day.isoformat(), due.isoformat(), ht, tax, ht + tax,
                        "paid" if settled else "partial" if deposit else "sent", admin, day.isoformat()))
            invoice = db.cursor.lastrowid
            for i, quantity in lines:
                name, price = PRODUCTS[i][0], PRODUCTS[i][2]
                db.execute("""INSERT INTO invoice_lines (invoice_id, product_id, description, quantity, unit_price, tax_rate,
                              total_ht) VALUES (?, ?, ?, ?, ?, 19.25, ?)""",
                           (invoice, i + 1, name, quantity, price, price * quantity))
                move(db, i + 1, "out", quantity, price, "Vente", reference, day, admin)
                stock[i + 1] -= quantity
            if settled or deposit:
                db.execute("INSERT INTO payments (invoice_id, payment_date, amount, method) VALUES (?, ?, ?, ?)",
                           (invoice, (paid_on if settled else day).isoformat(),
                            ht + tax if settled else round((ht + tax) * 0.4),
                            rng.choice(["Mobile Money", "Espèces", "Virement"])))
    # Trois produits bas, pour montrer les alertes
    for product, level in ((1, 180), (6, 9), (10, 0)):
        move(db, product, "adjustment", level, None, "Inventaire", "", today, admin)
        stock[product] = level
    for product, level in stock.items():
        db.execute("UPDATE products SET current_stock = ? WHERE id = ?", (level, product))
    db.execute("INSERT INTO activity_log (user_id, action, details) VALUES (?, 'demo', 'Données fictives créées')", (admin,))


def move(db, product, kind, quantity, price, reason, reference, day, user) -> None:
    db.execute("""INSERT INTO stock_movements (product_id, movement_type, quantity, unit_price, reason, reference, created_at,
                  user_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
               (product, kind, quantity, price, reason, reference, day.isoformat() + " 09:00:00", user))
