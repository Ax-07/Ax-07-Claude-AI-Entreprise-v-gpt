# Outils

Scripts de développement et de vérification. Rien ici ne tourne dans l'application elle-même (`ai_studio/`), sauf la page du tableau de bord, générée depuis `tableau/`. Tous se lancent depuis la racine du dépôt avec `python -m outils.<dossier>.<script>`.

| Dossier | À quoi ça sert | Exemples |
| --- | --- | --- |
| `tableau/` | Source du tableau de bord : `index_source.html` et `icons.json`. Après une modification, régénérer la page servie : `python outils/tableau/build.py` (écrit `ai_studio/web/index.html`) | `build.py` |
| `carte/` | Dessin de la carte isométrique (vue ville et bureaux), à relancer seulement si on change le dessin | `gen_carte.py` |
| `ci/` | Lanceurs de tests et mesures de la CI | `ci_socle_tests` (tests du socle, nombre exact), `ci_modules_tests` (tests des modules, quarantaine), `couverture` et `couverture_recette` (couverture des lignes), `audit_architecture_0801` (contrôle du checkout), `perf_socle` (mesures de lectures SQL) |
| `recettes/` | Recettes d'intégration : scénarios complets sur des profils fictifs jetables, qui croisent le socle et les modules | `recette_integration_b` à `b8` (Creative et montage), `recette_native_p2` (sauvegardes des stores), `recette_automation_hote`, `recette_business_hote`, `recette_marketing_hote`, `recette_integration_historique_b` (contrats financiers Creative) |
| `parcours/` | Parcours dans un vrai navigateur Chromium (Playwright), sur données fictives | `smoke_browser` (tableau de bord), `smoke_studio_timeline`, `smoke_studio_publication`, `smoke_creative_*`, `smoke_recette_locale`, `verify_marketing_native_artifact` |
| `distribution/` | Fabrication et vérification de l'exécutable de bureau (P4) dans la CI, à partir d'un commit épinglé ; `crypto/` contient les notices de licence embarquées (fichiers épinglés par empreinte, ne pas modifier) | `compose_distribution_p4`, `recette_distribution_p4` |
| `local/` | Outils à lancer sur ton PC | `demo_locale` (essayer l'application sur un profil fictif, voir `docs/DEMONSTRATION.md`), `recette_individuelle`, `prevol_local` (vérifier la configuration sans rien lancer) |

Les commandes exactes jouées à chaque PR sont dans `.github/workflows/tests.yml` ; celles à lancer avant de pousser sont dans `docs/CONTINUITE.md`.
