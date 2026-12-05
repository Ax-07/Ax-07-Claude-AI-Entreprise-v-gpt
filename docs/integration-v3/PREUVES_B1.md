# B1 — prérequis A et portée du lot
01/12/2026. Vérification du workflow 46599893676, tentative 1, tête 814542edde5d5bd96d2f654b32984d268b069d46, terminé success, PR #9 brouillon. Neuf journaux récupérés, compteurs et conclusions contrôlés :
| Job ID | Contrôle | Compteurs |
|---|---|---|
| 142478178673 | P4 Linux | 2+33 OK, Chromium empaqueté, inventaire 77 |
| 142478178975 | UX P3 | success, artefact 15463855018 |
| 142478179093 | P4 Windows | 2+37 OK, Chromium empaqueté, inventaire 36, Setup compte standard |
| 142478179130 | Linux 3.11 | 535+9 OK |
| 142478179165 | Windows 3.11 | 535+9 OK |
| 142478179172 | Windows 3.10 | 535+9 OK |
| 142478179183 | Linux 3.13 | 535+9 OK |
| 142478179220 | Linux 3.10 | 535+9 OK |
| 142478179245 | Windows 3.13 | 535+9 OK |
Total 3338 exécutions, zéro skip unittest, FFmpeg/FFprobe réels 6/6 et deux P4. Les huit différences entre A qualifiée 982ad5a et 814542e sont uniquement des docs/integration-v3. A maintenue. Les nouvelles archives de cette CI documentaire ne sont pas retéléchargées indépendamment dans ce précontrôle ; les preuves complètes A restent attachées à 46532943393.
Avant publication B1 : arbres complets non tronqués comparés ; 157 chemins modifiés ou ajoutés, 6 fichiers hôtes modifiés (uniquement les chemins explicités ci-dessous), 0 suppression. Les ajouts comprennent 103 chemins métiers issus des SHA verrouillés (cinq adaptations Studio), 44 fichiers historiques de qualification conservés séparément et quatre nouveaux fichiers B1. Les modifications hôtes sont : `.github/workflows/tests.yml`, `ai_studio/module_coordination.py`, `ai_studio/module_native_backup.py`, `docs/integration-v3/AUDIT.md`, `docs/integration-v3/JOURNAL.md`, `docs/integration-v3/PORTES_VALIDATION.md`. Aucun changement de server.py, __main__.py, backup.py, db.py, approvals.py, local_ai.py, moteur financier, registre de migrations ni tests socle. Le nouveau job B1 est une étape obligatoire dans chaque matrice, sans réduire les compteurs historiques. Les tests autonomes copiés restent à adapter et qualifier sur l'hôte ; pas de résultat B1 anticipé.
B1 stockage autorisé réservé, aucun usage éditorial ou transport, aucun accès HTTP nouveau. B non clôturée, C non engagée. La documentation PHASE_B.md décrit les critères résiduels.
