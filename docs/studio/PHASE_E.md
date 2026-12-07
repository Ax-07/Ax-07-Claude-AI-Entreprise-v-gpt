# Phase E1 — Rendu local FFmpeg

## Validation préalable D1
1010928 : workflows 46425005729 et 46425015856 terminés, 14/14 jobs verts. 383 tests par environnement push, 388 PR, y compris Windows Python 3.13 (correctif identité native), Range, corruption et liens, restauration complète réelle. Chromium réel réussi dans les deux workflows, artefacts 15381325532 et 15381415306. Phase D1 clôturée logiciel dans son périmètre.

## Utilisation
Depuis le 07/12/2026 (lot 7), le moteur rend lui-même les exports en file : fil `exports-montage` (`ai_studio/studio/render/auto.py`), un export à la fois, au plus `studio.auto_render_max_per_day` par jour (20), désactivable par `studio.auto_render` ; arrêt du moteur = FFmpeg arrêté et confirmé, export en échec avec motif. La commande ci-dessous reste utile moteur arrêté.

Dans l'éditeur de montage, ouvrir « Exporter », choisir la qualité, mettre en file. La file fige la révision actuelle et les empreintes des sources. Le worker est volontairement une commande locale explicite, indépendante du serveur et des agents, à exécuter depuis la racine du dépôt dans un autre terminal :

    python -m ai_studio.studio --data-dir data render-next

Adapter data-dir au répertoire de données réel ; --ffmpeg et --ffprobe avant la sous-commande permettent de choisir des exécutables installés localement. Un appel traite un seul job en attente. Aucun worker n'est lancé par HTTP. La file et l'interface affichent état, progression, temps écoulé, erreurs et fichier final relatif ; les chemins absolus ne sont pas exposés par l'API. Une seconde fenêtre peut annuler le job. Seuls les résultats dont le statut est succeeded sont validés.

Commandes CLI complémentaires :

    python -m ai_studio.studio --data-dir data render-enqueue ID_PROJET REVISION standard
    python -m ai_studio.studio --data-dir data render-list
    python -m ai_studio.studio --data-dir data render-status ID_EXPORT
    python -m ai_studio.studio --data-dir data render-cancel ID_EXPORT

Après arrêt brutal du worker, aucun ancien job actif n'est relancé automatiquement. Vérifier manuellement que tous les processus FFmpeg de cet export sont arrêtés, puis seulement :

    python -m ai_studio.studio --data-dir data render-recover --confirmed-stopped

Le job passe à interrupted ; pour recommencer, créer un nouvel export. Ne jamais utiliser un fichier pending ou un fichier de job dont le statut n'est pas succeeded. Les journaux et sorties interrompues restent dans le répertoire privé.

## Architecture et contraintes
render/planner.py : instantané d'une révision validée, durée, liste des clips, empreintes et profils. render/composition.py : fond noir, normalisation aspect/cadence, superposition plein cadre par ordre de piste, la dernière piste visible est prioritaire. render/audio.py : mixage stéréo 48 kHz, décalage selon la position du clip, entrée source, pistes audio et audio embarqué de toutes les vidéos visibles, respect de muet/masqué, limiteur. render/ffmpeg.py : arguments générés, demuxers autorisés, protocole file, pas de shell, MP4 H.264/AAC CPU, FFprobe de sortie (codecs, dimensions, cadence, durée, audio, SHA-256). render/jobs.py : SQLite indépendant exports.sqlite3, transitions atomiques, acquisition exclusive, annulation sérialisée avec publication. render/worker.py : vérifie les sources par descripteur, copie dans un dossier de travail privé et rehash, lance FFmpeg, lit out_time_us, annule et attend le processus, valide avant publication exclusive. Les originaux et révisions ne sont jamais modifiés. Le fichier final est publié par lien physique exclusif dans le dossier du job puis retrait du seul fichier temporaire créé par cette opération (système de fichiers local NTFS/POSIX avec hardlinks requis). Si la publication ou la transaction échoue, un fichier résiduel peut rester ; le statut SQLite fait foi.

