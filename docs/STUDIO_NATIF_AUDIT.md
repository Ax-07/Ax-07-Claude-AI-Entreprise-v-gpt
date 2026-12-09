# Studio natif — audit d'architecture et protocole d'expérimentation

09/12/2026 — Référence du dépôt : 7921df3cb70e24e536d97f1e6ead79a7e0dbefb8, branche migration/react-frontend. Décision de travail : suspendre l'extension du moniteur/timeline React, conserver tous les écrans et le moteur E1 en service, poursuivre la migration du cockpit hors Studio. L'adoption d'un moteur natif est conditionnelle, aucune bascule de production.

## Constat sur notre code

- Le backend Python/SQLite possède déjà le modèle v1/v2 (ai_studio/studio/models.py), les révisions CAS, licences, provenance, modèles G1, H1/H2, file E1 et publication à validation humaine. Il doit rester la source de vérité.
- Le document utilise 240 000 ticks/seconde, cadence rationnelle et clips start/source_in/duration en entiers. Ne pas remplacer ce format par du MLT XML ou du JSON OpenShot, ni convertir irréversiblement les ticks en flottants.
- La composition E1 est construite par render/planner.py et render/composition.py : plan figé, limites 24 clips actifs, 600 secondes, 1 Gio de sources distinctes, contrôles de versions des licences transférées, texte littéral dans fichier privé. Le rendu final reste FFmpeg et le circuit de publication garde le fichier exact et sa SHA-256.
- Le preview React (preview-engine.ts) utilise HTMLMediaElement, requestAnimationFrame et Canvas2D : une piste visuelle active, jusqu'à six pistes audio selon le modèle de preview, pas la composition E1 complète. La limite tient au moteur actuel et non à React en soi.
- Le stream actuel (studio/stream.py) contrôle descripteur, identité, empreinte et provenance, et refuse les médias Creative réservés. Une application native ne reçoit jamais par défaut le répertoire des blobs, un jeton propriétaire ou un accès direct SQLite en écriture. Les droits Creative restent séparés.

## Comparatif documentaire (aucun benchmark comparatif mesuré)

| Point | MLT | libopenshot |
|---|---|---|
| Modèle | Producer, playlist, tractor/multitrack, filter, transition, consumer | Timeline, Clip, Reader, Frame, cache, QtPlayer |
| Bindings | SWIG C++ vers Python, à compiler/qualifier | SWIG vers Python, à compiler/qualifier |
| Prévisualisation | Preview scaling, politique real_time et saut d'images, modules selon build | Cache mémoire/disque, accès image, lecteur Qt |
| Intégrations de référence | Kdenlive, Shotcut, Flowblade | OpenShot |
| Distribution Windows | Toolchain et runtime natif, ABI Python, plugins, Qt/FFmpeg cohérents | Toolchain et runtime natif, ABI Python, libopenshot-audio et Qt/FFmpeg cohérents |
| Licence | Framework LGPL 2.1 ; modules GPL et CLI melt à vérifier séparément | LGPL 3 ou commerciale ; dépendances et version retenue à vérifier |
| Risque technique | Intégration du rendu des images et de l'audio au Qt Quick scene graph, disponibilité des services | Couplage Qt, lecteur/widget, coûts copies d'images et packaging |
| Décision | Premier candidat POC | Candidat de repli / comparaison obligatoire si installation possible |

Qt6/PySide6 : Qt Quick/QML pour le shell, timeline et interactions ; rendu de l'interface via RHI (D3D11 par défaut sur Windows). Qt n'est pas le moteur de composition vidéo. PySide6 propose LGPLv3/GPLv3 ou licence commerciale ; vérifier modules retenus. Les performances GPU, décodage matériel, lecture 4K ou faible latence ne sont pas garanties par le choix du framework.

Le projet est public sans licence identifiée d'après docs/CONFORMITE.md. Ne pas incorporer les sources GPL de Kdenlive/Shotcut/OpenShot ni redistribuer des binaires avant inventaire des licences de chaque version, modules MLT/Qt, FFmpeg (configuration), codecs, avis, possibilités de remplacement des bibliothèques et obligations de distribution. Lancer un moteur dans un processus séparé n'est pas une exonération automatique. Faire valider le choix de licence du dépôt et la distribution avant intégration définitive.

