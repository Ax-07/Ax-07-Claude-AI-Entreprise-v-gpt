# Studio natif — POC 02 multipiste

Branche migration/react-frontend. Le POC 01 reste intact : fermeture automatique validée par le propriétaire (`qml_smoke=ok`, zéro avertissement). Ce nouveau candidat n'est pas encore qualifié sur MLT/Qt réel.

## Exécution Windows (MSYS2 UCRT64)

Depuis la racine du dépôt, après avoir fermé le POC 01 :

    git pull --ff-only origin migration/react-frontend && python -I outils/parcours/studio_native_multipiste.py --check

Puis :

    python -I outils/parcours/studio_native_multipiste.py --smoke
    python -I outils/parcours/studio_native_multipiste.py

Aucune installation supplémentaire prévue si libx264, affine, mix, avformat et QtMultimedia sont présents. Un service absent ou une vérification échouée bloque le lancement ; transmettre le message exact, ne pas réactiver les scanners VST. Les sources sont synthétiques, créées par FFmpeg dans un dossier temporaire. Pas d'accès aux médias réels, pas de serveur ni de réseau, pas de modification des projets, pas d'écriture dans la base. Le POC réutilise la protection audio du POC 01 avant l'import MLT.

## Architecture et périmètre

- H.264 CFR 1920×1080 30 i/s : mire de six secondes + rectangle bleu superposé de 2 à 4 s. Composition native MLT Tractor/Playlist et transition affine, aperçu 960×540. Contrôle de pixels de référence avant, pendant et après l'intervalle.
- Deux sources PCM stéréo 48 kHz, 440 Hz sur 6 s, 880 Hz de 2 à 4 s. Mixage MLT sum et export WAV temporaire via consumer avformat, vérification de la durée (tolérance une image), des deux composantes fréquentielles aux trois intervalles et absence d'écrêtage.
- Les bindings SWIG 7.42 exposent les données RGB mais pas un buffer audio Python prêt à l'emploi. Ce POC prépare donc le mixage hors ligne et le lit via QMediaPlayer avec volume réduit. Aucun mixage interactif, aucune capture microphone. La forme d'onde et le vumètre affichent des crêtes PCM du mix préparé par image, pas un niveau mesuré sur la sortie audio.
- Graphe MLT créé, interrogé et libéré dans un worker unique. Une requête image en vol, seeks récents coalescés et génération invalidant les résultats obsolètes. Les copies QImage et le rendu Qt restent dans le thread graphique. Initialisation et préparation des fixtures avant ouverture de la fenêtre ; fermeture attend la fin du worker. Ce n'est pas une isolation par processus ni une protection contre tous les blocages/crashs natifs.
- Horloge vidéo pilotée par la position audio rapportée par Qt ; comparaison de cette position à l'index de l'image livrée au provider, sans mesure de la latence du périphérique audio ni du scanout écran. Les sauts comptés ne sont pas un compteur de frames réellement présentées. La synchro physique A/V (flash + clic) reste à réaliser.

## Recette

1. --check : doit produire status=ok, verified_video_frames [0,59,60,75,119,120,179], fréquences 440 et 880 présentes pendant la superposition, uniquement 440 hors intervalle. Rapport de 100 seeks déterministes et 180 lectures successives ; source 1080p, aperçu 540p. Aucun objectif de débit garanti, pas de comparaison directe au POC 01.
2. --smoke : recherche image 90, vérifie que le média audio est seekable, ferme la fenêtre sans avertissement QML. Ce test n'écoute pas la sortie audio.
3. En mode normal, lecture de six secondes, tonalité supplémentaire et rectangle bleu entre 2 et 4 s, déplacements souris et boutons, fermeture. Le terminal indique delivered, clock_skips et audio_position_delta_p95_ms (proxy logiciel, non synchronisation physique).

Les tests de CI sans MLT/Qt couvrent uniquement les calculs PCM et les fixtures de validation ; le graphe réel et QtMultimedia restent à tester sur Windows. Aucun changement de dépendances, du backend, du Studio React ni de main. Prochaine étape après recette : synchronisation physique, tests à résolution d'aperçu supérieure, sources longues, benchmark répété, puis étude de l'édition de clips et du mixage dynamique.

