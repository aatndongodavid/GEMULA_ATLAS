from __future__ import annotations

import io
import os
import sqlite3
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse
from PIL import Image, UnidentifiedImageError
from pydantic import Field

from config import AtlasConfig
from server.common import Name, Payload, Text, rows, send_and_delete, temporary_file
from server.context import USER_FIELDS, Admin, Member
from utils.security import check_strength, hash_password

router = APIRouter()
Role = Literal["admin", "manager", "commercial", "stock_manager"]
MAX_LOGO = 5 * 1024 * 1024
LOG_PAGE = 50


class User(Payload):
    full_name: Name
    email: Text = ""
    role: Role
    active: bool = True
    password: Annotated[str, Field(max_length=200)] = ""


class NewUser(User):
    username: Annotated[str, Field(min_length=2, max_length=60, pattern=r"^[A-Za-z0-9._-]+$")]


class Settings(Payload):
    company_name: Name
    company_address: Text = ""
    company_phone: Text = ""
    company_email: Text = ""
    company_tax_id: Text = ""
    currency: Annotated[str, Field(min_length=1, max_length=8)]
    vat_rate: Annotated[float, Field(ge=0, le=100)]
    payment_terms: Annotated[int, Field(ge=0, le=365)]
    reminder_delay: Annotated[int, Field(ge=0, le=365)]
    stock_alert_threshold: Annotated[int, Field(ge=0, le=1_000_000)]
    forecast_horizon: Annotated[int, Field(ge=7, le=90)]
    supplier_delay: Annotated[int, Field(ge=0, le=60)]
    order_cover: Annotated[int, Field(ge=1, le=60)]


@router.get("/users")
def list_users(ctx: Admin):
    return rows(ctx.db.fetch_all(f"SELECT {USER_FIELDS}, last_login FROM users ORDER BY username"))


@router.post("/users", status_code=201)
def create_user(body: NewUser, ctx: Admin):
    check_strength(body.password)
    try:
        with ctx.db.conn:
            # Mot de passe choisi par l'administrateur : la personne en choisit un autre à sa première connexion
            ctx.db.execute("""INSERT INTO users (username, password_hash, full_name, email, role, active,
                              must_change_password) VALUES (?, ?, ?, ?, ?, ?, 1)""",
                           (body.username, hash_password(body.password), body.full_name, body.email, body.role,
                            int(body.active)))
            user_id = ctx.db.cursor.lastrowid
    except sqlite3.IntegrityError as error:
        raise HTTPException(409, "Cet identifiant est déjà utilisé") from error
    ctx.log_action("user_created", f"Utilisateur {body.username}")
    return {"id": user_id}


@router.put("/users/{user_id}")
def update_user(user_id: int, body: User, ctx: Admin):
    if body.password:
        check_strength(body.password)
    with ctx.db.conn:
        ctx.db.begin_write()
        user = ctx.db.fetch_one("SELECT username FROM users WHERE id = ?", (user_id,))
        if not user:
            raise HTTPException(404, "Utilisateur introuvable")
        others = ctx.db.fetch_one("SELECT COUNT(*) n FROM users WHERE role = 'admin' AND active = 1 AND id != ?",
                                  (user_id,))["n"]
        if others == 0 and (body.role != "admin" or not body.active):
            raise HTTPException(400, "Il doit rester au moins un administrateur actif")
        ctx.db.execute("UPDATE users SET full_name = ?, email = ?, role = ?, active = ? WHERE id = ?",
                       (body.full_name, body.email, body.role, int(body.active), user_id))
        if body.password:
            ctx.db.execute("UPDATE users SET password_hash = ?, must_change_password = ? WHERE id = ?",
                           (hash_password(body.password), int(user_id != ctx.current_user["id"]), user_id))
        if (body.password and user_id != ctx.current_user["id"]) or not body.active:
            ctx.db.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
    ctx.log_action("user_updated", f"Utilisateur {user['username']}")
    return {"id": user_id}


@router.get("/activity")
def activity(ctx: Admin, page: Annotated[int, Query(ge=1)] = 1, user_id: int | None = None):
    condition, params = ("WHERE a.user_id = ?", (user_id,)) if user_id else ("", ())
    items = ctx.db.fetch_all(f"""
        SELECT a.id, a.action, a.details, a.created_at, u.full_name, u.username
        FROM activity_log a LEFT JOIN users u ON u.id = a.user_id {condition}
        ORDER BY a.id DESC LIMIT ? OFFSET ?
    """, (*params, LOG_PAGE, (page - 1) * LOG_PAGE))
    count = ctx.db.fetch_one(f"SELECT COUNT(*) n FROM activity_log a {condition}", params)["n"]
    return {"items": rows(items), "count": count, "page": page, "page_size": LOG_PAGE}


@router.get("/settings")
def get_settings(ctx: Admin):
    values = {key: AtlasConfig.settings[key] for key in Settings.model_fields}
    return {**values, "has_logo": bool(logo_path())}


@router.put("/settings")
def save_settings(body: Settings, ctx: Admin):
    AtlasConfig.settings.update(body.model_dump())
    AtlasConfig.save_settings()
    ctx.log_action("settings_updated", "Paramètres modifiés")
    return {"ok": True}


def logo_path() -> str:
    path = AtlasConfig.settings.get("logo_path") or ""
    return path if os.path.isfile(path) else ""


@router.get("/logo")
def get_logo(ctx: Member):
    if not logo_path():
        raise HTTPException(404, "Aucun logo")
    return FileResponse(logo_path())


@router.put("/logo")
async def put_logo(request: Request, ctx: Admin):
    data = b""
    async for chunk in request.stream():
        data += chunk
        if len(data) > MAX_LOGO:
            raise HTTPException(413, "Le logo ne doit pas dépasser 5 Mo")
    try:
        with Image.open(io.BytesIO(data), formats=["PNG", "JPEG", "WEBP"]) as image:
            image.thumbnail((800, 800))
            clean = image.convert("RGBA")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as error:
        raise HTTPException(400, "Choisissez une image PNG, JPEG ou WebP") from error
    os.makedirs(AtlasConfig.UPLOADS_DIR, exist_ok=True)
    path = os.path.join(AtlasConfig.UPLOADS_DIR, "logo_entreprise.png")
    clean.save(path)
    AtlasConfig.settings["logo_path"] = path
    AtlasConfig.save_settings()
    ctx.log_action("settings_updated", "Logo modifié")
    return {"ok": True}


@router.get("/backup")
def backup(ctx: Admin):
    """Copie cohérente de la base, même pendant une écriture."""
    path = temporary_file(".db")
    target = sqlite3.connect(path)
    try:
        ctx.db.conn.backup(target)
        target.execute("DELETE FROM sessions")
        target.commit()
    finally:
        target.close()
    ctx.log_action("backup", "Sauvegarde téléchargée")
    return send_and_delete(path, f"atlas_{date.today().isoformat()}.db", "application/octet-stream")
