# Gemula Atlas

Gestion locale pour PME (stock, factures, clients, prévisions). Application de bureau : un serveur Python sur
`127.0.0.1` affiche l'interface dans une fenêtre du navigateur. Aucune donnée ne quitte l'ordinateur.
Parler français, dans l'interface comme dans les échanges, avec des phrases simples.

## Commandes

- `python main.py --demo` : entreprise fictive dans `data/demo` (comptes `admin`, `manager`, `commercial`, `stock`, mot de passe `demo-atlas`)
- `python main.py` : données réelles ; `--classic` : ancienne interface CustomTkinter
- `python -m pytest -q -n 4` et `ruff check .` (`pip install -r requirements-dev.txt`)

## Où se trouve quoi

- `core/` : règles métier, sans interface. Une règle de calcul se corrige ici, avec un test. `forecast.py` prévoit les ventes
  totales, `reorder.py` les commandes produit par produit.
- `server/` : API FastAPI. `context.py` porte la session et les rôles, `routes/` un fichier par domaine.
- `web/` : HTML, CSS et modules JavaScript sans étape de construction. `css/tokens.css` pour les couleurs, `js/ui.js` pour les
  composants, `js/actions.js` pour les fiches et formulaires, `js/views/` pour les pages.
- `gui/` : ancienne interface, à garder fonctionnelle sans la développer.

## Règles

- Ne jamais toucher à `data/atlas.db`. Pour essayer : `--demo`, ou `ATLAS_DATA_DIR` vers un dossier temporaire.
- Un droit se vérifie côté serveur (`Admin`, `Seller`, `StockKeeper`, `Member`), jamais seulement en masquant un bouton.
- Écritures liées : `db.begin_write()` puis un seul `commit`. Montants : `round_money` et `format_money`.
- Dans l'interface, tout texte passe par `h()` (textContent). Ne jamais insérer une donnée avec `innerHTML`.
- Icônes Lucide dans `js/icons.js`, jamais d'emoji. Logo : fichiers de `web/img`, ne pas le redessiner.
- Verre (`.glass`) pour ce qui flotte : barre latérale, barre du haut, dock, menus, fenêtres. Cartes : `.card`, sans second flou.
- Contraste 4,5:1 dans les deux thèmes, focus visible, `prefers-reduced-motion` respecté.
- Vérifier un écran dans le navigateur, en clair et en sombre, avant de le dire terminé.
