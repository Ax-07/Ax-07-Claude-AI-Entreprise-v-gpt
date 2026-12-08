# Tests

Tous les tests utilisent un faux modèle et des données fictives : ils ne coûtent rien et n'envoient rien. Ils sont rejoués à chaque PR par la CI (`.github/workflows/tests.yml`), sous Windows et sous Linux.

## Deux familles, deux lanceurs

| Dossier | Ce qui est testé | Lanceur | Règle |
| --- | --- | --- | --- |
| `tests/` (fichiers `test_*.py` à la racine) | Le socle : moteur, agents, budget, validations, serveur et tableau de bord, commerce, ainsi que les fonctions réelles ajoutées depuis le 04/12 (factures, CRM réel, support, marketing, rendu automatique du montage…) | `python -m outils.ci.ci_socle_tests --expected 817` | Nombre exact de tests (valeur de `tests.yml`, à mettre à jour quand on en ajoute), aucun test sauté |
| `tests/modules/` | Les briques internes des quatre modules, dont les tests ont été écrits sur leurs anciennes branches séparées | `python -m outils.ci.ci_modules_tests --strict` | Quarantaine à cliquet : voir [modules/QUARANTAINE_MODULES.md](modules/QUARANTAINE_MODULES.md) |

Le lanceur du socle ne descend pas dans `tests/modules/` : les sous-dossiers sans `__init__.py` ne sont pas explorés par `unittest`.

## `tests/modules/`

| Dossier | Module testé (code dans `ai_studio/`) |
| --- | --- |
| `automation/` | Automation Center (`automation/`) : workflows, simulation, planificateur, permissions, reprise |
| `business/` | Gestion commerciale (`business/`) : CRM, oppositions, pipeline, devis, support, marketing, imports et exports |
| `creative/` | Creative (`multimedia/`) : file de génération, fournisseurs simulés, médias, contrats financiers. `contracts_finance_r05.py` et `contracts_finance_http.py` ne commencent pas par `test_` : ils sont joués par `outils/recettes/recette_integration_historique_b.py` |
| `studio/` | Montage vidéo (`studio/`) : projets, archives, flux, rendu FFmpeg, effets, modèles, propositions. `recette_studio_socle.py` est importé par `adaptations/test_studio_socle_hote.py` |
| `adaptations/` | Tests d'origine rejoués avec une mise en place alignée sur l'application actuelle (session, dossier de données, sauvegarde) ; les originaux correspondants sont exclus du lanceur (`EXCLUDED`) |

## Lancer une partie seulement

```
python -m unittest tests.test_factures -v                  # un fichier du socle
python -m unittest discover -s tests -p "test_studio*.py"  # un groupe du socle
python -m outils.ci.ci_modules_tests                          # tous les modules
```

Les fichiers annexes `legal_fixtures.py` et `local_ai_fixture.py` sont des données de test partagées ; `fixtures/` contient un petit site pour les tests SEO.