## Architecture cible proposée

Command HQ (React) -> catalogue projets, agents, modèles, décisions, suivi publication.
Studio indépendant Qt Quick/PySide6 -> timeline, moniteurs source/programme, inspecteur, audio, raccourcis.
Adaptateur de lecture/composition -> interface indépendante du fournisseur (MLT puis libopenshot).
Backend Python -> validation des documents et révisions, autorisations, provenance, intégrité, file FFmpeg et validation des publications.

Prototype hors application : fixtures synthétiques uniquement, aucune session, aucune base réelle. Pour la future intégration : définir et auditer un mécanisme de lancement local volontaire et canal de communication authentifié, limité à un projet et des opérations fermées, sans jeton dans URL/arguments/stockage persistant. Réutiliser les contrôles de droits au moment de délivrer les sources, révoquer et libérer les ressources sur changement de projet/session. Ni endpoint de commande arbitraire, ni chemins libres fournis par le client, ni nouvelle permission Creative. Le canal lui-même n'est pas implémenté par ce lot.

Adaptateur envisagé : load_snapshot, seek(frame), play/pause, read_frame, audio_clock, stats, close. Frontière C++/Python et transfert d'images à mesurer ; ne pas déplacer des images en base64 via HTTP. Interface UI distincte du thread de décodage/composition ; horloge audio et images horodatées, files bornées. Les mutations passent par les contrats de sauvegarde existants (CAS), pas par les structures internes du moteur.

## Phase P0 — qualifier l'environnement

Depuis la racine du dépôt, dans la venv Python actuelle :

    python outils/parcours/probe_studio_native.py --baseline

Sonde facultative : aucune installation, aucun accès au profil, import isolé de PySide6/QtCore/QtQuick, mlt7/mlt, openshot dans des sous-processus avec délai maximal ; vérifie les symboles principaux, présence de ffmpeg/ffprobe/melt dans PATH. Un import OK ne démontre ni présence de plugins ni capacité de lecture. Un import failed ne distingue pas module absent, DLL manquante ou ABI incompatible. Pas de traces de chemins dans le rapport. L'option baseline exécute une composition synthétique FFmpeg 720p30, 5 s, overlay et mixage, sortie null. Pas de décodage de fichier ni rendu encodé, donc pas de comparaison de moteurs. Résultat local de référence (environnement Linux x86_64/Python 3.13.5, pas le PC propriétaire) : FFmpeg/ffprobe présents, imports natifs échoués, melt absent, baseline réussie en 0,399 s (mesure unique). Ne pas extrapoler cette durée au matériel Windows.

Installer les candidats ultérieurement dans un environnement séparé (Python 3.11 recommandé par le dépôt), avec versions et ABI épinglées après qualification de la toolchain. Ne pas supposer qu'un pip install mlt/openshot fournit le moteur officiel. Ne pas copier des DLL d'installations tierces ni modifier la venv de production avant vérification. Préparer inventaire des services disponibles, version Qt/FFmpeg, chaîne de build, licence, hash des artefacts, démarrage hors réseau, sans droits admin au runtime. Aucun téléchargement ou installation automatique dans la sonde.

## Phase P1 — prototype comparatif

Deux adaptateurs de lecture, mêmes fixtures, paramètres, qualité et machine ; 3 répétitions minimum, chaud/froid séparés. Enregistrer CPU/GPU, RAM, driver, versions, résolution preview et mode matériel/logiciel ; ne pas confondre temps d'affichage UI et temps de décodage. Aucun score inventé.

