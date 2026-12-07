# Contribution et revue

Mise à jour le 06/12/2026. Remplace les règles du chantier 08.01 (branche `integration-command-hq-v3`, PR #9), devenues sans objet depuis le passage sur `main` le 05/12/2026.

## Branches et PR

- `main` est la branche de référence. Chaque lot de la [feuille de route](FEUILLE_DE_ROUTE.md) part de `main` sur une branche `reprise/<sujet>` et revient par une PR.
- Une PR ne mélange pas un changement de comportement avec un reformatage ou un déplacement de fichiers sans rapport.
- Fusion (commit de fusion) seulement quand les 6 jobs de CI sont verts. Un job relancé après un échec intermittent est signalé dans la PR et dans [CONTINUITE.md](CONTINUITE.md).
- Ne jamais réécrire l'historique publié (pas de `push --force` sur `main`, pas de rebase de commits fusionnés).

## Tests en local (07/12/2026)

La CI rejoue tout à chaque PR ; en local, on teste de façon ciblée et on ne relance la suite complète que si le risque le justifie.

- **Par défaut** : `ruff check .`, les tests des fichiers modifiés et de ceux qui en dépendent directement (`python -m unittest discover -s tests -p "test_<sujet>*.py"`), et le parcours navigateur concerné si l'écran change (`outils.tableau.smoke_browser`, `smoke_recette_locale`).
- **Suite complète en local** (socle `ci_socle_tests`, modules `ci_modules_tests --strict`, recettes d'intégration, recette P4) seulement pour : une migration de la base, la sauvegarde ou la restauration, la sécurité du serveur (accès, gardes, origine), l'exécutable de bureau (P4), ou un déplacement de code touchant beaucoup de fichiers.
- Dans tous les cas, fusion seulement CI verte ; la PR dit ce qui a été lancé en local.

## Contenu d'une PR

- **Description** : objectif, ce qui change pour le propriétaire, ce qui ne change pas, limites, et ce qui a été vérifié en local (commandes exactes). Ce qui n'a pas été testé est dit explicitement.
- **Tests** : tout nouveau comportement arrive avec ses tests (faux modèle, coût nul, aucun `skip`) ; `--expected` est mis à jour dans `.github/workflows/tests.yml`.
- **Données** : migrations additives seulement (`schema_migrations.py`, une étape par version, jamais réécrite) ; aucune donnée existante effacée sans décision.
- **Décisions** : un choix d'architecture, une nouvelle dépendance ou un retrait de fonction donne une entrée ADR dans [socle/DECISIONS.md](socle/DECISIONS.md).
- **Suivi** : une entrée dans le journal de [CONTINUITE.md](CONTINUITE.md) ; [ETAT.md](ETAT.md) et la feuille de route sont mis à jour si l'état du produit change.

## Messages de commit

Titre court en français qui dit ce qui change (`Finances : livre des recettes et récapitulatif URSSAF`), corps qui explique le pourquoi et les limites. La convention `type(portée): description` du chantier 08.01 reste acceptée.

## Règles permanentes

- Toute action externe (email, paiement, publication, envoi de document) passe par la file de validation.
- Aucun secret dans le dépôt : `.env` reste local ; seul `.env.example` (sans valeurs) est versionné.
- Python 3.10+ et bibliothèque standard, sauf exception notée dans les décisions (aujourd'hui `cryptography`).
- Une CI verte ne remplace pas l'essai du propriétaire sur son PC pour ce qui touche son usage réel.
