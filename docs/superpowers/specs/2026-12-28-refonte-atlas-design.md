# Refonte de Gemula Atlas (v4)

## Intention
Faire d'Atlas un produit que l'on peut montrer et vendre à des PME : une interface moderne en verre dépoli,
des menus dynamiques dans l'esprit des autres projets Gemula, et des chiffres auxquels on peut se fier.
Le principe d'origine ne change pas : tout reste sur la machine, sans cloud.

## Approches
1. **Web local (retenue)** : serveur FastAPI sur `127.0.0.1`, interface HTML/CSS/JS ouverte dans le navigateur.
   Permet le verre, les animations, le mobile, et plus tard plusieurs postes. Tous les écrans sont réécrits.
2. Bureau CustomTkinter amélioré : moins de changements, mais Tk ne sait ni flouter ni superposer des transparences.

La demande « refais tout, je veux du glass, des menus dynamiques » exclut la seconde.

## Choix techniques
- Interface sans étape de compilation (modules ES natifs) : installer Python suffit, pas besoin de Node.
- Polices, icônes (Lucide) et logo servis en local : l'application marche sans internet.
- Les moteurs de `core/` et le schéma SQLite sont conservés ; seuls les calculs faux sont corrigés.
- L'ancienne interface reste accessible avec `python main.py --classic`.
- Une connexion SQLite par requête ; les écritures sensibles prennent le verrou d'écriture avant de lire.

## Écrans
Accueil (à faire aujourd'hui, chiffres clés, prévision), Stock, Factures, Clients, Prévisions,
Activité, Utilisateurs, Paramètres. Détails et saisies dans un panneau latéral ou une fenêtre de dialogue.

## Menus
- Barre latérale en verre, repliable en rail, avec indicateur qui glisse et compteurs réels.
- Dock flottant en variante (réglage), toujours utilisé sur téléphone.
- Menu « Créer », menus d'actions par ligne, onglets glissants, palette de commandes (Ctrl/⌘ K).

## Identité
Orange et logo officiel de Gemula, Poppins pour la marque, Inter pour l'interface, thèmes sombre et clair.
Texte au contraste AA ; repli opaque si l'utilisateur réduit la transparence ; pas d'emoji comme icônes.

## Hors périmètre
Paiement en ligne, synchronisation cloud, brouillons et annulation de factures, export SYSCOHADA.
