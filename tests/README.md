# Tests

Tous les tests utilisent un faux modèle et des données fictives : ils ne coûtent rien et n'envoient rien. Ils sont rejoués à chaque PR par la CI (`.github/workflows/tests.yml`), sous Windows et sous Linux.

## Deux familles, deux lanceurs

| Dossier | Ce qui est testé | Lanceur | Règle |
| --- | --- | --- | --- |
| `tests/` hors `modules/` | Le socle : moteur, budget, validations, ventes, gestion commerciale, vidéo, sauvegardes, sécurité, tableau de bord | `python -m outils.ci.ci_socle_tests --expected 817` | Nombre exact de tests (valeur de `tests.yml`, à mettre à jour quand on en ajoute), aucun test sauté |
| `tests/modules/` | Les briques internes des quatre modules, dont les tests ont été écrits sur leurs anciennes branches séparées | `python -m outils.ci.ci_modules_tests --strict` | Quarantaine à cliquet : voir [modules/QUARANTAINE_MODULES.md](modules/QUARANTAINE_MODULES.md) |

Les dossiers du socle ont un `__init__.py`, ce qui permet au lanceur du socle de les explorer. `tests/modules/` n'en a pas, exprès : le lanceur du socle n'y descend pas.

## Les tests du socle, par sujet

| Dossier | Ce qu'il teste |
| --- | --- |
| `moteur/` | Agents, tâches et dépendances, missions, fournisseurs IA, permissions, qualité, discussion avec le PDG, espace de fichiers |
| `budget/` | Plafonds, réservations avant appel, réconciliation, dépenses d'IA à vérifier |
| `validations/` | File de validation, relecture juridique, envois sortants |
| `ventes/` | Offres, commandes et Stripe, prospection, boîte mail, suivi après livraison, rapports, SEO |
| `gestion_commerciale/` | Devis, factures, acomptes, avoirs, envoi au client, CRM, pipeline, support, marketing, recettes et URSSAF, profil légal |
| `video/` | Agent Vidéo, réglages des voix, montage (ligne de commande, rendu automatique, formats, publication), retrait des IA locales |
| `sauvegardes/` | Sauvegardes complètes et chiffrées, maintenance, stores des modules, migrations, remise à zéro |
| `securite/` | Cloisonnement, confidentialité des journaux, réseau, PDF isolé |
| `tableau_de_bord/` | Routes GET et POST, menu, construction de la page, cycle de vie, performance des lectures |
| `integration/` | Ports et contrats entre le socle et les modules, adoption d'Automation et du CRM, mode individuel |
| `outillage/` | Les outils de développement eux-mêmes (couverture, prévol, compatibilité Python 3.10) |

Restent à la racine les fichiers partagés, que beaucoup d'autres importent par leur nom : `test_core.py` (base `Base`, faux modèle), `test_server.py` (serveur de test `ServerBase`), `test_commerce.py`, `legal_fixtures.py` et `local_ai_fixture.py`. Ils doivent y rester. `fixtures/` contient un petit site pour les tests SEO.

Un fichier de test qui en importe un autre rangé dans un dossier écrit le nom complet : `from gestion_commerciale.test_factures import …`.

## `tests/modules/`

| Dossier | Module testé (code dans `ai_studio/`) |
| --- | --- |
| `automation/` | Automation Center (`automation/`) : workflows, simulation, planificateur, permissions, reprise |
| `business/` | Gestion commerciale (`business/`) : CRM, oppositions, pipeline, devis, support, marketing, imports et exports |
| `creative/` | Creative (`multimedia/`) : file de génération, fournisseurs simulés, médias, contrats financiers. `contracts_finance_r05.py` et `contracts_finance_http.py` ne commencent pas par `test_` : ils sont joués par `outils/recettes/recette_integration_historique_b.py` |
| `studio/` | Montage vidéo (`studio/`) : projets, archives, flux, rendu FFmpeg, effets, modèles, propositions. `recette_studio_socle.py` est importé par `adaptations/test_studio_socle_hote.py` |
| `adaptations/` | Tests d'origine rejoués avec une mise en place alignée sur l'application actuelle (session, dossier de données, sauvegarde) ; les originaux correspondants sont exclus du lanceur (`EXCLUDED`) |

## Lancer une partie seulement

Depuis la racine du dépôt :

```
python -m unittest discover -s tests -p "test_factures.py"           # un fichier, où qu'il soit rangé
python -m unittest discover -s tests/gestion_commerciale -t tests    # un dossier entier
python -m unittest discover -s tests -p "test_studio*.py"            # tous les fichiers d'un même préfixe
python -m outils.ci.ci_modules_tests                                 # tous les tests des modules
```

`-t tests` est nécessaire quand on lance un seul dossier : il garde `tests/` comme point de départ des imports.
