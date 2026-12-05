# Consignes pour Claude — AI Enterprise Studio

Projet : entreprise multi-agents IA autonome qui doit générer des revenus réels (micro-entreprise française).
Le propriétaire parle français : réponds en français et tutoie-le.

## Règles
- Lis `docs/CONTINUITE.md` avant de reprendre un développement ; mets-le à jour à la fin de chaque phase.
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
- Tests : socle `python -m outils.ci_socle_tests --expected <N>` (N = valeur de `.github/workflows/tests.yml`, à mettre à jour quand on ajoute des tests) ; modules `python -m outils.ci_modules_tests` (quarantaine à cliquet : `qualification/integration-v3/QUARANTAINE_MODULES.md`). Vérifier aussi sans `openpyxl` (absent en CI).
- Base principale : migrations versionnées dans `ai_studio/schema_migrations.py` (`STUDIO_MIGRATIONS`, une étape `DB._…` par version, jamais de réécriture d'une étape publiée).
- Modules intégrés : `automation/`, `business/` (CRM adopté dans la base principale, migration v4), `multimedia/` (Creative, Runway en sommeil), `studio/` (montage `studio-edit` réservé à la démonstration isolée) ; modes parallèle et isolé (`parallel_*`, `isolated_*`, `module_*`) désactivés par défaut (`runtime.*_enabled`).
- Documentation de conception : [docs/CONCEPTION.md](docs/CONCEPTION.md) (version en ligne : https://claude.ai/artifact/5HJkzTKdme1Dr48Cui2UPh)
- Maquette du tableau de bord : https://claude.ai/artifact/CvRpS2tPDf75zQ9GG3chXB
