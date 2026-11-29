# Command HQ V2 — premier lot

Objectif : conserver la ville et les parcours métier, rendre les décisions prioritaires et les pages lisibles.

- Navigation par pages et historique du navigateur, retour contextuel dans les détails ; menu mobile.
- Bandeau de décisions, mode test, plafonds, dernière actualisation, CA hors test et résultat vérifié.
- Centre de décisions filtrable ; statut d'exécution renvoyé par l'API ; confirmation des incidents.
- Sélecteur de pôle et zoom, réduction des animations, clavier et focus de modale.
- Graphique des tâches et détail quotidien distinct ; source HTML resynchronisée et test de non-régression.

## Validation

`python outils/tableau/build.py` puis `python -m unittest discover -s tests -v`.
Vérifier dans un navigateur avec une base fictive : navigation rapide, retour, filtrage, validations, état incertain, affichage 375/768/1440 px, clavier, carte, captures du studio vidéo. Aucun service externe réel nécessaire.

## Suite

Fiches agents et missions enrichies, CRM, Studio vidéo autonome, explorateur de livrables, paramètres éditables et maintenance, métriques commerciales et XP basés sur la valeur, tests navigateur. Les changements du moteur et des permissions restent hors de ce premier lot. Les notes UX de l'audit ne sont pas toutes réalisées.

## Deuxième lot

- Fiches agents (mission, modèle, droits du rôle, coûts, tâches, règles RH), commandes avec filtres et recherche, dossiers avec échéance et montant.
- Studio vidéo et médiathèque en lecture seule, avec aperçus authentifiés existants et décisions humaines conservées.
- Maintenance en lecture seule (sauvegardes et état du moteur), recherche des livrables et distinction des fichiers binaires.
- Protection contre les réponses GET d'anciens écrans lors d'un changement de navigation.

La configuration des voix, des chaînes et des budgets, le téléchargement sécurisé des fichiers binaires, la refonte XP, les véritables étapes métier et les tests navigateur restent à faire.

### Compléments du lot 2

Équipe IA en page dédiée (cartes/tableau, recherche et état), ville accessible séparément. Téléchargements des fichiers de l’espace de travail en pièce jointe forcée (50 Mo maximum, session propriétaire obligatoire) et aperçus texte bornés. Tests API ajoutés. L'état réel du navigateur reste à vérifier.
