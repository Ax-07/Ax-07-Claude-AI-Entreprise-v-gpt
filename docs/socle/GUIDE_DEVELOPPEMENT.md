# Guide de développement parallèle
Dépôt de vérité : Ax-07/Ax-07-Claude-AI-Entreprise-v-gpt. Ne jamais modifier Ax-07/Claude-AI-Entreprise.
Relever la tête distante avant chaque intervention ; branche dédiée ; commits cohérents sans force push ; ne pas intégrer les autres branches sans coordination ; PR sans merge automatique.
Tests : python -m unittest discover -s tests -v ; python -m compileall -q ai_studio tests ; python -m outils.tableau.smoke_browser (Playwright/Chromium). Utiliser mocks et données fictives uniquement, jamais d'API payante sans accord.
CI existante déclenchée sur PR et push main. Ne pas affaiblir les tests. Documenter résultats réels et limites dans JOURNAL.md. Autorisation obligatoire pour opérations destructives, migrations irréversibles, architecture majeure, dépenses et fusions.
