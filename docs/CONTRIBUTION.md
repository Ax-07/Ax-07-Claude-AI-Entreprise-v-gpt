# Contribution et revue

Convention à partir de 08.01 : `type(portée): description en français`. Types : docs, fix, feat, refactor, test, ci, chore. Exemple : `docs(08.01): cartographier les contrats et dépendances`. Ne pas réécrire les anciens commits. Aucun quota artificiel de commits ; séparer changements de comportement, style, dépendances et documentation quand leur revue le justifie.

Chaque intervention/PR indique : objectif, défaut démontré, alternatives envisagées, dépendances et références préimages, décision et limites, diff par domaine, preuve locale/CI et revue humaine à obtenir. Conserver les preuves datées et références exactes ; déclarer explicitement ce qui n'a pas été testé. Une CI verte ne vaut ni validation manuelle ni autorisation d'exploitation. Ne pas mélanger refonte UX et sécurité. Aucun reformatage global, import supprimé sans preuve d'absence d'effet ou nouveau moteur parallèle.

Travailler exclusivement sur la branche autorisée. Toute nouvelle dépendance, changement de règle, tag, fusion, activation ou effet réel requiert le périmètre et les autorisations appropriés. En 08.01 : integration-command-hq-v3, PR #9 brouillon ; préserver les six sources, main, P0/R05/R07/R09/P2 et 08.00 ; pas de 08.02 avant porte. Consulter [architecture](integration-v3/ARCHITECTURE_08_01.md) et [état](integration-v3/ETAT_DU_PROJET.md).
