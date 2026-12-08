# Suites des modules sur le code intégré — quarantaine et périmètre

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
- `business/tests/test_business_b2.py` : remplacé par `adapted/tests/test_business_b2_hote.py` (vraie configuration de l'hôte au lieu de `None`/objet factice ; refus SMTP vérifiés sur le message d'opposition ; une demande en attente est refusée dès l'autorisation) ;
- `business/tests/test_business_demo_api.py` : exécuté par `outils/recette_business_hote.py` avec le lanceur de démonstration (18 tests).

Tests hors périmètre (liste `OUT_OF_SCOPE` du lanceur, non exécutés, chaque identifiant doit exister) :

- 18 tests de l'API Creative complète (réglages, catalogue, soumission, approbation, aperçus, fournisseur fictif « demo ») : l'hôte n'expose que `/api/creative/jobs` (Runway seul, simulé) et `/api/creative/finance` ; décision du 05/12/2026 (Runway seul, en sommeil). Le port exposé est testé par `tests/test_creative_port_hote.py`.
- 3 tests du contrat R05 antérieur (adaptateur financier refusé, sauvegarde ordinaire du store Creative), remplacé par l'adoption P2 : `adapted/tests/test_cloud_backup_p2.py`, `tests/test_maintenance_native.py`, `tests/test_creative_port_hote.py`.

Ouvrir l'API Creative complète (décision produit, fournisseur payant) remettrait ces 18 tests dans le périmètre.

## Cliquet

`quarantaine-modules.json` associe chaque test en échec à sa cause. La CI (`--strict`) échoue si :

- un test hors quarantaine échoue (régression) ;
- un test en quarantaine réussit (il doit être retiré : la liste ne peut que diminuer) ;
- une entrée active ne correspond à aucun test ;
- un test est ignoré pour une autre raison qu'une exclusion de plateforme.

Une entrée peut être conditionnelle : `{"cause": …, "si": ["windows", "sans:tzdata"]}`. Conditions :
`windows`, `posix`, `root`, `sans:<module>`, `avec:<module>`. Hors de ses conditions, le test doit réussir.

## État au 08/12/2026

433 tests exécutés (430 sans `openpyxl`), 21 hors périmètre. Il ne reste en quarantaine que 4 entrées conditionnelles :

| Tests | Cause | Condition |
| --- | --- | --- |
| 1 | PDF réel impossible en root (navigateur sans bac à sable) | `root` : machine de développement seulement |
| 3 | `openpyxl`/`defusedxml` absents : module de test Excel non importable et deux exports xlsx | `sans:openpyxl` |

En CI, les jobs tournent sans `openpyxl` (les 3 entrées Excel sont actives) ; le job Linux / Python 3.13 rejoue en plus toutes les suites dans un environnement virtuel avec `qualification/integration-v3/requirements-excel.txt` (versions et empreintes épinglées), où ces 3 tests doivent réussir.

Historique : 139 entrées à l'import (04/12) ; −43 avec l'adoption du registre d'opposition CRM (migration studio v4) ; −18 avec les fixtures P0 du Studio ; −1 avec le repli Europe/Paris sans base IANA (Windows) ; −18 `DemoApiTest`, déjà couverts par `recette_business_hote` (05/12) ; −14 avec l'ouverture du montage `studio-edit` sur la vraie base (05/12) ; −18 avec l'adoption du stockage Automation (05/12) ; −3 avec l'adaptation B2 et −21 classés hors périmètre (05/12) ; −1 avec le retrait de la facturation de démonstration (06/12, ADR-020). Le 08/12, la recette I1 du Studio (18 tests, `adapted/tests/test_studio_socle_hote.py`) entre dans le lanceur, sans quarantaine.
