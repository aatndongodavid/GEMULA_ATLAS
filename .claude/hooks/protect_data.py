"""Empêche Claude de modifier ou supprimer la base et les réglages de l'entreprise."""
import json
import re
import sys

DATA = r"data[\\/]+(atlas\.db|settings\.json|uploads)"
call = json.load(sys.stdin).get("tool_input", {})
path = call.get("file_path") or call.get("notebook_path") or ""
command = call.get("command") or ""
# L'action et le fichier doivent être dans la même instruction : citer le fichier dans un texte n'est pas le supprimer
destructive = re.search(r"\b(rm|mv|del|move|truncate|shred|dd|Remove-Item|git\s+(checkout|restore|clean))\b[^;&|\n]*" + DATA, command)
redirected = re.search(r">\s*\S*" + DATA, command)
whole_folder = re.search(r"\b(rm|del|Remove-Item)\b[^;&|\n]*\bdata[\\/]?(\s|$|\*)", command)
if re.search(DATA, path) or whole_folder or redirected or destructive:
    print("Bloqué : ce fichier contient les données de l'entreprise. Travaillez dans un autre dossier avec "
          "ATLAS_DATA_DIR, ou avec python main.py --demo.", file=sys.stderr)
    raise SystemExit(2)
