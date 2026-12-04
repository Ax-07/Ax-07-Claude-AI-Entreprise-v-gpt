# Tests propres aux modules

Ces suites viennent des branches métier épinglées par la CI :

| Module | Branche d'origine | Commit épinglé |
| --- | --- | --- |
| `studio/` | `integration-studio-arrangement` | `812958fb` |
| `automation/` | `integration-automation-builder` | `f51433c9` |
| `multimedia/` | `integration-video-cloud` | `05ecf7c2` |
| `business/` | `integration-business-management` | `74ab7b46` |

Avant leur import ici, elles ne tournaient que sur ces branches, contre leur propre version des modules.
Les recettes `outils/recette_native_p2.py` testent les échanges entre modules, mais en chargeant le code
des commits épinglés : le code des modules de la branche d'intégration n'était donc couvert qu'à 2–19 %.

Lancer : `python -m outils.ci_modules_tests` (en CI : `--strict`, aucun test ignoré hors plateforme).

## Quarantaine

`quarantaine.json` liste les tests qui échouent contre le code intégré, avec leur cause. La CI échoue si :

- un test hors quarantaine échoue (régression) ;
- un test en quarantaine réussit (il doit être retiré : la liste ne peut que diminuer) ;
- une entrée ne correspond à aucun test.

État à l'import (04/12/2026) : 424 tests, 297 obligatoires, 127 en quarantaine.

| Tests | Cause | Nature |
| --- | --- | --- |
| 40 | CRM : schéma et registre d'opposition non initialisés par l'hôte intégré | adoption à terminer (initialisation CRM) |
| 18 | Studio : le verrou P0 du socle exige `studio.db`, absent du harnais d'origine | harnais à adapter |
| 13 | Service non adopté par l'hôte (503) | adoption à terminer |
| 12 | Automation : stockage indisponible hors adoption native | adoption à terminer |
| 11 | Creative : origine financière et garde héritée propres à l'intégration | attentes à mettre à jour |
| 10 | Session propriétaire de l'intégration (jeton 8 h) au lieu de la clé | harnais à adapter |
| 9 | Route fermée hors démonstration isolée ou origine exacte exigée | décision produit (ouverture des routes) |
| 5 | Business : configuration factice incompatible avec l'hôte intégré | harnais à adapter |
| 5 | Business : API de démonstration intégrée différente | attentes à mettre à jour |
| 3 | Creative : routes de catalogue non exposées par l'hôte | adoption à terminer |
| 1 | Creative : sauvegarde commune exigée pour le store métier | attentes à mettre à jour |

Chaque lot de reprise traite une ou plusieurs catégories, puis retire les tests corrigés de la quarantaine.
