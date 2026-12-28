"""
core/formatting.py
~~~~~~~~~~~~~~~~~~
Mise en forme des montants, commune aux écrans, aux textes et aux PDF.
"""
from __future__ import annotations

from config import AtlasConfig

# Monnaies sans centimes
ZERO_DECIMAL = {"XAF", "XOF", "FCFA", "F CFA", "CFA", "JPY", "GNF"}
NBSP = "\u00a0"


def currency_decimals(currency: str | None = None) -> int:
    currency = currency or AtlasConfig.settings["currency"]
    return 0 if currency.strip().upper() in ZERO_DECIMAL else 2


def round_money(value: float, currency: str | None = None) -> float:
    return round(value + 0.0, currency_decimals(currency))


def format_money(value: float | None, currency: str | None = None) -> str:
    currency = currency or AtlasConfig.settings["currency"]
    text = f"{value or 0:,.{currency_decimals(currency)}f}".replace(",", NBSP).replace(".", ",")
    return f"{text}{NBSP}{currency}"
