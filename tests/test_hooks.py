"""La protection des données de l'entreprise bloque ce qu'il faut, et rien d'autre."""
import json
import os
import subprocess
import sys

import pytest

HOOK = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".claude", "hooks", "protect_data.py")


def verdict(**tool_input):
    call = json.dumps({"tool_input": tool_input})
    return subprocess.run([sys.executable, HOOK], input=call, text=True, capture_output=True).returncode


@pytest.mark.parametrize("command", [
    "rm data/atlas.db", "rm -rf data", "mv data/atlas.db /tmp", "echo x > data/settings.json", "git checkout data/atlas.db",
    "cd x && rm -rf data/uploads",
])
def test_commande_destructrice_bloquee(command):
    assert verdict(command=command) == 2


@pytest.mark.parametrize("command", [
    "rm -rf data/demo", "sqlite3 data/atlas.db .schema", "rm -rf data/demo; echo data/atlas.db", "python -m pytest",
])
def test_commande_sans_danger_acceptee(command):
    assert verdict(command=command) == 0


def test_modification_de_fichier():
    assert verdict(file_path="/projet/data/atlas.db") == 2
    assert verdict(file_path="/projet/README.md") == 0