| Cas | Fixture / mesure | Cible proposée (à mesurer, pas garantie) |
|---|---|---|
| Lecture simple | H.264 CFR 1080p30, 60s, audio 48 kHz ; compteur images livrées/attendues | 30 i/s et pertes <= 1% |
| Composition | 2 vidéos superposées, opacité, texte, 3 audio, fondu, mêmes sources | 30 i/s en preview 720p sur PC cible ; pertes <= 1% |
| Scrubbing | 100 sauts déterministes, avant/arrière, cléframe longue ; mesurer image effectivement livrée | p95 <= 100 ms cache chaud, <= 250 ms froid |
| Coupe | Repères de frames synthétiques, lecture avant/après jonction, sources offsets | Aucune image incorrecte ; vérifier origine 0/1 et out inclusif/exclusif |
| Audio/vidéo | Flash + clic à des instants connus, lecture 60s et 10 min | Dérive absolue <= 1 image à 30 fps (~33 ms), vérifier début/fin et seek |
| 4K | 2160p30, 2 couches ; natif puis proxy | 4K en proxy 720p/1080p fluide ; natif mesuré sans promesse |
| Stabilité | 30 min lecture/seek, ouvrir/fermer, annuler, erreur codec | Pas de crash ni fuite croissante ; mémoire crête enregistrée |
| Intégration | Comparer images repères et audio à E1 sur effets F1, textes et pistes muettes/masquées | Écarts connus documentés ; aucun export non fidèle déclaré conforme |
| Déploiement | Installation Windows propre et relance hors réseau | Aucun conflit DLL/ABI, démarrage reproductible et désinstallation propre |

Ces seuils sont des objectifs de recette proposés, révisables selon le matériel et le niveau de qualité souhaité. Le POC doit tester les deux moteurs avec la même charge ou constater explicitement l'impossibilité d'installer l'un. Un moteur non testable ne peut être déclaré plus lent.

## Phase P2 — conversion du document et preuves métier

Pour une cadence num/den, convertir t ticks vers un index frame à partir de t*num/(240000*den) avec fractions entières, convention de quantification explicite. Calculer les bornes de début et fin ensemble ; tester les cadences fractionnaires prises en charge par models.py, les durées hors grille et les coupes adjacentes. Préserver les ticks originaux ; ne pas réimporter une timeline arrondie sur le document canonique. Pour MLT et OpenShot vérifier indépendamment leur convention d'index et d'intervalle. Couvrir les pistes vidéo/audio/image/overlay/texte/subtitle/narration/music, masquage/mute, ordre, rognage, transform, rotation, opacité, gain, fondus et sous-titres. Refuser un effet non mappé plutôt que le supprimer silencieusement.

L'export E1 reste autoritaire : comparer des images repères, durée, son et droits. Les évolutions (keyframes, transitions complexes, étalonnage, proxies, 4K au-delà des limites actuelles) nécessiteront des extensions du modèle et du rendu versionnées ; ne pas promettre ces fonctionnalités au seul motif qu'un moteur les propose.

## Porte de décision

1. Reproductibilité Windows + licence vérifiée.
2. Comparaison objective preview/seek/synchro sur fixtures, fidélité des effets et stabilité.
3. Protocole d'accès projet/médias validé et test de révocation, révisions et isolation Creative.
4. Approbation explicite du propriétaire sur la cible native et le coût de maintenance. Si échec, conserver React et E1, ou étudier moteur natif séparé avec interface web.

Aucun changement des API, base, CSP, dépendances frontend Python, ni de la branche main. Le Studio React actuel reste utilisable comme solution de repli. Audit documentaire réalisé ; POC Qt, MLT/libopenshot et benchmark comparatif restent à exécuter sur Windows.

## Sources officielles consultées (09/12/2026)

- MLT : https://www.mltframework.org/features/ ; https://www.mltframework.org/projects/ ; https://mltframework.org/doxygen/group__python__bindings.html ; https://www.mltframework.org/docs/previewscaling/ ; https://www.mltframework.org/doxygen/properties.html ; https://mltframework.org/docs/windowsbuild/ ; https://github.com/mltframework/mlt/blob/master/README.md
- OpenShot : https://www.openshot.org/libopenshot/ ; https://github.com/OpenShot/libopenshot/blob/develop/doc/INSTALL-WINDOWS.md ; https://github.com/OpenShot/libopenshot/blob/develop/INSTALL.md ; https://www.openshot.org/files/user-guide/developers.html
- Qt : https://doc.qt.io/qtforpython-6/ ; https://doc.qt.io/qtforpython-6/deployment/index.html ; https://doc.qt.io/qt-6/qtquick-visualcanvas-scenegraph-renderer.html ; https://doc.qt.io/qt-6.8/windows-graphics.html
