# Preuves complémentaires A — contrôle indépendant
## Journaux historiques (récupérés et examinés, 62/62)
| Workflow | Jobs | Compteurs constatés |
|---|---:|---|
| 46501224504 | 9 | 535+9 x6, 2+37 Windows, 2+33 Linux, UX |
| 46482830470 | 9 | 535+9 x6, 2+37 Windows, 2+33 Linux, UX |
| 46474245337 | 7 | 438 + (27+1+2+9+1) x6, UX |
| 46474232225 | 7 | 433 + (27+1+2+9+1) x6, UX |
| 46483013260 | 9 | 472 x6, (17+3+11+4+11) x2, UX |
| 46504586649 | 7 | (489+112+4+7+3+9+10+9+10+2) x6, UX, deux marqueurs de vérification du transfert |
| 46484454015 | 7 | mêmes 655 x6, UX, deux marqueurs indépendants de transfert |
| 46512741316 | 7 | (485+2+1) x6, UX |
Aucun job échoué. Studio : six skips Job Object non applicable Linux sur 12 suites, aucun skip média ; autres résumés unittest sans skip. FFmpeg/FFprobe exécutés dans les suites socle/Studio/Creative/Automation ; Commerce : FFprobe sur vidéos vérifié hors CI ci-dessous, pas de marqueur littéral de version dans les journaux lus. Statuts UX success, logs récupérés.
## Archives (26/26 SHA-256 GitHub recalculés, CRC OK, 552 fichiers, 164 PNG)
| Run | IDs |
|---|---|
| 46501224504 | 15419266594,15419021228,15418471882,15418466334,15418366269,15417762257,15417762138 |
| 46482830470 | 15409296019,15408616951,15408467416,15408402192,15407358823,15407284687,15407059326 |
| 46474245337/46474232225 | 15405725389,15404093981 |
| 46483013260 | 15409705003 |
| 46504586649/46484454015 | 15420640400,15408199902 |
| 46512741316 | 15424605440,15424385693,15423893316,15423234763,15422759034,15422509783,15422499922 |
P4 : quatre paquets historiques vérifiés, chaque Windows 36 fichiers/341 composants/2 notices et Linux 77/368/9. Correspondance exacte manifestes et fichiers, hashes SBOM, références de graphe, notices. ICO 16/32/48/64/128/256 reconstruits depuis RT_GROUP_ICON/RT_ICON de chacun des deux EXE et deux Setup : SHA-256 8f1d0fb4e02c6792675e773e157fc922f492b8f335e93e63182bb17d2dfef68c. Deux payloads exacts 38 fichiers, SHA et CRC, manifestes/SBOM identiques au Setup et paquet Windows. Setup 8 contrôles vrais et 3 empreintes avant/après identiques par rapport, SHA des rapports et exécutables vérifiés. Double provenance host + pin D 6af61d2a29a8a6649d5dba1e06d808fa3b84d5a0 ; quatre manifestes composition comparés par paire JSON, 27 blobs correspondant à l'arbre Git non tronqué du pin. Pas d'exécution locale des binaires. Première assertion du vérificateur indépendant confondait les entrées SBOM d'analyse avec les fichiers empaquetés ; corrigée pour sélectionner les refs file: uniquement. Aucun fichier source ni preuve modifié.
Automation : 15408199902 et 15420640400, deux manifestes 32 sources/3 raccordements avec hashes identiques par paire ; patchs octet pour octet et SHA conformes, P2 f5909d1fc1576feb98427039edd90c77be1eaf199ea971a1b566d9a2e230b036, candidat fface0983fe5a3ca6578e5a21c148ba86279ff8e25cc4c46786ab3dea733bb69 ; flags authorization/automatic_worker/commercial_release tous false. Aucun nouveau patch appliqué à un hôte ; vérificateurs natifs 2/2 par workflow dans les logs.
Marketing : 6 ZIP natifs, 108 fichiers manifestés SHA/taille, 12 MP4 H.264 vérifiés avec ffprobe local, 54 JSON de preuves/dossiers avec digest canonique recalculé, aucune autorisation ni effet réel. 6 manifestes P2 natifs version 1 (distincte du format de sauvegarde commune v4, première assertion de l'audit corrigée d'après module_native_backup.py), SHA binaire correspond au bundle_digest ; chemins des MP4 dans l'inventaire P2 vérifiés. 12 préimages de chaînes Automation (connector et source requête/résultat + workflow canonique et lien source), 6 préimages export Studio et 6 Creative (digest requête, hash/taille média). Quatre pins exacts conformes aux références 01–04. Pas de DB complètes ni restauration indépendante ; pas de certification de publication.
## Première CI 07
46531511411 : 7/7 jobs exécutés réussis, job P4 ignoré par filtre de branche ; 535+9 x6, 3264, FFmpeg/FFprobe et UX réussis, 7 logs disponibles (skipped job 404). 15431543315 SHA-256 90a1e2f165a7a1e6d54ec6e367f089b5fdf6c6872f9352efe571c248d4ae4585, 22 fichiers, 20 PNG, CRC OK. Nouvelle CI du correctif nécessaire ; pas de preuve anticipée.

## 1er décembre 2026 — clôture A sur référence qualifiée
A clôturée dans le périmètre de préparation documenté sur `982ad5a2acc74eb931f70012202da3b4bc6e9485` / CI 46532943393 : neuf jobs et neuf journaux, 3338 exécutions réussies, zéro skip unittest, FFmpeg/FFprobe réels, Chromium et deux P4, sept archives téléchargées et indépendamment contrôlées. 113 fichiers, 709 composants SBOM, 11 notices, 27 blobs et SHA-256 sources, deux ICO, payload 38 fichiers, Setup huit contrôles et trois empreintes, ELF Linux exécuté en profil fictif non privilégié et données inchangées entre autotests. Voir CLOTURE_A.md (détail, résultats, limites et décision). Aucun runtime, pin, test, workflow ou branche source changé lors de cette consignation. Cahiers originaux non retrouvés : exhaustivité métier non certifiée. B non engagée ; 06 J verrouillée. Nouvelle CI du commit documentaire distincte de la preuve ci-dessus.