Limites E1 : 24 clips actifs, 10 minutes, 1 Gio de sources uniques, 1 Gio par export, 8 Gio de stockage de rendu (y compris les résidus), 32 jobs actifs/en attente, 1 worker par installation, 30 min pour l'encodage (préparation/sondes bornées séparément). La progression est dérivée du temps encodé, plafonnée à 99 avant validation ; un rendu très court peut passer directement de 0 à 100. Le délai des sondes peut retarder l'annulation jusqu'à 25 s ; la phase de validation finale peut également retarder son traitement. Pas de purge destructive. Les dossiers de travail générés sont nettoyés à la fin normale ; les résidus de crash restent. Le plafond de fichier FFmpeg peut être légèrement dépassé par le multiplexeur, l'export est alors refusé. Pas de publication externe, licence déclarative et vérification juridique à la charge du propriétaire. La sandbox OS, les limites mémoire globales et les tests matériels restent nécessaires avant production.

## Profils
- draft : maximum 854x480 horizontal (ou orientation inverse), CRF 28, veryfast, AAC 128k.
- standard : 1280x720, CRF 23, fast, AAC 160k.
- high : 1920x1080, CRF 18, medium, AAC 192k.
- uhd : 3840x2160, CRF 16, medium, AAC 256k.

Dimensions paires, respect du ratio du projet à l'arrondi près, aucun agrandissement du projet. Cadence rationnelle du projet. L'UHD est un plafond de qualité, pas une certification matérielle ou de vitesse. Aucun GPU, NVENC, H.265 ni appel IA. Pas de transformations, transparence, transitions, sous-titres ou volumes individuels à ce stade. Le lecteur D1 reste un aperçu simplifié : il ne mixe pas l'audio embarqué de toutes les vidéos masquées par une piste supérieure, contrairement au rendu E1.

## Sauvegarde
La sauvegarde logique B couvre les projets, médias et historique, pas les exports et leur file E1. Conserver séparément le dossier exports et exports.sqlite3, uniquement après arrêt du worker et des requêtes d'export, et tester la restauration dans un environnement isolé. Intégration de la file à la sauvegarde globale P0 à coordonner ; ne pas prétendre que les anciens ZIP couvrent les nouveaux résultats.

## Tests
test_studio_render.py : profils, snapshot immuable, annulation transactionnelle, récupération explicite, corruption refusée, composition réelle de deux vidéos et image, analyse des pixels, mélange de tonalités distinctes et piste muette, audio embarqué, piste masquée, vérification FFprobe/SHA-256, annulation d'un véritable processus FFmpeg. Les tests de rendu réel utilisent des médias synthétiques CPU 64x64 ; ils n'établissent pas les performances 4K. test_studio_render_api.py : authentification, révision, liste, annulation et refus de commande arbitraire. Chromium : mettre en file, annuler, exécuter localement un export réel, vérifier le résultat et recharger l'historique. Valider les deux workflows du SHA final avant de clôturer E1.


## Correctif annulation Windows
e8e78c3 : 8/14 jobs verts, six échecs Windows, tous dans test_real_cancellation_does_not_publish (WinError 32 sur journal ou copie source au nettoyage). Les journaux identifient le relais Chocolatey ffmpeg.EXE ; le maintien des fichiers ouverts est compatible avec un descendant non arrêté, sans preuve directe de son identité. Le correctif ne désactive ni ne contourne le test. Sous Windows un superviseur Python attend un signal ; il est attaché à un Job Object avec KILL_ON_JOB_CLOSE avant de lancer le binaire (y compris les relais). L'annulation termine le Job Object et attend zéro processus actifs avant nettoyage et état terminal. Si l'attachement échoue, aucun enfant n'est autorisé à démarrer. Si l'arrêt n'est pas confirmé, le worker laisse les copies et l'état actif, bloque les nouveaux rendus et impose la récupération manuelle existante. Linux conserve l'arrêt direct avec attente bornée. Test réel renforcé : preuve d'encodage avant annulation, absence du fichier final et des copies, vérification de libération des journaux ; test Windows dédié avec un relais Python et un descendant tenant un fichier ouvert. Un test simulé vérifie le blocage de la file si l'arrêt ne peut pas être confirmé. Phase F conditionnée à la CI verte.

## Clôture logicielle E1
7b99408 : 14/14 jobs réussis, arrêt réel et libération des fichiers Windows confirmés 6/6, annulation réelle 12/12. Chromium 2/2. Les limitations de production et de sauvegarde E1 subsistent. Voir PHASE_F.md pour la suite.
