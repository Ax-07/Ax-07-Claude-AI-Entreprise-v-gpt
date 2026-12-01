# Clôture A — préparation et qualification de référence
Date du contrôle : 1er décembre 2026. Décision : **A clôturée dans le périmètre de préparation documenté**. B non engagée. Cette décision n'est ni une qualification de l'application intégrée, ni une autorisation d'activation, de vente, d'installation ou de franchissement de 06 J.

## Référence exacte et préservation
- PR #9 ouverte et brouillon vers refonte-ux-ui-v2 ; candidat qualifié `982ad5a2acc74eb931f70012202da3b4bc6e9485`, workflow [46532943393](https://github.com/Ax-07/Ax-07-Claude-AI-Entreprise-v-gpt/actions/runs/46532943393), terminé success, tentative 1.
- Arbre candidat 032219e4007a57c98ca7d44ae4421503e5891c25. Checkout synthétique PR fe094448ec8fcd2b68ac1dfecb5a372c2da19699, parents fa5af3acaec2b3f052a983c94bb463eaa9db0a3b et 982ad5a2acc74eb931f70012202da3b4bc6e9485, arbre exactement identique. Ce checkout CI n'est pas une fusion de PR effectuée par ce chantier. P4 checkout explicite du candidat et du pin D 6af61d2a29a8a6649d5dba1e06d808fa3b84d5a0.
- Comparaison intégrale des arbres non tronqués : ai_studio identique au socle decec1656121627c65d074d47e47991a8b130504, arbre d6f4d99b6412e448349051bc4d44783bf5ccad9e. Seuls docs/integration-v3 et la condition d'éligibilité P4 de .github/workflows/tests.yml diffèrent. Aucune modification runtime, des tests ou des pins. Protection P0/R05/R07/R09/P2 inchangée. Les têtes sources et historiques de REFERENCES.md ont été contrôlées inchangées.
- La présente consignation est documentaire ; sa CI éventuelle est distincte de celle du candidat. Ne pas attribuer à son propre SHA la preuve de 46532943393. Ne pas changer les pins ou le code pour répéter la preuve.

## Neuf journaux et résultats
| Job | ID | Résultat et compteurs constatés dans le journal |
|---|---|---|
| UX Chromium / P3 | 142251343939 | success, mesures et smoke |
| Linux 3.10 | 142251344637 | 535+9 OK |
| Linux 3.11 | 142251344537 | 535+9 OK |
| Linux 3.13 | 142251344675 | 535+9 OK |
| Windows 3.10 | 142251344536 | 535+9 OK |
| Windows 3.11 | 142251344596 | 535+9 OK |
| Windows 3.13 | 142251344459 | 535+9 OK |
| P4 Linux | 142251344233 | 2 croisées + 33 natifs OK |
| P4 Windows | 142251344224 | 2 croisées + 37 natifs OK |

9/9 jobs success et 9/9 journaux récupérés. 3210+54=3264 tests et recettes, 74 supplémentaires P4, total 3338 exécutions réussies ; zéro skip dans les résumés unittest. Les étapes conditionnelles propres à l'autre OS sont non applicables, et non des jobs ignorés. FFmpeg et FFprobe réels 6/6 (8.0.1 Linux et 9.1 Windows), plus les deux P4 (6.1.1 Linux, 9.1 Windows). Chromium UX et les deux Chromium empaquetés réussis. Les journaux P4 attestent smoke des véritables exécutables, refus sous profil scellé, démarrage/déduplication, reprise après crash, cycle de vie, réouverture sécurisée, protections de session et menus natifs Windows, 43 exclusions DLL système Windows, diagnostic FFmpeg Windows, compilation Inno 6.7.1, test compte standard, inventaires 36/77. Les résultats CI sont sur runners, pas sur le PC propriétaire.