Sources API MLT 7.42.0 : https://github.com/mltframework/mlt/blob/v7.42.0/src/mlt%2B%2B/MltTractor.h ; https://github.com/mltframework/mlt/blob/v7.42.0/src/modules/plus/transition_affine.yml ; https://github.com/mltframework/mlt/blob/v7.42.0/src/modules/core/transition_mix.c ; https://github.com/mltframework/mlt/blob/v7.42.0/src/swig/mlt.i .


## Retour Windows et correctif du worker

Le benchmark MLT a réussi sur le PC propriétaire : 50,94 images/s (sources H.264 1080p, aperçu 540p), 100 seeks, médiane 43,576 ms, p95 77,017 ms. Les sept images de référence et le mix PCM (288 000 échantillons par canal, fréquences conformes) sont validés. Ce n'est pas une mesure d'affichage ni de synchronisation physique.

QtMultimedia manquait initialement ; le paquet UCRT64 mingw-w64-ucrt-x86_64-qt6-multimedia a permis de charger QAudioOutput et QMediaPlayer. Le smoke test a ensuite révélé une erreur Python : pending[1] désignait l'identifiant de génération, et non le Future. La demande devient un NamedTuple avec accès nommés, validation de génération et tests unitaires avec Future réel. Le timer traite les exceptions comme un état d'erreur, et le smoke test affiche le motif d'échec. Nouvelle validation Qt/MLT réelle nécessaire. Le message informatif Qt concernant FFmpeg 9.1 GPLv3+ n'est pas la cause du crash ; il est à inventorier pour la distribution.


## Correction du transport PCM (après b192d01)

Retour Windows : import QtMultimedia OK, mais smoke test expiré sans avertissement QML. L'ancien rapport ne prouve pas si le blocage concernait le premier frame ou le caractère seekable du fichier. Le mix PCM MLT étant déjà validé, le POC n'utilise plus QMediaPlayer ni son décodage de fichier : QAudioSink reçoit directement un QBuffer Int16 stéréo 48 kHz en mémoire. Le fichier WAV reste une sortie intermédiaire de MLT. La position de départ est calculée en octets à partir des frames ; l'horloge logicielle est processedUSecs depuis start, additionnée à cette position. Pause/seek réinitialisent la sortie et invalident les images obsolètes. Pas de repli silencieux sans audio, pas de réactivation de VST. Si le périphérique ne supporte pas le format exact, le rapport l'indique ; conversion vers le format préféré non implémentée.

Le smoke test est désormais muet (volume zéro) et exige la première image, le seek à 90, une progression audio d'au moins 100 ms et une nouvelle image. Il expose phase, video_frame, images_delivered, audio_device_available, audio_format_supported, audio_processed_ms, audio_state, audio_error, qml_warning_count et error. Un succès indique une progression logicielle, pas une écoute ni une synchronisation physique. Les mesures précédentes et l'architecture QMediaPlayer décrite plus haut sont historiques ; les nouvelles mesures se réfèrent à QAudioSink. La lecture normale reste à volume réduit. Aucun changement de dépendances, de backend ou du POC 01.

Référence : https://doc.qt.io/qtforpython-6/PySide6/QtMultimedia/QAudioSink.html .


## Lot 03 — Fluidité et instrumentation

Le propriétaire a signalé des lags malgré le smoke test réussi sur 562ad2d (4 images livrées, 106,625 ms audio traitées, aucun avertissement QML). La cause n'a pas été isolée. Candidat d'optimisation : proxies locaux H.264 960×540 all-intra (GOP=1), lecture séquentielle sans seek explicite si position contiguë, cache LRU RGB 24 images (~35,6 Mio hors allocations Qt/MLT), prélecture 12 images, tampon initial de 8 avant démarrage audio, une seule requête en vol. Le timer Qt devient précis à 5 ms, les crêtes PCM sont précalculées. Les images du montage fixe sont réutilisables après un seek ; aucune image future n'est affichée. Un futur montage modifiable devra ajouter une identité de révision au cache. Pas d'accélération GPU ni de zéro-copie implémentées.

Recette UCRT64 :

    python -I outils/parcours/studio_native_multipiste.py --check --original
    python -I outils/parcours/studio_native_multipiste.py --check
    python -I outils/parcours/studio_native_multipiste.py --playback-check --original
    python -I outils/parcours/studio_native_multipiste.py --playback-check
    python -I outils/parcours/studio_native_multipiste.py

