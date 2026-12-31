from __future__ import annotations

import time

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import Field

from config import AtlasConfig
from core.formatting import currency_decimals
from server.common import Payload
from server.context import CAN_SELL, CAN_STOCK, COOKIE, ROLES, SESSION_DAYS, Ctx, SignedIn, open_session, token_hash
from utils.security import check_strength, hash_password, needs_rehash, verify_password

router = APIRouter()
MAX_FAILURES, LOCK_SECONDS = 5, 60
_failures: dict[str, tuple[int, float]] = {}
_DUMMY = hash_password("compte inexistant")  # même durée de réponse, que le compte existe ou non


class Login(Payload):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=200)


class PasswordChange(Payload):
    current: str = Field(max_length=200)
    new: str = Field(max_length=200)


def describe(ctx) -> dict:
    user, settings = ctx.current_user, AtlasConfig.settings
    return {
        "user": {**user, "role_label": ROLES.get(user["role"], user["role"])},
        "can": {"sell": user["role"] in CAN_SELL, "stock": user["role"] in CAN_STOCK, "admin": user["role"] == "admin"},
        "settings": {key: settings[key] for key in ("company_name", "currency", "vat_rate", "payment_terms",
                                                    "stock_alert_threshold", "forecast_horizon",
                                                    "supplier_delay", "order_cover")},
        "decimals": currency_decimals(),
        "version": AtlasConfig.APP_VERSION,
    }


@router.post("/login")
def login(body: Login, response: Response, ctx: Ctx):
    key = body.username.lower()
    count, since = _failures.get(key, (0, 0.0))
    if count >= MAX_FAILURES and time.monotonic() - since < LOCK_SECONDS:
        raise HTTPException(429, "Trop d'essais. Réessayez dans une minute.")
    user = ctx.db.fetch_one("SELECT * FROM users WHERE username = ?", (body.username,))
    valid = verify_password(body.password, user["password_hash"] if user else _DUMMY)
    if not (user and valid and user["active"]):
        if len(_failures) > 1000:
            _failures.clear()
        _failures[key] = (1 if count >= MAX_FAILURES else count + 1, time.monotonic())
        raise HTTPException(401, "Identifiant ou mot de passe incorrect")
    _failures.pop(key, None)
    if needs_rehash(user["password_hash"]):
        ctx.db.execute("UPDATE users SET password_hash = ? WHERE id = ?", (hash_password(body.password), user["id"]))
    ctx.db.execute("UPDATE users SET last_login = CURRENT_TIMESTAMP WHERE id = ?", (user["id"],))
    token = open_session(ctx, user["id"])
    ctx.current_user = {k: user[k] for k in user.keys() if k != "password_hash"}
    ctx.log_action("login", "Connexion")
    response.set_cookie(COOKIE, token, max_age=SESSION_DAYS * 86400, httponly=True, samesite="strict")
    return describe(ctx)


@router.post("/logout")
def logout(request: Request, response: Response, ctx: SignedIn):
    ctx.db.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash(request.cookies[COOKIE]),))
    ctx.db.commit()
    response.delete_cookie(COOKIE)
    return {"ok": True}


@router.get("/me")
def me(ctx: SignedIn):
    return describe(ctx)


@router.post("/password")
def change_password(body: PasswordChange, request: Request, ctx: SignedIn):
    user_id = ctx.current_user["id"]
    stored = ctx.db.fetch_one("SELECT password_hash FROM users WHERE id = ?", (user_id,))["password_hash"]
    if not verify_password(body.current, stored):
        raise HTTPException(400, "Le mot de passe actuel est incorrect")
    check_strength(body.new)
    if body.new == body.current:
        raise HTTPException(400, "Choisissez un mot de passe différent de l'actuel")
    ctx.db.execute("UPDATE users SET password_hash = ?, must_change_password = 0 WHERE id = ?",
                   (hash_password(body.new), user_id))
    # Les autres appareils déjà connectés doivent se reconnecter
    ctx.db.execute("DELETE FROM sessions WHERE user_id = ? AND token_hash != ?",
                   (user_id, token_hash(request.cookies[COOKIE])))
    ctx.db.commit()
    ctx.log_action("password_changed", "Mot de passe modifié")
    ctx.current_user["must_change_password"] = 0
    return describe(ctx)
