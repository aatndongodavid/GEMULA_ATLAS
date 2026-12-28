"""Après une modification du code Python, lance les tests et montre l'échec à Claude."""
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
path = os.path.abspath(json.load(sys.stdin).get("tool_input", {}).get("file_path") or ROOT)
watched = [os.path.join(ROOT, name) + os.sep for name in ("core", "server", "database", "utils", "tests")]
if not path.endswith(".py") or not (path.startswith(tuple(watched)) or path == os.path.join(ROOT, "config.py")):
    raise SystemExit(0)

# L'environnement du projet d'abord : c'est là que sont les dépendances
places = [os.path.join(ROOT, folder, *end) for folder in (".venv", "venv") for end in (("Scripts", "python.exe"), ("bin", "python"))]
python = next((place for place in places if os.path.isfile(place)), sys.executable)
needed = "import pytest, xdist, httpx, fastapi, statsmodels, matplotlib, reportlab"
if subprocess.run([python, "-c", needed], capture_output=True).returncode:
    print("Tests non lancés, il manque des paquets : pip install -r requirements-dev.txt", file=sys.stderr)
    raise SystemExit(1)

result = subprocess.run([python, "-m", "pytest", "-q", "-x", "-n", "4", "-p", "no:cacheprovider"], cwd=ROOT,
                        capture_output=True, text=True, encoding="utf-8", errors="replace")
if result.returncode:
    print("Les tests échouent après cette modification :\n" + (result.stdout + result.stderr)[-3000:], file=sys.stderr)
    raise SystemExit(2)
