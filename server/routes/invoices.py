from __future__ import annotations

import re
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Query
from pydantic import Field

from server.common import Amount, IsoDate, Name, Payload, Text, csv_response, found, rows, send_and_delete, temporary_file
from server.context import Member, Seller

router = APIRouter()
PAGE = 25
REMAINING = "i.total_ttc - IFNULL((SELECT SUM(amount) FROM payments WHERE invoice_id = i.id), 0)"
FROM = "FROM invoices i JOIN customers c ON c.id = i.customer_id"
METHODS = ["Espèces", "Mobile Money", "Virement", "Chèque", "Carte bancaire"]
SORTS = {"date": "i.invoice_date", "due": "i.due_date", "total": "i.total_ttc", "customer": "c.name COLLATE NOCASE",
         "number": "i.invoice_number", "remaining": "remaining"}
Status = Literal["all", "open", "late", "paid"]


class Line(Payload):
    product_id: int | None = None
    description: Name
    quantity: Annotated[int, Field(ge=1, le=1_000_000_000)]
    unit_price: Amount
    tax_rate: Annotated[float, Field(ge=0, le=100)] = 0
    discount: Annotated[float, Field(ge=0, le=100)] = 0


class Invoice(Payload):
    customer_id: int
    invoice_date: IsoDate | None = None
    due_date: IsoDate | None = None
    notes: Text = ""
    lines: Annotated[list[Line], Field(min_length=1, max_length=200)]


class Payment(Payload):
    amount: Annotated[float, Field(gt=0, le=1e13)]
    method: Literal["Espèces", "Mobile Money", "Virement", "Chèque", "Carte bancaire"]
    reference: Text = ""


def where(status: str, q: str) -> tuple[str, list]:
    today = date.today().isoformat()
    clauses, params = ["i.status != 'draft'"], []
    if status == "late":
        clauses.append("i.status IN ('sent', 'partial') AND i.due_date < ?")
        params.append(today)
    elif status == "open":
        clauses.append("i.status IN ('sent', 'partial')")
    elif status == "paid":
        clauses.append("i.status = 'paid'")
    if q.strip():
        like = "%" + re.sub(r"([%_\\])", r"\\\1", q.strip()[:80]) + "%"
        clauses.append("(i.invoice_number LIKE ? ESCAPE '\\' OR c.name LIKE ? ESCAPE '\\')")
        params += [like, like]
    return " WHERE " + " AND ".join(clauses), params


@router.get("/invoices")
def list_invoices(ctx: Member, status: Status = "all", q: str = "", sort: str = "date",
                  desc: bool = True, page: Annotated[int, Query(ge=1)] = 1):
    condition, params = where(status, q)
    order = f"{SORTS.get(sort, SORTS['date'])} {'DESC' if desc else 'ASC'}, i.id DESC"
    counts = {s: ctx.db.fetch_one(f"SELECT COUNT(*) n {FROM}{where(s, q)[0]}", tuple(where(s, q)[1]))["n"]
              for s in ("all", "open", "late", "paid")}
    totals = ctx.db.fetch_one(f"SELECT SUM(i.total_ttc) AS total, SUM({REMAINING}) AS remaining {FROM}{condition}",
                              tuple(params))
    items = ctx.db.fetch_all(f"""
        SELECT i.id, i.invoice_number, i.invoice_date, i.due_date, i.total_ttc, i.status, c.name AS customer_name,
               {REMAINING} AS remaining {FROM}{condition} ORDER BY {order} LIMIT ? OFFSET ?
    """, (*params, PAGE, (page - 1) * PAGE))
    return {"items": rows(items), "counts": counts, "count": counts[status], "page": page, "page_size": PAGE,
            "total": totals["total"] or 0, "remaining": totals["remaining"] or 0}


@router.get("/invoices.csv")
def export_invoices(ctx: Member, status: Status = "all", q: str = ""):
    condition, params = where(status, q)
    data = ctx.db.fetch_all(f"""SELECT i.*, c.name AS customer_name, {REMAINING} AS remaining {FROM}{condition}
                                ORDER BY i.invoice_date DESC, i.id DESC""", tuple(params))
    labels = {"paid": "Payée", "partial": "Acompte reçu", "sent": "À payer"}
    return csv_response("factures.csv", ["Numéro", "Client", "Date", "Échéance", "Total HT", "TVA", "Total TTC",
                                         "Reste à payer", "Statut"],
                        ([r["invoice_number"], r["customer_name"], r["invoice_date"], r["due_date"], r["total_ht"],
                          r["total_tax"], r["total_ttc"], r["remaining"], labels.get(r["status"], r["status"])]
                         for r in data))


@router.get("/invoices/{invoice_id}")
def get_invoice(invoice_id: int, ctx: Member):
    invoice = found(ctx.db.fetch_one(f"""
        SELECT i.*, c.name AS customer_name, c.phone, c.email, u.full_name AS creator_name, {REMAINING} AS remaining
        {FROM} LEFT JOIN users u ON u.id = i.created_by WHERE i.id = ?
    """, (invoice_id,)), "Facture")
    invoice["lines"] = rows(ctx.db.fetch_all("SELECT * FROM invoice_lines WHERE invoice_id = ? ORDER BY id", (invoice_id,)))
    invoice["payments"] = rows(ctx.db.fetch_all("SELECT * FROM payments WHERE invoice_id = ? ORDER BY id DESC", (invoice_id,)))
    invoice["methods"] = METHODS
    return invoice


@router.post("/invoices", status_code=201)
def create_invoice(body: Invoice, ctx: Seller):
    invoice_id = ctx.invoice_engine.create_invoice(body.customer_id, [line.model_dump() for line in body.lines],
                                                   body.invoice_date, body.due_date, body.notes)
    number = ctx.db.fetch_one("SELECT invoice_number FROM invoices WHERE id = ?", (invoice_id,))["invoice_number"]
    return {"id": invoice_id, "invoice_number": number}


@router.post("/invoices/{invoice_id}/payments", status_code=201)
def add_payment(invoice_id: int, body: Payment, ctx: Seller):
    ctx.payment_engine.record_payment(invoice_id, body.amount, body.method, body.reference)
    return {"status": ctx.db.fetch_one("SELECT status FROM invoices WHERE id = ?", (invoice_id,))["status"]}


@router.get("/invoices/{invoice_id}/pdf")
def invoice_pdf(invoice_id: int, ctx: Member):
    number = found(ctx.db.fetch_one("SELECT invoice_number FROM invoices WHERE id = ?", (invoice_id,)),
                   "Facture")["invoice_number"]
    path = ctx.invoice_engine.export_invoice_pdf(invoice_id, temporary_file(".pdf"))
    return send_and_delete(path, f"facture_{re.sub(r'[^A-Za-z0-9_-]', '_', number)}.pdf", "application/pdf")
