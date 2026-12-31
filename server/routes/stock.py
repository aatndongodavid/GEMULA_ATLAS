from __future__ import annotations

import sqlite3
from typing import Literal

from fastapi import APIRouter, HTTPException

from config import AtlasConfig
from core.reorder import order_plans
from server.common import Amount, Name, Payload, Quantity, Text, csv_response, found, rows
from server.context import Member, StockKeeper

router = APIRouter()
SOLD_30 = """IFNULL((SELECT SUM(il.quantity) FROM invoice_lines il JOIN invoices i ON i.id = il.invoice_id
             WHERE il.product_id = p.id AND i.status != 'draft'
               AND i.invoice_date > date('now', 'localtime', '-30 days')), 0)"""


class Product(Payload):
    code: Name
    name: Name
    description: Text = ""
    category: Text = ""
    unit_price: Amount
    cost_price: Amount | None = None
    min_stock: Quantity = 0
    max_stock: Quantity | None = None
    location: Text = ""
    active: bool = True

    def values(self) -> tuple:
        if self.max_stock is not None and self.max_stock < self.min_stock:
            raise ValueError("Le stock maximum doit être supérieur au seuil d'alerte")
        return (self.code, self.name, self.description, self.category, self.unit_price, self.cost_price,
                self.min_stock, self.max_stock, self.location, int(self.active))


class NewProduct(Product):
    initial_stock: Quantity = 0


class Movement(Payload):
    type: Literal["in", "out", "adjustment"]
    quantity: Quantity
    reason: Text = ""
    reference: Text = ""


def plans(ctx, detail: int | None = None) -> dict[int, dict]:
    return order_plans(ctx.db, int(AtlasConfig.settings["supplier_delay"]), int(AtlasConfig.settings["order_cover"]),
                       detail=detail)


def products_to_order(ctx) -> list[dict]:
    """Produits à commander aujourd'hui, puis ceux de la semaine à venir, du plus urgent au moins urgent."""
    plan = plans(ctx)
    found_rows = [{**{k: p[k] for k in ("id", "code", "name", "current_stock", "min_stock")}, "plan": plan[p["id"]]}
                  for p in ctx.db.fetch_all("SELECT * FROM products WHERE active = 1")
                  if plan[p["id"]]["to_order"] or plan[p["id"]]["soon"]]
    return sorted(found_rows, key=lambda p: (not p["plan"]["to_order"], p["current_stock"] > 0,
                                             p["plan"]["order_by"] or "", p["plan"]["days_left"] or 0, p["name"]))


@router.get("/products")
def list_products(ctx: Member):
    plan = plans(ctx)
    products = ctx.db.fetch_all(f"SELECT p.*, {SOLD_30} AS sold_30 FROM products p ORDER BY name COLLATE NOCASE")
    return [{**p, "plan": plan[p["id"]]} for p in rows(products)]


@router.get("/products.csv")
def export_products(ctx: Member):
    data = ctx.db.fetch_all("SELECT * FROM products WHERE active = 1 ORDER BY name COLLATE NOCASE")
    keys = ("code", "name", "category", "unit_price", "cost_price", "current_stock", "min_stock", "max_stock", "location")
    return csv_response("stock.csv", ["Code", "Produit", "Catégorie", "Prix de vente", "Prix d'achat", "En stock",
                                      "Seuil d'alerte", "Maximum", "Emplacement"], ([r[k] for k in keys] for r in data))


@router.get("/products/{product_id}")
def get_product(product_id: int, ctx: Member):
    product = found(ctx.db.fetch_one(f"SELECT p.*, {SOLD_30} AS sold_30 FROM products p WHERE id = ?", (product_id,)),
                    "Produit")
    product["plan"] = plans(ctx, detail=product_id)[product_id]
    product["score"] = ctx.stock_engine.product_performance_score(product_id)
    product["movements"] = rows(ctx.db.fetch_all("""
        SELECT m.id, m.movement_type, m.quantity, m.reason, m.reference, m.created_at, u.full_name AS user_name
        FROM stock_movements m LEFT JOIN users u ON u.id = m.user_id
        WHERE m.product_id = ? ORDER BY m.id DESC LIMIT 30
    """, (product_id,)))
    return product


@router.post("/products", status_code=201)
def create_product(body: NewProduct, ctx: StockKeeper):
    values = body.values()
    try:
        # Le produit et son stock de départ sont enregistrés ensemble, ou pas du tout
        with ctx.db.conn:
            ctx.db.execute("""INSERT INTO products (code, name, description, category, unit_price, cost_price, min_stock,
                              max_stock, location, active) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", values)
            product_id = ctx.db.cursor.lastrowid
            if body.initial_stock:
                ctx.db.execute("UPDATE products SET current_stock = ? WHERE id = ?", (body.initial_stock, product_id))
                ctx.db.execute("""INSERT INTO stock_movements (product_id, movement_type, quantity, unit_price, reason, user_id)
                                  VALUES (?, 'in', ?, ?, 'Stock initial', ?)""",
                               (product_id, body.initial_stock, body.cost_price, ctx.current_user["id"]))
    except sqlite3.IntegrityError as error:
        raise HTTPException(409, f"Le code {body.code} est déjà utilisé") from error
    ctx.log_action("product_created", f"{body.code} - {body.name}")
    return {"id": product_id}


@router.put("/products/{product_id}")
def update_product(product_id: int, body: Product, ctx: StockKeeper):
    found(ctx.db.fetch_one("SELECT id FROM products WHERE id = ?", (product_id,)), "Produit")
    try:
        with ctx.db.conn:
            ctx.db.execute("""UPDATE products SET code = ?, name = ?, description = ?, category = ?, unit_price = ?,
                              cost_price = ?, min_stock = ?, max_stock = ?, location = ?, active = ?,
                              updated_at = CURRENT_TIMESTAMP WHERE id = ?""", (*body.values(), product_id))
    except sqlite3.IntegrityError as error:
        raise HTTPException(409, f"Le code {body.code} est déjà utilisé") from error
    ctx.log_action("product_updated", f"{body.code} - {body.name}")
    return {"id": product_id}


@router.post("/products/{product_id}/movements", status_code=201)
def add_movement(product_id: int, body: Movement, ctx: StockKeeper):
    stock = ctx.stock_engine.add_movement(product_id, body.type, body.quantity, reason=body.reason,
                                          reference=body.reference, user_id=ctx.current_user["id"])
    return {"current_stock": stock}