## Sept artefacts : vérification indépendante des octets
| ID | Nature | Octets | SHA-256 recalculé |
|---|---|---:|---|
| 15432053773 | Paquet Windows | 11486010 | cd11e856e3b9091001b23566a7e96b237ea2450eb6a91e1db89c9a6e1eca243e |
| 15432821578 | Paquet Linux | 20853115 | f02f4272423c3cff88347685b0c980a37bfd2b88f4a30cc7b4c2c859186ba4f3 |
| 15431839158 | Setup | 10376007 | 84e0c4fa9a0da114e65e82f1e1b07f43ccbf9a0e45c058c52873a772e9fdd25b |
| 15432583293 | Input Setup | 11202235 | 4715e43c268132b4ef4a9ed650db860e68aa210f1652d5d4b8b7b99900725246 |
| 15431984094 | Composition Windows | 2281 | 4a8fff49556aa85e812471a36efc4a8bf044b4bfeb056bbbcb66abe37ccfaa4e |
| 15433377060 | Composition Linux | 2275 | 5626db9f4266e4f14f2e9081945d144d9b3fcd0f20ed4b79770466ef1467504b |
| 15431694654 | UX/P3 | 5014461 | 6a98c633f8090c0973c8a105211f7ca003b188b1d8be9a43c318e11f2bea3c0e |

Tous les digests et tailles concordent avec GitHub, CRC sans erreur, noms uniques et chemins ZIP sûrs dans le contrôle indépendant. 148 fichiers (hors répertoires, hors comptage séparé du payload interne). Paquets : inventaires complets de 36+77 fichiers, comparaison des tailles et SHA-256 des fichiers effectivement présents aux manifestes et composants SBOM file:, références de graphe valides (49+62 entrées de dépendances), 341+368 composants, 2+9 notices listées avec SHA exact et les deux statuts de redistribution non approuvés. SBOM d'inventaire de développement : ni exhaustivité des chargements dynamiques ni droit de redistribution établi. Manifestes Windows et Linux SHA-256 respectifs ed5454f1c175444cb19a8714f4bef2cd78dbd036507e8b67595fd275b49a0ede / 6ca3461a11a7db003a99cac35b78bce2194a01255df086006053fef06d00b6a0 ; SBOM 97469645f3f833f4b2edb89c7d11645fd90c07ffdfc1c4dec68160a4cb758373 / 7e3fc18a03b746975bdf0fc58ec2d50832657eb5c016898d438dc98272ea9ad1.

Composition : deux JSON égaux sémantiquement, commercial_release=false et double provenance exacte. SHA-256 binaires Windows 2f2103d5684e7a5bf6085930d96941c5b9f1b2ab90ddf64bbd3d3b5781a7cdb7 et Linux b8a6f8283dabc742bfa0fa630b8d2af4640d65a51b3929f476fee05fb0ac8ba2. Les 27 blobs ont été relus en Base64 sur le pin D et leurs SHA-256 recalculés depuis les octets. Comparaison exacte par groupes dans l'ordre des entrées du manifeste, lignes path TAB git_blob TAB sha256 LF : 14 entrées c782aa975f64b53819c889ff6a251015159c39c372928196ada75c31232a3ecd et 13 entrées 31b9b8bf34a6576a58d7c2fa3f79f83682e6cecc2c74c7b057458ea4e407be4d ; mêmes digests calculés indépendamment depuis le manifeste. Implémentation de hachage testée sur le vecteur SHA-256 abc, comparaison avec hashlib pour les listes manifestées. Première requête groupée de 27 fichiers a dépassé la limite d'appels ; reprises 14+13 complètes. Aucune modification des sources.

ICO : reconstruction indépendante à partir des entrées PE RT_GROUP_ICON et RT_ICON, 16/32/48/64/128/256 px dans les deux véritables EXE Windows et Setup ; SHA-256 identique à la source 8f1d0fb4e02c6792675e773e157fc922f492b8f335e93e63182bb17d2dfef68c.

## Setup
Payload ZIP interne : SHA-256 3fb9671cb0594591f388fa2ec7611288d84d761d47ba82aa2acc0a81f03b7668. CRC et 38 fichiers strictement identiques par chemin et octets au paquet Windows (36+manifeste+SBOM). Une première assertion du banc de vérification comparait les entrées répertoire du payload à la liste de fichiers du paquet ; correction du banc seul pour ignorer les entrées répertoire et comparer les 38 chemins complets exacts, sans modifier la preuve. Manifestes/SBOM identiques au Setup et SHA liés par installer-manifest.json. Setup 11216685 octets, SHA-256 24368cdd1be8222c71a15ecbec240d3d62e4367bd5fe5a4c5b307feb343f5d84, rapport SHA-256 e3f0005437b57ccdbd24a7836b725bf9c60bf522452f36d99f3554cbd776436d. Double provenance host + recette D, production_approved=false. Compte standard, 36 fichiers installés vérifiés, huit booléens vrais : installation Unicode, HKCU/raccourcis, préservation après désinstallation, refus dossier data/non marqué/jonction, réinstallation et seconde désinstallation préservées. Trois empreintes avant/après égales (hex normalisé) : DB 0ed99e45a47aa45bec22b23bcfb73c0cf330388c64fcbffeedcfd341f6240718, reçu 9df1ed7d9d8567ed5d99d63f7507e7907205d95c55776781f44fa7a9aaa7f176, témoin 08febc9461f848f345b91b1549bce0aa37626912fc39f95959d84e269f423a27. Contrôle du rapport et des fichiers indépendants, pas de réexécution de l'installation Windows dans le banc Linux.

