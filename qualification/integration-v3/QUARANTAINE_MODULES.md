# Suites des modules sur le code intégré — quarantaine

`python -m outils.ci_modules_tests` exécute toutes les suites conservées dans
`qualification/integration-v3/{automation,business,cloud,studio,adapted}/tests/`, contre le code de la
branche d'intégration. Avant ce lanceur, seule une sélection en était rejouée en CI
(`recette_integration_historique_b` : 107 tests ; `recette_business_hote` : 18 tests), et les recettes
`recette_native_p2` chargent le code des commits épinglés plutôt que le code intégré.

Fichiers exclus (liste `EXCLUDED` du lanceur, chacun avec sa raison) :

- `studio/tests/test_studio_ci_guard.py` : outil propre à la branche Studio ;
- `studio/tests/test_studio_archive.py` : remplacé par `adapted/tests/test_studio_archive_p0.py` (fixture P0, 11 cas inchangés) ;
- `studio/tests/test_studio_template_archives.py` : remplacé par `adapted/tests/test_studio_template_archives_p0.py` (fixture P0, 7 cas inchangés) ;
- `studio/tests/test_studio_{api,arrangement_api,render_api,stream,templates_api}.py` : remplacés par `adapted/tests/test_studio_edit_hote.py` (montage `studio-edit` ouvert sur la vraie base ; mêmes cas, seuls l'en-tête Origin des POST et la session du vrai bootstrap sont alignés sur l'hôte) ;
- `automation/tests/test_automation_http.py` : remplacé par `adapted/tests/test_automation_http_hote.py` (stockage Automation adopté ; mêmes cas, session du vrai bootstrap pour les requêtes brutes) ;
- `business/tests/test_business_demo_api.py` : exécuté par `outils/recette_business_hote.py` avec le lanceur de démonstration (18 tests).

## Cliquet

`quarantaine-modules.json` associe chaque test en échec à sa cause. La CI (`--strict`) échoue si :

- un test hors quarantaine échoue (régression) ;
- un test en quarantaine réussit (il doit être retiré : la liste ne peut que diminuer) ;
- une entrée active ne correspond à aucun test ;
- un test est ignoré pour une autre raison qu'une exclusion de plateforme.

Une entrée peut être conditionnelle : `{"cause": …, "si": ["windows", "sans:tzdata"]}`. Conditions :
`windows`, `posix`, `root`, `sans:<module>`, `avec:<module>`. Hors de ses conditions, le test doit réussir.

## État au 05/12/2026

455 tests (452 sans `openpyxl`). La quarantaine compte 29 entrées, dont 5 conditionnelles ; en CI Linux (sans `openpyxl`, hors root), 452 tests, 27 entrées actives, 425 tests obligatoires.

Historique : 139 entrées à l'import (04/12) ; −43 avec l'adoption du registre d'opposition CRM (migration studio v4) ; −18 avec les fixtures P0 du Studio ; −1 avec le repli Europe/Paris sans base IANA (Windows) ; −18 `DemoApiTest`, déjà couverts par `recette_business_hote` (05/12) ; −14 avec l'ouverture du montage `studio-edit` sur la vraie base (05/12) ; −18 avec l'adoption du stockage Automation (05/12).

| Tests | Cause | Traitement prévu |
| --- | --- | --- |
| 13 | Creative : Origin exacte exigée, puis fournisseur fictif « demo » refusé par l'hôte (seul Runway, en sommeil) | décision produit |
| 3 | Creative / audio : route fermée hors démonstration isolée, ou origine exacte exigée | avec Creative |
| 3 | Business B2 : exécution des validations appelée sans configuration réelle (`None`, objet factice) | harnais (adaptation dédiée) |
| 3 | Creative : routes de catalogue non exposées par l'hôte | avec la décision Creative |
| 1 | Session propriétaire de l'intégration (jeton 8 h) au lieu de la clé | harnais, avec Creative |
| 1 | Creative : sauvegarde commune exigée pour le store métier | mettre à jour l'attente |
| 2 | PDF réel impossible en root (condition `root`, machine de développement) | aucun |
| 3 | `openpyxl`/`defusedxml` absents en CI : module de test Excel non importable et deux exports xlsx (condition `sans:openpyxl`) | épingler ces dépendances optionnelles en CI |
