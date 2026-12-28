"""Même réglage que main.py : un seul fil par calcul, avant le premier import de numpy."""
import os

for name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(name, "1")
