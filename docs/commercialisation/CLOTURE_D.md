# Clôture logicielle D — 30 novembre 2026

**D clôturée en développement sur 6af61d2a29a8a6649d5dba1e06d808fa3b84d5a0.** B et C préservées. Aucune autorisation de production ou de redistribution.

## Preuves CI
- Distribution 46474975997 : 2/2, jobs 142046573946 et 142046574345. Windows 37/37, Linux 32/37 (4 Windows-only et FFmpeg absent du runner build). Chromium empaqueté Windows/Linux, FFmpeg réel Windows, réouverture et révocation, crash/reprise, arrêt propre.
- Tests 46474989080 : 7/7, jobs 142046805196, 142046805740, 142046805785, 142046805871, 142046805948, 142046805954, 142046805965. 392 tests par matrice, Windows 392/392, Linux 388/392 (4 Windows-only), FFmpeg réel sur les six matrices et UX Chromium vert. Neuf journaux récupérés et contrôlés. Dernière matrice Windows 3.10 : 392/392 en 552,943 s, aucune annulation.
- Le diff depuis 3eaf4278 ne modifie que smoke_browser.py, verify_windows_icon.py et PHASE_D.md, pas le runtime ou l'installateur.
- EXE Windows réel : callback tray synthétique, fenêtre popup propriétaire du PID/thread testé, libellés et rectangles natifs, clics SendInput dans le popup, PACKAGED NATIVE MENU OPEN OK et STOP OK ; ancienne session refusée, NIM_DELETE et état stopped, fin de session synthétique. Notifications acceptées par Explorer, pas de constat humain du ballon ni clic physique sur l'icône Explorer. Les deux groupes PE contiennent les six tailles HQ.

## Contrôle indépendant
Quatre archives téléchargées et SHA-256 recalculés, CRC et tailles vérifiés :
- Windows 15405081869 : f6904bd2e08514ea472a04bd4bbfd3c2a7a00c1eb15b8f405d19b4145b0acc00 ; 34 fichiers, 325 composants, 2 notices.
- Linux 15405705842 : af10492067b0825a5d8a96b4fdaab3bd76289f0f32960eca541fdeb7d953b51e ; 75 fichiers, 352 composants, 9 notices.
- Setup 15405226593 : 434ad48b0d8b387eb25715ad058ccba9b78827079520b1b1e25b14a38aa671a1.
- UX 15404049163 : 1023290877539d623bbaac1c96d308e3bcfdbbcd90bc8386c138ea4ef7a99384 ; 7 PNG décodés, largeurs 375/768/1440, cinq vues inspectées visuellement.
109/109 fichiers et onze notices conformes ; 677 composants et références du graphe SBOM valides. Manifestes/SBOM identiques entre Setup et paquet Windows. ICO reconstruit indépendamment, SHA-256 8f1d0fb4e02c6792675e773e157fc922f492b8f335e93e63182bb17d2dfef68c, SHA Git blob 4bc41b1cb2bf577115aa408e49decd359998e344 ; lecture directe des ressources RT_GROUP_ICON et RT_ICON des deux PE : 12/12 images exactes (16/32/48/64/128/256 px).
Setup 11093777 octets SHA-256 97e385053468fca344e98ed53c70ce7338aa6a921b55da6a59d71fe21bd6f7cb ; rapport de9c10233ae6d5254fb2d8ba3ac4a9862e4f4678c76d4b40939b4caa12362153 ; provenance 6af61d2a/6af61d2a, 8 contrôles vrais, 34 fichiers installés, trois empreintes avant/après égales (DB 588f4bc89d0ce158d8e9ec95d9fc986a92aaad9a04b427d4c8a669aa12046dd6, reçu 339dd492f41cc4916a36bd54c32e2ab23ad01a87ddd7f8743d9752cae7f3d1be, témoin 08febc9461f848f345b91b1549bce0aa37626912fc39f95959d84e269f423a27).
Exécution indépendante Linux téléchargé dans profil fictif : refus double instance diagnostic, réouverture même port, ancienne session 401, nouvelle session active, arrêt 202 code 0, état stopped, DB et reçu intacts. Diagnostic explicite FFmpeg/FFprobe préinstallés : huit encodeurs, aucun test matériel GPU.
 
## Portée
Navigateur système sécurisé, pas de WebView ni nouveau moteur ; fermer l'onglet conserve l'instance, pas de minimisation forcée d'un navigateur partagé. Runner Windows Server 2025, pas Windows 10/11 client vierge ; aucune preuve de notification effectivement lue par une personne. Les prérequis B/C de signature, redistribution, audit production et qualification client restent applicables. Aucune activation, achat, appel API payant, téléchargement de modèle, migration réelle, publication ou fusion. E peut être engagée dans le profil développement isolé uniquement.
