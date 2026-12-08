# Consignes pour Claude — AI Enterprise Studio

Projet : entreprise multi-agents IA autonome qui doit générer des revenus réels (micro-entreprise française).
Le propriétaire parle français : réponds en français et tutoie-le.

## Règles
- Lis `docs/CONTINUITE.md` avant de reprendre un développement ; mets-le à jour à la fin de chaque phase. L'ordre des lots suivants est dans `docs/FEUILLE_DE_ROUTE.md` ; la carte des documents dans `docs/README.md`.
- Préserve les données et fonctionnalités existantes ; pas de réécriture inutile.
- Python 3.10+ et bibliothèque standard uniquement, sauf décision contraire notée dans la documentation.
- Tout nouvel outil ou agent arrive avec ses tests (`python -m unittest discover -s tests -v`), qui utilisent un faux modèle et ne coûtent rien.
- Ne jamais demander ni écrire de clé API ; les secrets restent dans `.env` (non versionné).
- Toute action externe (email, paiement, publication) passe par la file de validation (`approvals`).
- Contrôle les coûts : modèle économique par défaut, plafonds dans `config.json`.
- Ne prétends jamais avoir testé quelque chose qui ne l'a pas été.

## Repères
- Ajouter un agent : `ai_studio/agents.py` (ROLES).
- Ajouter un outil : décorateur `@tool` dans `ai_studio/tools/core.py` ou `business.py`, puis l'ajouter aux rôles concernés.
- Tests en local ciblés (07/12/2026) : lint, tests des fichiers touchés et de leurs dépendants directs, parcours navigateur si l'écran change ; suite complète locale seulement pour migration, sauvegarde/restauration, sécurité du serveur, exécutable P4 ou gros déplacement de code ([CONTRIBUTION](docs/CONTRIBUTION.md)). La CI (6 jobs : Windows 3.11, Linux 3.10 et 3.13, UX, P4 ×2) rejoue tout à chaque PR ; fusion seulement CI verte.
- Tests : socle `python -m outils.ci.ci_socle_tests --expected <N>` (N = valeur de `.github/workflows/tests.yml`, à mettre à jour quand on ajoute des tests) ; modules `python -m outils.ci.ci_modules_tests` (quarantaine à cliquet : `tests/modules/QUARANTAINE_MODULES.md`). Vérifier avec et sans `openpyxl` (absent des jobs CI, sauf un passage dédié des modules sous Linux / Python 3.13).
- Nouveau test du socle : dans le dossier de son sujet sous `tests/` (`moteur/`, `gestion_commerciale/`, `video/`… ; carte dans `tests/README.md`) ; les bases partagées (`test_core`, `test_server`, `test_commerce`) restent à la racine.
- Base principale : migrations versionnées dans `ai_studio/schema_migrations.py` (`STUDIO_MIGRATIONS`, une étape `DB._…` par version, jamais de réécriture d'une étape publiée).
- Modules intégrés : `automation/` (stockage `automation.db` adopté, simulation seule), `business/` (registre d'opposition en migration v4 ; CRM réel via `/api/business/crm` ; catalogue, devis, factures (acomptes et solde) et avoirs réels (FAC et AV continus, immuables) via `/api/business/commercial` avec le profil légal de Paramètres, envoi au client par la file de validation, livre des recettes et récapitulatif URSSAF via `/api/finances/receipts` (`business/receipts.py`) ; pipeline réel via `/api/business/pipeline` (`owner_pipeline.py`, opportunité gagnée = devis accepté) ; support réel : tickets depuis la boîte mail (`support_tickets.py`, migration studio v5, route `/api/business/support`, ticket fermé à l'envoi de la réponse validée) ; marketing réel : campagnes email vers le CRM (`marketing_campaigns.py`, migration studio v6, route `/api/business/marketing`, outil `propose_campaign_text` de l'agent Marketing, une demande send_email par destinataire) ; facturation de démonstration retirée (ADR-020) ; écrans fictifs conservés pour le lanceur de démonstration isolée), `multimedia/` (Creative : seul le port `/api/creative/jobs|finance` est exposé, Runway en sommeil), `studio/` (montage `studio-edit` ouvert) ; copie externe des sauvegardes chiffrée (`backup_crypto.py`, `BACKUP_PASSPHRASE`, ADR-018) ; stores natifs sauvegardés par la fenêtre de maintenance quotidienne (`maintenance_native.py`, code de sortie 75 géré par `demarrer.sh`/`.bat`) ; modes parallèle et isolé retirés (ADR-019) ; ports `module_*` (finances simulées, coordination des stores) toujours présents.
- Documentation de conception : [docs/CONCEPTION.md](docs/CONCEPTION.md) (version en ligne : https://claude.ai/artifact/5HJkzTKdme1Dr48Cui2UPh)
- Maquette du tableau de bord : https://claude.ai/artifact/CvRpS2tPDf75zQ9GG3chXB
