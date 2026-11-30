# Architecture du socle — référence initiale
Référence auditée : fa5af3acaec2b3f052a983c94bb463eaa9db0a3b (V2, 29 novembre 2026).
Python, serveur HTTP local (server.py/auth.py), SQLite (db.py), orchestrateur séquentiel (orchestrator.py/runner.py), registre d'outils (tools/), fournisseurs (llm.py/tts.py), frontend HTML/CSS/JS généré par outils/tableau/build.py. IA locale : worker séparé, option expérimentale à isoler.
Cible approuvée le 30/11/2026 : monolithe modulaire, SQLite conservé, services communs et adaptateurs fournisseurs. Aucun changement majeur sans accord distinct.
