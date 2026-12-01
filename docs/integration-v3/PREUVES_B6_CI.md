# Preuves CI B6 — 01/12/2026

Référence : fe35938eba8859865465cc0fa8de1b05cd3389ad, workflow 46612436389, PR #9 brouillon. Neuf jobs success, neuf journaux téléchargés et examinés.

| Job | ID | Exécutions |
|---|---:|---:|
| Linux Python 3.10 | 142520811504 | 670 |
| Linux Python 3.11 | 142520811293 | 670 |
| Linux Python 3.13 | 142520811349 | 670 |
| Windows Python 3.10 | 142520811284 | 671 |
| Windows Python 3.11 | 142520811244 | 671 |
| Windows Python 3.13 | 142520811370 | 671 |
| P4 Linux | 142520810881 | 35 |
| P4 Windows | 142520811253 | 39 |
| UX Chromium B2-B6 | 142520811184 | parcours réels réussis |

535+9+6+6+6+3+2+3+100/101 par environnement, 74 P4 : 4097/4097, zéro skip. FFmpeg/FFprobe réels, 102/102 historiques média/Runway supplémentaires, 18/18 B6, Chromium B2-B6 et Chromium empaquetés P4. Setup compte standard 8/8.

## Vérification indépendante des téléchargements

| ID archive | SHA-256 recalculé | Fichiers |
|---|---|---:|
|15469546565|18999c6d04d2035731dd129af38ca58ea2ffc0531add0ffaa9f6d5de0daef6e3|1|
|15467982886|7fd2e0447779a2a3f0d97de9bf69d0ef07ad3d4f3a3017e898802d2d7cbf7151|1|
|15469616379|e353fc0d0e2d094a67cc98e79f3182910c9999c079b9f58e4eba03b528a4ab6b|5|
|15467877965|edb0d9a472679e6475ba0a603629742bdebfae2ab1aea395388b32d165be51cf|99|
|15468417287|04bf1282aead470701985e39e572fd9f13807bcbf547f9aec8bc67d2aacde97e|27|
|15468003577|12ee4068f7e60c84e8d171691c1ba40e2ea2417a17497f78a79cca282b3addf3|58|
|15468922982|9200fa562cd9e18f1438ae56f4eac259f63fa76b2cd48e43b4f3c46ae27c14fa|2|

193 fichiers, CRC et chemins ZIP vérifiés, pas de doublon. Manifestes : 56 Windows + 97 Linux, hashes exacts. SBOM 443 + 470 composants, graphes de 49 et 62 relations, 2+9 notices. Deux ICO reconstruits depuis PE, six résolutions, SHA-256 8f1d0fb4e02c6792675e773e157fc922f492b8f335e93e63182bb17d2dfef68c. Payload 58 fichiers identiques au paquet Windows, SHA-256 06bfe89af95498853dd6777ae506511d19f1a60e684a9d189699b69300d38878. Setup 56 fichiers installés et 3 empreintes de données inchangées, huit contrôles ; binaire 11545663 octets, SHA-256 fdc7855a290f97ab387d9df0b82d3045074a680f35b1c3ad3c3829a5ec9c7d27. 27 références de composition égales aux preuves A (groupes c782aa975f64b53819c889ff6a251015159c39c372928196ada75c31232a3ecd et 31b9b8bf34a6576a58d7c2fa3f79f83682e6cecc2c74c7b057458ea4e407be4d). Pin distribution D 6af61d2a29a8a6649d5dba1e06d808fa3b84d5a0.

UX : 20 PNG décodés, médianes recalculées (ms historique/intégré) objectifs 1752.438/7.154, stats7 141.422/9.388, stats30 593.493/11.398, agents 360.849/30.019, missions 863.76/60.544, commande 887.812/76.537. B6 undo=3 redo=4 document_exact=true rights_granted=false render_allowed=false. B2-B5 preuves présentes.

Décision : B6 qualifiée sur cette référence seulement. Le précontrôle technique de pièces ne constitue ni une licence ni une permission de rendre. A/B1-B5 préservées. Limites : aucune réexécution locale des exécutables ni réinstallation locale du Setup ; composition comparée aux preuves A sans nouveau téléchargement des 27 blobs. B7 candidat distinct, B ouverte, C non engagée.