--check compare des seeks et une lecture séquentielle, contrôle sept images séquentielles contre les seeks, vérifie le mix. --playback-check effectue une lecture complète muette depuis zéro et rapporte la couverture des 180 images attendues, les frames non livrées, l'écart audio/image p95, les latences de demandes worker (incluant polling), les intervalles GUI p95 et le temps CPU du processus. La couverture comptabilise la première image déjà affichée, pas les rafraîchissements GPU ; pas de mesure RSS ni GPU, pas de synchro physique. Le statut ok indique que le scénario s'est terminé sans erreur, pas que les objectifs de fluidité sont atteints. Critères proposés pour cette fixture : moins de 1 % d'images non livrées, écart logiciel p95 <= 33,4 ms, aucune erreur. Comparer les deux modes sur le même PC ; l'original garde le nouveau scheduler, donc cette comparaison isole surtout l'effet proxy, pas l'intégralité des gains par rapport à 562ad2d. Les proxies et sources sont temporaires et synthétiques ; aucun export final ni média utilisateur modifié. Le cache ne constitue pas un budget mémoire global. Tests unitaires LRU et sélection ajoutés ; validation native requise.


## Lot 03 — Retour Windows et priorité à l'exactitude

Sur 87aeeae, les deux lectures automatiques ont livré les 180 positions attendues sans erreur QML/audio, p95 audio/image 9,958 ms. Avec proxy : p95 worker 4,435 ms, GUI 5,516 ms, CPU processus 609,38 ms ; sans proxy : 10,006 ms, 9,851 ms, 2 796,88 ms. Ces mesures ne certifient pas le contenu des images ni leur présentation physique. Le benchmark a échoué sur une différence RGB à l'image 59 avec le chemin séquentiel sans seek explicite. La cause exacte (état interne, conversion ou autre) n'est pas isolée. Le lancement manuel a livré 683 images sans erreur mais sans statistique de lecture continue exploitable.

Décision conservatoire : retirer le chemin sans seek du worker et du benchmark, conserver proxies, cache et prélecture. Vérifier désormais les empreintes RGB des 180 positions en ordre croissant puis aléatoire, en utilisant le même accès explicite que le worker. Le test des sept positions de composition est conservé. Pas d'assouplissement de l'égalité RGB. Ce contrôle vérifie la reproductibilité, non l'exactitude exhaustive face à un moteur indépendant. Si la différence persiste, le diagnostic fournit l'index et les empreintes ; ne pas valider le moteur. Les gains mesurés sur 87aeeae doivent être remesurés après ce changement.

Recette : --check et --playback-check dans les deux modes (avec et sans --original). Les trois nouveaux tests sans MLT/Qt couvrent les seeks consécutifs, le nombre de comparaisons et le rejet d'une image dépendante de l'ordre. Validation native requise.


## Lot 03 — Qualification du scénario de référence (4157f24)

Retour Windows : les quatre commandes de recette ont réussi. Les 180 empreintes RGB sont reproductibles dans les deux ordres, les sept points de composition et le mix PCM sont conformes pour chaque mode. Avec proxies : médiane seek 12,942 ms, p95 27,036 ms, débit 113,7 i/s, worker p95 9,218 ms, GUI p95 8,761 ms, CPU processus 1531,25 ms, démarrage tampon 5,09 ms. Avec originaux : médiane seek 39,074 ms, p95 71,815 ms, débit 54,09 i/s, worker p95 24,162 ms, GUI p95 23,154 ms, CPU processus 5171,88 ms, démarrage tampon 16,86 ms. Les deux modes ont couvert 180/180 positions, aucun avertissement QML ni erreur audio, horloge logicielle p95 9,958 ms, fluidity_target_met=true.

Conclusion : lot 03 qualifié sur cette fixture synthétique de six secondes en aperçu 540p et sur cette machine. Proxy par défaut conservé. Le chemin sans seek n'est pas réactivé. La CI du commit 4157f24 est réussie. Reste à qualifier la réactivité manuelle (retour utilisateur), la présentation physique, la synchro physique, les longues séquences et les médias réels. Avant toute édition interactive, définir un modèle de timeline compatible avec le schéma canonique Command HQ et une identité de révision de cache ; aucune mutation directe de la base ni accès aux médias réels dans le POC. Prochain lot : sélection et manipulation de clips, validation des invariants temporels, undo/redo et invalidation des previews, sur fixtures uniquement. L'intégration backend et les permissions demeurent des critères de bascule distincts.
