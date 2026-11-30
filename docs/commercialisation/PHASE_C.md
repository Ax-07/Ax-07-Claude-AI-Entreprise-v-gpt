# Phase C — installateur de développement Windows

Base : clôture B e6218609430a243ab750fb5bc8f4ae1658cbb18f (CLOTURE_B.md). Inno Setup 6.7.1 préinstallé sur runner Windows Server 2025, vérification de version, empreinte et signature observée ; aucun téléchargement du compilateur ni achat. Conditions officielles à revoir avant production : https://jrsoftware.org/isinfo.php et https://jrsoftware.org/ishelp/. 

PrivilegesRequired=lowest, aucun service, aucun réseau, aucun lancement automatique, dossier Unicode fixe LocalAppData/Programs/Command HQ Développement distinct de LocalAppData/CommandHQ-Development. Refus des chemins non approuvés, reparse points et dossiers existants sans marqueur programme. Aucun UninstallDelete générique. Raccourcis Menu Démarrer et Bureau optionnel par utilisateur. HKCU uniquement. Manifestes de build intégrés. Pas de protection contre mutation hostile simultanée sous même compte ; arrêt préalable de l'application, cycle de vie complet phase D.

CI : compte local standard fictif temporaire créé par le harness du runner, SID et rôle non admin vérifiés ; Setup réellement exécuté sous ce compte. Installation silencieuse Unicode, empreintes des fichiers, raccourcis et HKCU, smoke réel, DB/reçu/sentinel fictif ; désinstallation et conservation, refus installation sur dossier données, réinstallation et conservation, seconde désinstallation. Rapport JSON et manifeste SHA-256, artefact distinct si succès. Aucune signature, release ou diffusion commerciale. Server 2025 ne remplace pas un Windows client vierge. C ouverte jusqu'à preuve.

## Première CI
46453456223 : Linux vert, Windows build/smoke/FFmpeg/Chromium/inventaire et artefact réussis. Compilation setup bloquée avant ISCC : ProductVersion PE = 0.0.0.0. Vérification corrigée vers bannière propre du compilateur, version 6.7.1 maintenue ; recette standard non exécutée sur ce premier run.

46453918844 : Linux vert et Windows programme/FFmpeg/Chromium/inventaire verts ; /? affiche uniquement usage et pas version moteur. Correctif : capturer la sortie de compilation réelle, vérifier code retour et version exacte avant exécution/upload de Setup. Pas de relâchement du contrôle, pas d'artefact Setup sur échec.

46454301432 : compilation Inno Setup 6.7.1 réussie, Setup.exe réel produit ; recette échouée avant installation sur Start-Process -Credential (The parameter is incorrect). Nouveau harness : tâche planifiée temporaire password-logon sous le même compte standard, RunLevel Limited, vérification SID/rôle dans enfant inchangée, suppression tâche et compte en finally ; aucun secret affiché. Pas d'artefact Setup tant que recette échouée.
