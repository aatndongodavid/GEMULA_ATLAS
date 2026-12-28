"""Contexte d'une requête : connexion à la base, moteurs métier et utilisateur connecté."""
from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta
from typing import Annotated

from fastapi import Depends, HTTPException, Request

from core.intelligence import AtlasIntelligenceEngine, AtlasNarrativeEngine
from core.invoice_payment import InvoiceEngine, PaymentEngine
from core.metrics import BusinessMetricsEngine
from core.stock import StockEngine
from database import AtlasDatabase

COOKIE = "atlas_session"
SESSION_DAYS = 7
ROLES = {"admin": "Administrateur", "manager": "Manager", "commercial": "Commercial",
         "stock_manager": "Gestionnaire de stock"}
CAN_SELL = ("admin", "manager", "commercial")
CAN_STOCK = ("admin", "manager", "stock_manager")
USER_FIELDS = "id, username, full_name, email, role, active, must_change_password"


class Context:
    """Joue le rôle de « app » attendu par les moteurs de core/."""

    def __init__(self, db: AtlasDatabase, ip: str):
        self.db = db
        self.ip = ip
        self.current_user: dict | None = None
        self.stock_engine = StockEngine(db, self)
        self.invoice_engine = InvoiceEngine(db, self)
        self.payment_engine = PaymentEngine(db, self)
        self.metrics = BusinessMetricsEngine(db, self)
        self.intelligence_engine = AtlasIntelligenceEngine(db, self)
        self.narrative = AtlasNarrativeEngine(db, self)

    def log_action(self, action: str, details: str = "") -> None:
        user_id = self.current_user["id"] if self.current_user else None
        self.db.execute("INSERT INTO activity_log (user_id, action, details, ip_address) VALUES (?, ?, ?, ?)",
                        (user_id, action, details, self.ip))
        self.db.commit()


def get_context(request: Request):
    db = AtlasDatabase(prepare=False)
    try:
        yield Context(db, request.client.host if request.client else "")
    finally:
        db.close()


Ctx = Annotated[Context, Depends(get_context)]


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def open_session(ctx: Context, user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    now = datetime.now()
    ctx.db.execute("DELETE FROM sessions WHERE expires_at < ?", (now.isoformat(),))
    ctx.db.execute("INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (?, ?, ?)",
                   (token_hash(token), user_id, (now + timedelta(days=SESSION_DAYS)).isoformat()))
    ctx.db.commit()
    return token


def signed_in(request: Request, ctx: Ctx) -> Context:
    """Utilisateur connecté et actif ; rôle relu en base à chaque requête."""
    token = request.cookies.get(COOKIE)
    row = token and ctx.db.fetch_one(f"""
        SELECT {USER_FIELDS} FROM users WHERE active = 1 AND id =
            (SELECT user_id FROM sessions WHERE token_hash = ? AND expires_at > ?)
    """, (token_hash(token), datetime.now().isoformat()))
    if not row:
        raise HTTPException(401, "Connexion requise")
    ctx.current_user = dict(row)
    return ctx


SignedIn = Annotated[Context, Depends(signed_in)]


def allowed(*roles: str):
    """Rôles acceptés ; le mot de passe d'usine doit avoir été changé."""
    def check(ctx: SignedIn) -> Context:
        if ctx.current_user["must_change_password"]:
            raise HTTPException(403, "Choisissez d'abord un nouveau mot de passe")
        if ctx.current_user["role"] not in roles:
            raise HTTPException(403, "Votre rôle ne permet pas cette action")
        return ctx
    return Depends(check)


Member = Annotated[Context, allowed(*ROLES)]
Seller = Annotated[Context, allowed(*CAN_SELL)]
StockKeeper = Annotated[Context, allowed(*CAN_STOCK)]
Admin = Annotated[Context, allowed("admin")]
