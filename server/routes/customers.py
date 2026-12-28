from __future__ import annotations

import sqlite3
from typing import Annotated

from fastapi import APIRouter, HTTPException
from pydantic import Field

from server.common import Amount, Name, Payload, Text, csv_response, found, rows
from server.context import Member, Seller

router = APIRouter()
FIELDS = ("code", "name", "email", "phone", "address", "city", "postal_code", "country", "tax_id", "payment_terms",
          "credit_limit", "active")
WITH_TOTALS = """
    SELECT c.*, IFNULL(t.invoiced, 0) AS invoiced, IFNULL(t.invoiced, 0) - IFNULL(t.paid, 0) AS balance,
           IFNULL(t.invoice_count, 0) AS invoice_count, t.last_invoice
    FROM customers c LEFT JOIN (
        SELECT customer_id, SUM(total_ttc) AS invoiced, COUNT(*) AS invoice_count, MAX(invoice_date) AS last_invoice,
               SUM(IFNULL((SELECT SUM(amount) FROM payments WHERE invoice_id = invoices.id), 0)) AS paid
        FROM invoices WHERE status != 'draft' GROUP BY customer_id
    ) t ON t.customer_id = c.id
"""


class Customer(Payload):
    code: Name
    name: Name
    email: Annotated[str, Field(max_length=200, pattern=r"^$|^[^@\s]+@[^@\s]+\.[^@\s]+$")] = ""
    phone: Text = ""
    address: Text = ""
    city: Text = ""
    postal_code: Text = ""
    country: Text = ""
    tax_id: Text = ""
    payment_terms: Annotated[int, Field(ge=0, le=365)] | None = None
    credit_limit: Amount | None = None
    active: bool = True

    def values(self) -> tuple:
        return tuple(getattr(self, f) for f in FIELDS)


@router.get("/customers")
def list_customers(ctx: Member):
    data = rows(ctx.db.fetch_all(WITH_TOTALS + " ORDER BY c.name COLLATE NOCASE"))
    for customer in data:
        customer["score"] = round(ctx.invoice_engine.client_score(customer["id"])) if customer["invoice_count"] else None
    return data


@router.get("/customers.csv")
def export_customers(ctx: Member):
    data = ctx.db.fetch_all(WITH_TOTALS + " WHERE c.active = 1 ORDER BY c.name COLLATE NOCASE")
    keys = ("code", "name", "email", "phone", "city", "country", "tax_id", "invoiced", "balance")
    return csv_response("clients.csv", ["Code", "Client", "E-mail", "Téléphone", "Ville", "Pays", "N° fiscal",
                                        "Total facturé", "Solde dû"], ([r[k] for k in keys] for r in data))


@router.get("/customers/{customer_id}")
def get_customer(customer_id: int, ctx: Member):
    customer = found(ctx.db.fetch_one(WITH_TOTALS + " WHERE c.id = ?", (customer_id,)), "Client")
    customer["score"] = round(ctx.invoice_engine.client_score(customer_id)) if customer["invoice_count"] else None
    customer["invoices"] = rows(ctx.db.fetch_all("""
        SELECT id, invoice_number, invoice_date, due_date, total_ttc, status FROM invoices
        WHERE customer_id = ? ORDER BY invoice_date DESC, id DESC LIMIT 30
    """, (customer_id,)))
    return customer


@router.post("/customers", status_code=201)
def create_customer(body: Customer, ctx: Seller):
    try:
        with ctx.db.conn:
            ctx.db.execute(f"INSERT INTO customers ({', '.join(FIELDS)}) VALUES ({', '.join('?' * len(FIELDS))})",
                           body.values())
            customer_id = ctx.db.cursor.lastrowid
    except sqlite3.IntegrityError as error:
        raise HTTPException(409, f"Le code {body.code} est déjà utilisé") from error
    ctx.log_action("customer_created", f"{body.code} - {body.name}")
    return {"id": customer_id}


@router.put("/customers/{customer_id}")
def update_customer(customer_id: int, body: Customer, ctx: Seller):
    found(ctx.db.fetch_one("SELECT id FROM customers WHERE id = ?", (customer_id,)), "Client")
    try:
        with ctx.db.conn:
            ctx.db.execute(f"UPDATE customers SET {', '.join(f + ' = ?' for f in FIELDS)} WHERE id = ?",
                           (*body.values(), customer_id))
    except sqlite3.IntegrityError as error:
        raise HTTPException(409, f"Le code {body.code} est déjà utilisé") from error
    ctx.log_action("customer_updated", f"{body.code} - {body.name}")
    return {"id": customer_id}
