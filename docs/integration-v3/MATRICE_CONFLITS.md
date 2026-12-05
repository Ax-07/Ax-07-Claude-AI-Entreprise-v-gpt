# Matrice des divergences de blobs (V2 -> chantiers)
X = blob différent ou ajouté ; SUPPR = absent alors que présent en V2 ; — = identique à V2. Liste limitée aux chemins modifiés par au moins deux des branches 01–05. La colonne 06 est informative.
| Chemin | 01 | 02 | 03 | 04 | 05 | 06 |
|---|---|---|---|---|---|---|
| `.github/workflows/tests.yml` | X | X | X | X | X | X |
| `ai_studio/__main__.py` | X | — | X | — | — | — |
| `ai_studio/approvals.py` | X | — | — | — | X | — |
| `ai_studio/backup.py` | X | — | X | — | X | — |
| `ai_studio/commerce.py` | X | — | — | — | X | — |
| `ai_studio/db.py` | X | — | — | — | X | — |
| `ai_studio/local_ai.py` | X | SUPPR | — | — | — | — |
| `ai_studio/local_ai_worker.py` | X | SUPPR | — | — | — | — |
| `ai_studio/prospects.py` | X | — | — | — | X | — |
| `ai_studio/server.py` | X | X | X | X | X | — |
| `ai_studio/tools/business.py` | X | — | — | — | X | — |
| `ai_studio/tools/commerce.py` | X | — | — | — | X | — |
| `ai_studio/web/index.html` | X | X | X | X | X | — |
| `docs/IA_LOCALES.md` | X | SUPPR | — | — | — | — |
| `outils/tableau/index_source.html` | X | X | X | X | X | — |
| `outils/tableau/smoke_browser.py` | X | X | X | X | X | — |
| `tests/test_backup_full.py` | X | — | — | — | X | — |
| `tests/test_local_ai.py` | X | SUPPR | — | — | — | — |
18 chemins partagés, dont 5 communs aux cinq. Divergence ne signifie pas conflit Git certain. Les SHA exacts figurent au TSV.
Priorité critique : serveur (auth/session/Host/Origin/CSRF, routes fermées), DB (R09 et CAS), backup (P0 et témoin P2), approvals/commerce/tools (R05/R07, réservations exactes, idempotence). Hôte comme référence ; revue par fonction et tests de refus. __main__ : CLI explicite, aucun démarrage automatique. HTML : maintenir source et généré concordants, préserver ville et navigation ; smoke_browser : réunir parcours sans supprimer les anciens. CI : maintenir Windows/Linux x Python 3.10/3.11/3.13, six suites, Chromium et deux P4. local_ai/local_ai_worker : vérifier processus isolés et refus, aucun téléchargement. Les divergences exclusives du socle ne doivent pas être écrasées par des fichiers inchangés V2 dans les branches autonomes. Aucun merge ni résolution automatique effectués en A.
