# POC Studio natif — première lecture MLT / Qt Quick

Environnement propriétaire vérifié par retour terminal : Windows AMD64, MSYS2 UCRT64, Python 3.14.10, Qt 6.12.1, MLT 7.42.0, imports PySide6 et mlt7 réussis. Cela valide le chargement des bibliothèques, pas encore les plugins de décodage. La venv Python 3.11 de Command HQ reste indépendante.

Depuis MSYS2 UCRT64 (pas PowerShell, pas la venv), se placer dans le dépôt :

    cd "/c/chemin/vers/Command-HQ-V2"
    git pull --ff-only origin migration/react-frontend
    python -I outils/parcours/studio_native_poc.py --check
    python -I outils/parcours/studio_native_poc.py

Adapter le chemin au dépôt local. Pour une qualification non interactive de la fenêtre, ajouter --smoke (chargement QML, recherche image 90, fermeture).

## Isolation des plugins audio tiers

Le propriétaire a confirmé que la fenêtre d'autorisation Korg Legacy Collection ne s'ouvre plus avec `MLT_REPOSITORY_DENY=libmltladspa`. Le code MLT 7.42.0 initialise un scanner VST2 (si compilé avec cette option) dans le module LADSPA/JACK, et charge les DLL découvertes pour interroger leurs descripteurs. C'est l'explication probable de l'incident, pas une preuve de l'identité exacte de la DLL Korg chargée.

Le prototype applique désormais, avant l'import MLT et pour tous ses modes, une exclusion obligatoire de `libmltladspa` (sans écraser les autres exclusions) ainsi que des chemins VST_PATH, LADSPA_PATH et LV2_PATH vers un dossier temporaire vide. Ces réglages ne concernent que son processus et ses enfants ; ni le registre Windows, ni les plugins installés, ni leurs licences ne sont modifiés. Le module LADSPA/LV2/VST2 est indisponible dans ce prototype. Les fonctions natives nécessaires au mixage de base seront qualifiées séparément. Ceci n'est pas une sandbox générale de tous les modules MLT : pas de gestionnaire de plugins tiers ni de découverte sur demande à ce stade. Une future prise en charge nécessitera consentement, liste autorisée et processus d'analyse isolé.

La commande de lancement habituelle ne nécessite plus de préfixe. Test de régression sans moteur réel dans la CI ; nouvelle validation Windows avec MLT nécessaire.

Sources : https://github.com/mltframework/mlt/blob/v7.42.0/src/modules/jackrack/plugin_mgr.c ; https://github.com/mltframework/mlt/blob/v7.42.0/src/framework/mlt_repository.c .

## Fermeture du prototype (correctif)

Le retour Windows montre le commit f4572c9 installé et un lancement sans avertissement MLT visible ; des erreurs QML de type `Cannot read property ... of null` apparaissent lors de la fermeture précédente. Le moteur QML est désormais détruit explicitement avant la fin de vie du bridge Python, après arrêt du timer de lecture ; les bindings et commandes QML tolèrent également un bridge nul. Le mode --smoke vérifie la recherche image 90 et compte les avertissements QML signalés par le moteur, y compris lors de sa destruction. Résultat attendu : `{"qml_smoke": "ok", "qml_warning_count": 0}`. Vérifier aussi l'absence de messages QML dans le terminal. Ce correctif n'a pas encore été exécuté avec Qt/MLT sur Windows.

## Périmètre exact

- Deux vidéos MPEG-4 CFR 640×360 à 30 i/s générées localement par FFmpeg dans un dossier temporaire ; aucun son, aucun accès au profil ou à la médiathèque.
- Une playlist MLT : deux coupes de 90 images, source_in 30, out inclusif 119. 180 images au total ; coupe à l'index 90 (3 s). Vérification de dix images contre deux producteurs indépendants, y compris les deux côtés de la coupe. Aucun accès aux projets de production, aucune requête réseau.
- Lecture des images RGB par les bindings MLT, copie QImage, QQuickImageProvider et moniteur QML. Le modèle d'interface comporte une médiathèque fixe, une piste vidéo, la tête de lecture, lecture/pause, pas image par image et seek à la souris.
- --check mesure 100 seeks déterministes après vérification et 180 lectures successives avec seek. Temps incluant décodage et copie RGB, sans affichage. Pas de distinction cache froid/chaud, pas de test H.264, audio, composition, GPU, mémoire ou stabilité. Les compteurs de la fenêtre sont les images livrées au fournisseur et sauts de l'horloge, non les frames effectivement affichées.
- Le premier prototype est synchrone sur le thread GUI pour isoler le risque des bindings ; il n'est pas le moteur final. Un worker, une file bornée et une horloge audio seront nécessaires pour le POC de composition.

## Qualification

Première exécution Windows propriétaire confirmée par capture : moniteur MLT/QML affiché, timeline à deux clips, rapport --check visible (100 seeks, médiane 3,007 ms, p95 4,222 ms, 180 lectures en 0,282 s, 638,52 images/s). La sortie de vérification des dix images n'est pas entièrement visible mais le rapport est produit après cette vérification dans le script. Ce test MPEG-4 640×360 sans audio mesure seek/décodage/copie RGB, pas les images effectivement présentées, ni le GPU.

Points ouverts : MLT signale des DLL de modules optionnels non chargées (ladspa, plus, qt6, resample, rnnoise, rtaudio, rubberband, sox). Le message peut concerner une dépendance transitive ; ne pas masquer les avertissements. Le catalogue UCRT64 liste des dépendances optionnelles : https://packages.msys2.org/packages/mingw-w64-ucrt-x86_64-mlt . Installer les paquets nécessaires avec pacman dans UCRT64 uniquement, après mise à jour complète si nécessaire ; relancer `melt -query consumers`, `melt -query filters`, `melt -query transitions` et vérifier les services requis avant composition et son. Ne pas copier de DLL depuis une autre distribution. Contraste des boutons de transport corrigé par composants QML à couleurs explicites et style Basic ; nouvelle recette Windows à effectuer. Aucune modification du profil de production.

Prochaine étape après validation : élargir les fixtures à 1080p H.264, une composition vidéo à deux couches et audio, découpler le décodage du thread Qt, comparer les images/échantillons à FFmpeg. Libopenshot reste à qualifier séparément ; aucune décision définitive de moteur ni distribution.

Références : API Python MLT https://www.mltframework.org/doxygen/group__python__bindings.html ; SWIG 7.42.0 https://github.com/mltframework/mlt/blob/v7.42.0/src/swig/mlt.i ; Qt ImageProvider https://doc.qt.io/qtforpython-6/PySide6/QtQuick/QQuickImageProvider.html .
