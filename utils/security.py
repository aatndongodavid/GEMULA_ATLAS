"""
utils/security.py
~~~~~~~~~~~~~~~~
Mots de passe : PBKDF2 salé. Les anciennes empreintes SHA-256 restent acceptées
et sont remplacées à la première connexion réussie.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets

ITERATIONS = 600_000
MIN_LENGTH = 8
PREFIX = "pbkdf2_sha256"


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), ITERATIONS)
    return f"{PREFIX}${ITERATIONS}${salt}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    if needs_rehash(stored):
        return hmac.compare_digest(hashlib.sha256(password.encode()).hexdigest(), stored)
    _, iterations, salt, expected = stored.split("$")
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(iterations))
    return hmac.compare_digest(digest.hex(), expected)


def needs_rehash(stored: str) -> bool:
    return not stored.startswith(PREFIX + "$")


def check_strength(password: str) -> None:
    if len(password) < MIN_LENGTH:
        raise ValueError(f"Le mot de passe doit contenir au moins {MIN_LENGTH} caractères")
