# Gemula Atlas

Gestion d'entreprise pour PME : stock, factures, clients et prévisions de ventes. Atlas est une application de bureau.
Elle s'ouvre dans sa propre fenêtre, et toutes les données restent sur votre ordinateur.

![Accueil : factures à relancer, produits à commander et chiffres clés](docs/captures/accueil.webp)

| Facture | Prévisions |
|---|---|
| ![Fiche d'une facture](docs/captures/facture.webp) | ![Prévision des ventes](docs/captures/previsions.webp) |

## Installer

Il faut Python 3.10 ou plus récent.

```bash
git clone https://github.com/aatndongodavid/GEMULA_ATLAS.git
cd GEMULA_ATLAS
python -m venv .venv
```

Activez l'environnement : `.venv\Scripts\activate` sous Windows, `source .venv/bin/activate` ailleurs. Puis :

```bash
pip install -r requirements.txt
```

## Lancer

| Commande | Effet |
|---|---|
| `python main.py --demo` | Entreprise fictive, pour essayer sans risque |
| `python main.py` | Vos données |
| `python main.py --classic` | Ancienne interface (`pip install -r requirements-classic.txt`) |

Atlas utilise Edge ou Chrome pour sa fenêtre, sinon votre navigateur habituel. Options : `--port 8765`, `--no-browser`.

**Démonstration** : comptes `admin`, `manager`, `commercial` et `stock`, mot de passe `demo-atlas`.
**Vos données** : première connexion avec `admin` / `admin`. Atlas demande aussitôt un nouveau mot de passe.

## Ce que fait Atlas

- **Accueil** : factures à relancer, produits à commander, chiffres clés, prévision à 30 jours.
- **Factures** : création, acomptes, relance préparée pour WhatsApp ou l'e-mail, PDF, export CSV.
- **Stock** : niveaux, seuils, entrées, sorties, inventaires, marges. Pour chaque produit : jours de stock restants,
  date limite de commande et quantité conseillée, calculés à partir de la prévision de ses ventes.
- **Clients** : solde dû, plafond de crédit, fiabilité de paiement.
- **Prévisions** : ventes attendues avec fourchette, fiabilité mesurée en rejouant jusqu’à 4 périodes passées, encaissements à venir, rapport PDF.
- **Partout** : recherche avec `Ctrl K`, thèmes clair et sombre, quatre couleurs, menu latéral ou dock.

## Rôles

| Rôle | Consulter | Vendre | Gérer le stock | Équipe, réglages, sauvegarde |
|---|:---:|:---:|:---:|:---:|
| Administrateur | oui | oui | oui | oui |
| Manager | oui | oui | oui | non |
| Commercial | oui | oui | non | non |
| Gestionnaire de stock | oui | non | oui | non |

« Vendre » couvre les clients, les factures et les paiements. Chaque droit est vérifié par le serveur.

## Vos données

La base est dans `data/atlas.db`, les réglages dans `data/settings.json`. Pour les placer ailleurs, définissez la variable
`ATLAS_DATA_DIR`. Une sauvegarde se télécharge depuis *Paramètres*, à conserver sur un autre support.

`data/atlas.db` est suivi par Git dans ce dépôt public : ne publiez pas ce fichier une fois vos vraies données saisies.

## Développer

```bash
pip install -r requirements-dev.txt
```

```bash
python -m pytest -q -n 4
```

`core/` contient les règles métier, `server/` l'API FastAPI, `web/` l'interface (sans étape de construction), `gui/` l'ancienne
interface. Les règles du projet sont dans [CLAUDE.md](CLAUDE.md).

## Licence

Tous droits réservés, voir [LICENSE](LICENSE). Composants tiers : icônes [Lucide](https://lucide.dev) (ISC), polices Inter et
Poppins (SIL Open Font License).

Développé par David Meilleur Aat Ndongo.
