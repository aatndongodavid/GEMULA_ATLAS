"""Même réglage que main.py : un seul fil par calcul, avant le premier import de numpy."""
import os

import pytest

for name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(name, "1")


@pytest.fixture
def app(tmp_path, monkeypatch):
    from config import AtlasConfig
    from database import AtlasDatabase
    from tests.test_engines_v4 import App

    monkeypatch.setattr(AtlasConfig, "DB_FILE", str(tmp_path / "t.db"))
    monkeypatch.setattr(AtlasConfig, "settings", {**AtlasConfig.settings, "currency": "€", "payment_terms": 30})
    db = AtlasDatabase()
    yield App(db)
    db.close()
