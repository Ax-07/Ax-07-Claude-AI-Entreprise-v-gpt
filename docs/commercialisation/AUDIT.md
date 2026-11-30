# Chantier 06 — phase A, diagnostic validé le 30 novembre 2026

Base immuable : fa5af3acaec2b3f052a983c94bb463eaa9db0a3b (refonte-ux-ui-v2). Workflow 46285646408 : 7/7 jobs réussis, six matrices Python 3.10/3.11/3.13 Windows/Linux, 355 tests chacune, Chromium réussi ; journaux relus. Aucune fusion. Les PR 1–7 étaient ouvertes et brouillon. Les branches métiers sont indépendantes ; consolidation R03/R05/R07 et migrations restent des prérequis à la mise en production.

## Constats sources
- config.py : AI_STUDIO_HOME mélange ressources/config/.env/data ; SQLite WAL dans data/studio.db.
- __main__.py, demarrer.bat et demarrer.sh : Python externe, relance automatique du moteur ; ne pas réutiliser ce lancement en distribution.
- server.py et auth.py : HTTP loopback, contrôle Host, cookie et CSRF ; clé persistante et URL d'amorçage ; ne pas exposer les effets réels.
- video.py : PATH, chemins C:\\ffmpeg et C:\\Windows\\Fonts historiques. FFmpeg/FFprobe facultatifs pour le socle, navigateur Chromium pour certains PDF.
- local_ai_worker.py : venv, pip, torch/CUDA et téléchargement Wan ; exclus du premier paquet actif. Aucun téléchargement de modèle.
- backup.py : base principale, livrables, coffre ; pas toutes les bases/modules. Pas de migration d'entreprise existante en B.
- ai_studio/web et catalogue : ressources embarquées ; outils/tableau source de génération. CI existante teste le code mais ne fabrique pas d'exécutable.
- Pas de requirements.txt/pyproject.toml ni LICENSE racine sur la base ; métadonnées licence du dépôt original null. Droits sur code, images, polices, composants et SDK à établir avant redistribution. FFmpeg dépend de la compilation et des codecs ; non embarqué en B.

## Décisions validées
PyInstaller one-folder (contre Nuitka/cx_Freeze : intégration simple, pas de compilation C requise, taille/antivirus à mesurer) ; Inno Setup per-user phase C, conditions commerciales à vérifier (NSIS alternative, MSIX/WiX ultérieurs). Navigateur local pour MVP, WebView2 optionnel après mesure. Ed25519 phase F avec clé privée hors client, licence distincte des autorisations, export accessible après expiration. Licence perpétuelle + maintenance à étudier, prix non décidés. Aucune activation, achat, publication ni serveur commercial.

## Contrats provisoires et conflits
01 : DB.claim_task, réservation/règlement R05, autorisation exacte R07, migrations et verrou maintenance. 02 : project_id/revision/asset_id, SQLite dédié, sauvegarde logique et export vérifié. 03 : catalogue, BudgetPort/MediaPort, état incertain, consentement et transport sécurisé. 04 : ports sans effet réel, idempotence, versions et arrêt. 05 : organisation, événements, export et sauvegarde. Références inspectées : docs/socle/CONTRATS.md, docs/studio/ARCHITECTURE.md, docs/multimedia/PHASE_D.md, docs/automation/CONTRATS.md, docs/business/CONTRACTS.md. Conflits probables server.py/db.py/config.py/__main__.py/backup.py/frontends/workflows. Favoriser fichiers nouveaux, aucune fusion automatique.

## Portes de validation
B : chemin indépendant, diagnostic sans secret, lanceur fail closed, build et smoke Windows/Linux. C : installateur et préservation données. D : cycle de vie. E : onboarding. F : licences et modules. G : mises à jour signées. H : démo/assistance. I : juridique/économie. J : intégration autorisée. K : Windows vierge et recette complète. L : commercialisation interdite sans autorisation séparée. RGPD, consommateurs, AI Act, CRA, TVA, accessibilité et droits tiers à vérifier sur sources officielles et par conseil professionnel. Aucun statut de conformité ou compatibilité matérielle revendiqué.