## Binaire Linux téléchargé et exécuté indépendamment
ELF extrait de 15432821578, utilisateur non privilégié uid 65534, profil temporaire Unicode, environnement nettoyé et secrets fictifs, aucun profil métier ni données réelles. Diagnostic avec --probe-ffmpeg /usr/bin/ffmpeg et deux --self-test réussis (marqueur COMMANDHQ DEVELOPMENT SMOKE OK). Diagnostic Python 3.11.18, SQLite 3.45.1, OpenSSL 3.0.13 ; FFmpeg/FFprobe présents, huit encodeurs signalés sans exécution GPU. gpu_required=false, local_ai_enabled=false, external_operations_enabled=false, development-read-only ; diagnostic sans initialisation de la DB. Première tentative du banc a cherché la DB avant le premier autotest ; corrigée pour comparer les états après les deux autotests. Aucun défaut du produit déduit de cette erreur du banc. Base 87c652df89cdb174381ee9c30cf36866c3893da5b9ac3ee696a8709f2ff723d2 et reçu 9b3f5398594bee76c818518edffb95c96f6ae6581abea17f6883c752baf1beeb inchangés entre les autotests. Secret fictif absent des sorties, aucun répertoire legacy, jeton persistant ou data dans le paquet ; pas de capture réseau exhaustive ni validation GPU. Profil supprimé après le contrôle. Pas d'appel fournisseur.

## P3
20 PNG décodés, deux JSON lus ; six résultats égaux attestés par le banc, médianes de cinq répétitions recalculées sur 250 objectifs / 20000 tâches fictives.
| Fonction | Avant ms | Après ms |
|---|---:|---:|
| Objectifs | 1148.663 | 4.884 |
| Statistiques 7j | 89.628 | 5.895 |
| Statistiques 30j | 386.078 | 7.507 |
| Agents | 231.614 | 21.543 |
| Missions | 616.466 | 44.991 |
| Missions commande | 602.486 | 61.872 |
UX 375/768/1440, accueil 151.437/141.180/150.415 ms. Pas de mesure PC ni de certification de charge.

## Décision de sortie
Les critères A documentés (références, inventaire 549 chemins, matrice 18 fichiers, contrats, risques, PR brouillon, audit des 62 journaux et 26 ZIP historiques, nouvelle qualification 9/9 et sept ZIP contrôlés, identité du runtime, protections préservées) sont satisfaits. Le correctif de condition P4 est qualifié ; aucun autre défaut bloquant démontré. Les cahiers originaux détaillés n'ont pas été retrouvés dans les fichiers disponibles ; l'exhaustivité par rapport à eux reste ouverte et devra être vérifiée s'ils sont fournis, avant de déclarer les fonctions correspondantes ou le produit complet qualifiés. Clôture A autorisée uniquement sur les critères documentés, pas certification exhaustive des exigences métier.
B non engagée : aucune adoption Studio/Creative, aucune importation, aucune provenance nouvelle. C à H restent non engagées. Conserver les branches et références, règles de sécurité, droits et refus existants, PR brouillon, aucune fusion, force push, moteur parallèle, activation, envoi, achat, publication, dépense API, migration/restauration réelle ni transfert inutile de données personnelles. 06 reste indépendante, J verrouillée. Pas de qualification Windows client, matériel/GPU, juridique, signature, licence ni commercialisation. Coûts GitHub Actions non vérifiés. Aucune règle serveur de protection de branche changée. La consignation est documentaire ; contrôler l'identité des arbres hors documents et le nouveau statut CI lors du prochain passage, sans réouvrir A artificiellement si aucune régression démontrée.
