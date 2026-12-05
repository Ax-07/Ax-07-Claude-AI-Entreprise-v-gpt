# Suites des modules sur le code intégré — quarantaine

`python -m outils.ci_modules_tests` exécute toutes les suites conservées dans
`qualification/integration-v3/{automation,business,cloud,studio,adapted}/tests/`, contre le code de la
branche d'intégration. Avant ce lanceur, seule une sélection en était rejouée en CI
(`recette_integration_historique_b` : 107 tests ; `recette_business_hote` : 18 tests), et les recettes
`recette_native_p2` chargent le code des commits épinglés plutôt que le code intégré.

Fichiers exclus (liste `EXCLUDED` du lanceur, chacun avec sa raison) :

- `studio/tests/test_studio_ci_guard.py` : outil propre à la branche Studio ;
- `studio/tests/test_studio_archive.py` : remplacé par `adapted/tests/test_studio_archive_p0.py` (fixture P0, 11 cas inchangés) ;
- `studio/tests/test_studio_template_archives.py` : remplacé par `adapted/tests/test_studio_template_archives_p0.py` (fixture P0, 7 cas inchangés).

## Cliquet

`quarantaine-modules.json` associe chaque test en échec à sa cause. La CI (`--strict`) échoue si :

- un test hors quarantaine échoue (régression) ;
- un test en quarantaine réussit (il doit être retiré : la liste ne peut que diminuer) ;
- une entrée active ne correspond à aucun test ;
- un test est ignoré pour une autre raison qu'une exclusion de plateforme.

Une entrée peut être conditionnelle : `{"cause": …, "si": ["windows", "sans:tzdata"]}`. Conditions :
`windows`, `posix`, `root`, `sans:<module>`, `avec:<module>`. Hors de ses conditions, le test doit réussir.

## État au 05/12/2026

473 tests (470 sans `openpyxl`). La quarantaine compte 79 entrées, dont 5 conditionnelles ; en CI Linux (sans `openpyxl`, hors root), 470 tests, 77 entrées actives, 393 tests obligatoires.

Historique : 139 entrées à l'import (04/12) ; −43 avec l'adoption du registre d'opposition CRM (migration studio v4) ; −18 avec les fixtures P0 du Studio ; −1 avec le repli Europe/Paris sans base IANA (Windows) (05/12).

| Tests | Cause | Traitement prévu |
| --- | --- | --- |
| 18 | Service non adopté par l'hôte (503) | adoption des services |
| 13 | Creative : origine financière exacte et garde héritée ajoutées par l'intégration | mettre à jour les attentes |
| 12 | Automation : stockage indisponible hors adoption native | adoption Automation |
| 9 | Route fermée hors démonstration isolée, ou origine exacte exigée | décision produit |
| 8 | Montage `studio-edit` fermé hors démonstration isolée ; ensuite, fixture de session (clé → session 8 h) | décision produit, puis harnais |
| 2 | Session propriétaire de l'intégration (jeton 8 h) au lieu de la clé | harnais (avec le lot Creative / Automation) |
| 5 | Business : API de démonstration servie seulement par le lanceur isolé | harnais (`demo_mode`) |
| 3 | Business : services appelés avec une configuration factice | harnais |
| 3 | Creative : routes de catalogue non exposées par l'hôte | adoption Creative |
| 1 | Creative : sauvegarde commune exigée pour le store métier | mettre à jour l'attente |
| 2 | PDF réel impossible en root (condition `root`, machine de développement) | aucun |
| 3 | `openpyxl`/`defusedxml` absents en CI : module de test Excel non importable et deux exports xlsx (condition `sans:openpyxl`) | épingler ces dépendances optionnelles en CI |
