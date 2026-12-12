# Studio natif — Lot 04A : contrat d'édition et timeline locale

Le lot 03 est qualifié sur sa fixture. Le POC multipiste reste intact. Cette tranche 04A est indépendante : aucune lecture MLT, aucun média réel, aucune sauvegarde, aucun appel serveur. La fenêtre indique explicitement l'absence de moniteur. Ne pas interpréter ce lot comme une intégration complète.

Le modèle réutilise ai_studio/studio/models.py (validate et new_document), 240 000 ticks/s, identifiants 32 hex, champs start/source_in/duration, pistes et flags canoniques. Le prototype accepte uniquement v1, vidéo/audio, 30 i/s, horizon 12 s. Aucun support v2/texte/images/effets à ce stade. Les règles supplémentaires d'édition (non-chevauchement, alignement image, verrouillage, archivage) sont cohérentes avec la timeline React pour ce sous-ensemble. Les opérations sont atomiques : copie, validation, commit. Historique 40 snapshots, undo/redo et identité locale de cache monotone, y compris après undo. Cette identité n'est pas la révision CAS du serveur et doit être couplée à l'identité de projet lors du raccordement MLT.

Recette UCRT64, depuis la racine :

    git pull --ff-only origin migration/react-frontend && python -I outils/parcours/studio_native_timeline.py --smoke
    python -I outils/parcours/studio_native_timeline.py

Le smoke charge QML et appelle déplacement, undo et redo via le bridge. Il ne simule pas les gestes souris. Recette manuelle : Ctrl+clic sélection multiple, glisser horizontalement (commit au relâchement), trim via bords, cliquer la règle pour placer la tête et scinder, supprimer, changer de piste avec la flèche de la piste cible (un clip, compatibilité requise), zoom/scroll, undo/redo. Un clip ne peut ni dépasser le média ni chevaucher un autre clip de sa piste. Le magnétisme rapproche le début du groupe ou le bord édité des autres bords et de la tête à trois images maximum ; pas de snapping du bord droit d'un groupe en déplacement. Les déplacements et trims sont appliqués au relâchement, sans aperçu de fantôme durant le drag. Les tests sans Qt couvrent modèle, opérations atomiques et identité locale.

04B à faire : adaptateur des snapshots au graphe MLT, reconstruction hors thread GUI, mixage recalculé, cache (identité de projet/révision/position/qualité), invalidation des résultats obsolètes et qualification de la lecture après édition. Pas de modification du backend ni de main. La persistance réelle exigera CAS, autorisations, provenance et contrôles de média. 


## Lot 04A.1 — Réactivité des gestes

Retour propriétaire : les opérations fonctionnent mais manque de fluidité. Aucun moteur vidéo n'est chargé dans cette fenêtre : ce problème concerne l'interface d'édition. Les clips fantômes sont désormais déplacés et rognés dans QML pendant le geste, avec magnétisme et sélection multiple. Le modèle canonique n'est modifié qu'au relâchement, après validation. Les fantômes sont indicatifs : les conflits et limites du média sont vérifiés au commit, pas à chaque mouvement. La règle temporelle affiche localement la tête pendant le drag puis transmet une seule position. Un clic sur une poignée ne modifie plus le clip ; le trim conserve le décalage entre le pointeur et le bord.

La sélection a un signal distinct et ne reconstruit plus les listes de clips. Le snapshot des lignes est mis en cache et renouvelé uniquement après modification réelle de la révision. Les commits valides peuvent encore reconstruire les delegates ; le modèle Qt à mises à jour granulaires et la virtualisation des longues timelines ne sont pas inclus. La recette smoke vérifie que sélectionner et chercher ne renouvellent pas les lignes, puis que move/undo/redo les renouvellent exactement trois fois.

En fermeture normale : revision, row_updates, commit_timing (médiane/max des appels synchrones), drag_count, last_drag (nombre d'événements et intervalle max), qml_warning_count. Les intervalles d'événements souris ne mesurent pas les FPS affichés et dépendent de la cadence de la souris. Tester glisser/trim, sélection groupée, règle, zoom, annulation et refus de chevauchement. Pas de nouvelle dépendance. Le smoke reste un test du bridge et de chargement, pas une simulation souris.


## Lot 04A.2 — Tête de lecture directement manipulable

Retour propriétaire : la fluidité s'est améliorée avec 04A.1, mais la ligne rouge reste peu pratique. Poignée rouge de 27 px dans la règle, zone de prise de 31 px en haut et 13 px sur la ligne (sur les pistes). Le drag conserve le décalage de prise, sans saut initial. Clic/glisser sur la règle ou les zones vides, défilement horizontal automatique en bord de viewport pendant le geste, Escape annule ; Alt+clic sur la ligne laisse passer la manipulation du clip situé dessous. Boutons début, -1/+1 image, raccourcis gauche/droite (hors focus du zoom), affichage secondes et numéro d'image. Aucun snap aux bords des clips pour la tête, précision à une image. Position provisoire dans QML, un seul seek final, aucune révision du montage ni reconstruction des lignes pour le scrubbing.

Smoke étendu avec événements souris QtTest sur la poignée, la ligne et la règle ; conserve les contrôles move/undo/redo. Test de coordonnées à 90 px/s et vérification de l'absence de révision/row_update durant les déplacements. La fluidité visuelle, le défilement automatique, Alt et les raccourcis restent à vérifier manuellement. Aucun changement de dépendance (QtTest fait partie de PySide6), du moteur MLT ni du backend. Le lot 04B reste à faire après validation.


## Lot 04B — Aperçu révisionné sur fixtures

Le nouveau lanceur studio_native_editor.py réutilise la timeline 04A et le générateur de médias 03. Le mode historique sans MLT reste disponible. Graphes vidéo et audio dérivés du snapshot canonique, seeks explicites, proxy 540p, fond noir et silence pour les trous, piste vidéo inférieure plein cadre et piste supérieure avec rectangle fixe (convention du POC, pas un effet canonique enregistré). Le mix est préparé par MLT à chaque révision ; la durée de travail reste fixe à 12 s. Le transport Qt lit le PCM en mémoire. Les médias, chemins et identifiants sont exclusivement les quatre fixtures locales. Aucun chargement de projet ni accès serveur.

Le worker est propriétaire du graphe, une demande en vol, changements coalescés vers le dernier snapshot, cache RGB borné 24 images, prélecture 12 et tampon de départ 8. Les images et le PCM d'une ancienne révision ne sont jamais réutilisés pour la nouvelle. La tête reste locale pendant le drag, preview au relâchement. Le transport s'arrête pendant un geste ou une édition ; pas de reprise automatique. La reconstruction peut prendre du temps, le moniteur est masqué jusqu'à une image valide. Le test --check contrôle les positions et le mix avant/après déplacement, trim/split et suppression ; --smoke exerce la fenêtre et la dernière révision puis le transport muet. La synchronisation physique et les performances réelles ne sont pas garanties.

    git pull --ff-only origin migration/react-frontend && python -I outils/parcours/studio_native_editor.py --check
    python -I outils/parcours/studio_native_editor.py --smoke
    python -I outils/parcours/studio_native_editor.py

Recette manuelle : positionner la tête à 3 s, déplacer V2 vers 4 s, vérifier la disparition du rectangle à 3 s et sa présence à 5 s ; déplacer A2, vérifier la tonalité à la nouvelle position ; scinder, rogner, supprimer, undo/redo ; lecture après changement et gestes rapides. Le mode 04A reste utile pour isoler les problèmes d'interface.


## Lot 04B.1 — Scrubbing vidéo en direct

Retour propriétaire : le moniteur ne suivait la tête qu'au relâchement. Le drag transmet désormais les nouvelles positions alignées sur une image au contrôleur, sans commit du modèle ni reconstruction de la timeline. Une seule demande de décodage reste en vol ; la prochaine vise la position la plus récente, sans accumuler les événements souris. La prélecture est suspendue pendant le geste, le cache RGB existant est réutilisé dans les deux sens, et une image intermédiaire disponible peut être présentée si elle rapproche le moniteur de la cible. La dernière image de la révision courante reste visible pendant les recherches ; jamais d'image d'une ancienne révision. Au relâchement la position exacte est prioritaire, Escape restaure la position initiale. Audio interrompu durant le geste, pas de scrubbing sonore. Le mode 04A sans moteur reste inchangé.

Le smoke intégré vérifie désormais des images cibles atteintes AVANT relâchement de la souris (avant puis arrière), la position exacte au relâchement, l'absence de mutation du document et la reprise de lecture. En fermeture normale : scrub_requests, scrub_images_delivered, scrub_release_to_exact_p95_ms (délai logiciel au provider, pas FPS écran). Il est normal de sauter des images intermédiaires lors d'un geste rapide ; la latence et la fluidité sur Windows restent à qualifier. Recette : --smoke puis lancement normal de studio_native_editor.py, déplacement lent/rapide dans les deux sens, traversée des limites de clip, Escape, relâchement précis. Aucun changement de dépendance ni backend.


## Lot 05A — Pistes dynamiques

Retour propriétaire : scrubbing vidéo direct jugé satisfaisant. Le lot 05A introduit jusqu'à huit pistes vidéo/audio au total, ajout en tête de la famille, renommage, montée/descente dans la même famille, verrouillage des opérations d'édition et de réorganisation, masquage vidéo, sourdine audio, suppression uniquement des pistes vides et déverrouillées. Le verrou ne bloque pas la visibilité/sourdine ni son propre retrait. Toutes les actions passent par la validation canonique et undo/redo. Les médias restent ceux de la fixture ; transférer un clip existant sur une nouvelle piste avec la flèche. Aucun ajout de fichiers. Les en-têtes suivent le défilement vertical de la timeline. Pas de solo, de groupes de pistes ni de mixage avancé.

Le plan MLT accepte désormais un nombre variable de pistes, y compris aucune. La piste vidéo la plus basse reste plein cadre et toutes les autres utilisent l'incrustation fixe du POC (superpositions au même emplacement, pas encore d'inspecteur). Le fond noir et le silence sont conservés. Une piste masquée/muette fournit un segment vide ; aucune piste n'est renumérotée pour préserver son rôle visuel. Chaque modification de piste renouvelle la révision, même un renommage/verrouillage ; optimisation de ces changements non audiovisuels ultérieure. Le test natif --check couvre masquage/sourdine, ajout/transfert, suppression de pistes vides et timeline vide, en plus des scénarios précédents. Tests unitaires de contrat étendus.

Recette UCRT64 : pull puis studio_native_editor.py --check et --smoke, puis lancement normal. Ajouter deux pistes, transférer un clip compatible, masquer/rétablir une piste vidéo, couper/rétablir une piste audio, verrouiller et essayer de modifier, renommer, réordonner, supprimer une piste vide, undo/redo et vérifier le défilement vertical. Les performances et la composition des graphes étendus restent à qualifier sur Windows. Aucun changement de dépendances, de backend ou de main.


## Lot 05A.1 — Glisser-déposer vertical

Le transfert par bouton → était disponible ; le drag ne suivait que l'axe horizontal. Le corps d'un clip unique suit désormais les deux axes en QML, avec zone cible mise en évidence, contrôle visuel du type, verrouillage, chevauchement et limites, puis une commande atomique move avec destination au relâchement. Le transfert purement vertical conserve le temps exact (pas de magnétisme horizontal à delta nul). Les groupes restent horizontaux, les trims ne changent pas de piste. Escape ou un dépôt invalide annule le geste ; aucun écrasement/ripple automatique. Validation Python inchangée, undo/redo et reconstruction MLT par révision. Pas de nouvelle dépendance. Pour V2 vers V1, déposer dans une zone libre (la fixture V1 occupe 0–6 s) ou ajouter une piste vide. Le bouton → reste disponible. Test natif manuel nécessaire.


## Lot 05A.2 — Montage par écrasement

Demande propriétaire : déposer un clip sur un autre et scinder l'occupant pour lui laisser la place. Case Écrasement activée par défaut pour le drag d'un seul clip (sur la même piste ou une autre compatible). Désactiver pour retrouver le refus de chevauchement. Le transfert via bouton → conserve le comportement prudent précédent. Aucun ripple : le temps des autres clips ne change pas. Soustraction d'intervalles semi-ouverts [début, fin) : conserver les portions hors du nouvel intervalle, ajuster source_in de la portion droite, attribuer un nouvel ID uniquement si deux portions sont conservées ; une portion entièrement recouverte est retirée du montage, pas du fichier source. Toute l'opération est validée et enregistrée en une révision, undo/redo restitue le montage exact. Pas de changement des pistes voisines, ni d'écrasement groupé, ni de modification de pistes verrouillées. L'ancien mode move sans overwrite reste strict. Le POC v1 ne contient pas d'effets ni de captions.

Pendant le geste, la piste et les portions recouvertes sont signalées en orange, rouge si le dépôt est invalide. Le modèle n'est changé qu'au relâchement. Exemple V2 de 2 à 4 s sur V1 de 0 à 6 s : V1 devient trois clips 0–2 (source 0–2), 2–4 (clip déplacé), 4–6 (source 4–6). Tests unitaires de découpe, bornes, multi-chevauchement, même piste, historique et plan ; --check vérifie les frontières vidéo et les fréquences audio avant/pendant/après écrasement. Recette Windows requise, aucune modification du moteur de production ni des fichiers sources.


## Lot 06A — Transformations propres aux clips

La fixture passe au schéma canonique v2. Le rectangle d'incrustation est désormais déterminé par les propriétés du clip, pas l'indice de piste. Valeurs initiales du clip bleu : scale=35, x=28, y=-22 (position exprimée en pourcentage du cadre, centre à 0), opacity=100. Valeurs par défaut : scale=100, x=y=0, opacity=100. Le plan audio ne change pas. Le graphe vidéo crée une couche MLT par clip visible (24 maximum), ordonnée par piste et bornée à son intervalle. Transformations statiques seulement, même convention géométrique que render/composition.py, arrondi aux pixels du proxy 540p. La transparence affine et la parité visuelle native doivent être qualifiées. Aucune promesse de parité pixel à pixel FFmpeg/MLT.

Inspecteur accessible après sélection d'un clip vidéo non verrouillé : échelle 25–200 %, X/Y -100–100 %, opacité 0–100 %, remise aux valeurs par défaut et validation en une révision. Le mouvement, trim, split et écrasement conservent les transformations de chaque portion. Le graphe et cache sont invalidés au commit, pas pendant l'édition des champs. Le prototype accepte v1/v2 mais refuse explicitement les autres effets, texte, rotation, fondus et audio modifié, pour éviter de les ignorer. Rotation, crop, ancrage et manipulation directe du moniteur restent à faire. Le coût d'une couche par clip et la fluidité sur des montages plus grands doivent être mesurés.

Recette : pull, studio_native_editor.py --check et --smoke, puis ouverture normale. Déposer le clip bleu de V2 sur V1 : il reste petit sur fond noir pendant la zone écrasée ; Undo restaure le montage précédent. Sélectionner le clip et Inspecteur : modifier échelle/position/opacité, appliquer, scinder et déplacer, vérifier le résultat. Le --check vérifie la conservation de la géométrie après écrasement, le changement de position, l'opacité nulle et l'ordre des pistes. Aucun changement de backend, de dépendances ou de main.


## Lot 06B — Transformation directe dans le moniteur

Après validation fonctionnelle propriétaire de 06A, ajouter un cadre de sélection pour un clip vidéo visible, non verrouillé et actif à la tête de lecture. Le cadre tient compte du letterboxing et de l'arrondi du proxy. Glisser le corps change X/Y, quatre coins redimensionnent proportionnellement autour du centre, bornes canoniques inchangées. Échap annule. Les champs de l'inspecteur restent disponibles pour les positions hors cadre et les réglages précis. Pas de rotation ni crop à ce stade.

Aperçu MLT temporaire : modifier le rectangle de la transition individuelle sur le worker, décoder une image à la position courante, restaurer le rectangle d'origine dans finally. Une seule requête en vol, prochaine cible coalescée ; résultats limités à l'identité du geste, révision, clip et image. Aucun résultat temporaire dans le cache de lecture. L'image de départ est restaurée à l'annulation/fin du geste, puis la transformation finale est validée via setTransform (un seul undo, révision et reconstruction). Les propriétés en cours sont provisoires, aucun changement de document durant le drag. La cadence réelle dépend de MLT, du matériel et de la composition. Le --check compare image temporaire centrée et restauration exacte de l'image d'origine. Deux tests de contrat ajoutés. Pas de nouvelle dépendance. Test manuel Windows : tête à 3s, sélectionner V2, glisser l'image, coins, annuler, Ctrl+Z, lecture et scrubbing ; la sélection ne s'affiche pas lorsque le clip n'est pas actif ou pendant la lecture. Le support natif de la modification de transition à chaud doit être qualifié par --check ; aucune affirmation de FPS écran.

Le smoke intégré exerce aussi le déplacement du cadre via QtTest, attend une image temporaire avant relâchement, vérifie la révision unique puis undo et lecture. Les poignées et Escape restent en recette manuelle.


## Lot 06C — Presse-papiers et duplication

Presse-papiers interne au prototype, instantané indépendant des clips, sans copie de fichier. Ctrl+C copie la sélection, Ctrl+X la coupe (le presse-papiers n'est remplacé que si la suppression réussit), Ctrl+V colle à la tête (premier clip aligné, décalages relatifs et pistes d'origine conservés), Ctrl+D duplique après la fin de la sélection, Ctrl+Shift+V applique uniquement les transformations vidéo d'un clip copié à la sélection vidéo. Menu clic droit sur clip ou zone vide de piste, avec collage sur la piste cible à la tête pour une sélection issue d'une seule piste compatible. Alt+glisser copie en conservant les originaux, groupes horizontaux ; le glisser-déposer vertical reste limité à un clip. Si une copie Alt ou duplication recouvrirait ses originaux, le dépôt est refusé. Le mode Écrasement s'applique aux autres clips de destination ; si désactivé, chevauchement refusé. Ctrl+V peut écraser les originaux si la position et le mode le demandent. Chaque mutation est atomique et annulable ; copier ne crée pas de révision. Le presse-papiers n'est pas lui-même annulé par Undo et ne persiste pas entre fenêtres/sessions. Aucun accès au presse-papiers système. Limites 12 secondes, huit pistes, 24 clips vidéo visibles conservées. Pas d'images clés ni de nouveaux types de propriétés.

Recette Windows : sélectionner V2, Ctrl+D (copie de 4 à 6 s), Ctrl+Z ; Ctrl+C, tête à 4 s, Ctrl+V ; Ctrl+X puis Ctrl+V ; copier V2 et sélectionner V1, Ctrl+Shift+V ; clic droit zone vide de piste compatible ; Alt+glisser (original intact), avec/sans Écrasement ; vérifier le refus sur piste verrouillée et Ctrl+Z/Y. Tests unitaires de snapshots, groupe, écrasement, propriétés, collisions, limites et pistes. Pas de changement MLT, backend ni dépendances.

Le smoke intégré vérifie aussi le bridge copie sans révision, duplication et undo, coupe, collage avec conservation des propriétés, double undo et retour à un aperçu de la révision restaurée. Les raccourcis clavier, le menu et Alt+glisser restent en recette manuelle.


### Lot 06C.1 — Contraste du menu contextuel

Retour capture Windows : fond blanc et texte clair illisible avec le style Basic. Menu contextuel rendu en Popup.Item, fond sombre explicite, composant DarkMenuItem avec couleurs distinctes pour texte actif/inactif, survol/sélection, raccourcis alignés à droite et séparateur contrasté. Actions et conditions enabled inchangées. Qt 6.12 du POC prend en charge Popup.Item. Vérification visuelle Windows nécessaire : clic droit sans puis avec presse-papiers, survol et navigation clavier. Aucun changement de modèle, moteur ou dépendances.


## Lot 06D — Rotation statique

L'inspecteur permet la rotation 0/90/180/270 degrés, exactement les valeurs canoniques v2 supportées par le rendu FFmpeg. Rotation avant ajustement proportionnel dans le cadre échelle/X/Y, sans déformation ; portrait centré, fond transparent composé sur les pistes inférieures. Pour les deux sources vidéo synthétiques 16:9, le worker produit à la demande un proxy tourné all-intra dans le dossier temporaire, réutilisable entre révisions (au plus six variantes). Le rectangle MLT et le cadre QML suivent la taille ajustée du portrait. Les transformations directes X/Y/échelle préservent l'angle, les copies/splits/écrasements et le collage des propriétés également. La remise à zéro inclut l'angle. Pas de rotation libre, pas de crop ni ancrage personnalisable (absents du contrat canonique), pas d'animation. Première rotation potentiellement plus lente (encodage proxy), réutilisation ensuite. Aucun fichier source ni backend modifié.

--check compare chaque angle au rendu FFmpeg indépendant sur la mire à 1 s (MAE échantillonnée <=15, vérification fond noir latéral, et restauration exacte après transformation temporaire), plus tests précédents. Trois tests unitaires de géométrie, préservation et validation. Recette Windows : sélectionner la mire à 1 s, Inspecteur 90/180/270°, vérifier l'orientation et proportions, puis déplacer/redimensionner le clip tourné, dupliquer, annuler, reset. La parité pixel à pixel et la fluidité native restent à qualifier. Les limites de la fixture demeurent (16:9, 12 s, 24 clips visibles).


## Lot 06D.1 — Inspecteur latéral sombre

Retour capture Windows : fenêtre Inspecteur blanche, texte illisible. Remplacement de la fenêtre modale par un panneau permanent à droite du moniteur, thème sombre, affichage automatique du clip sélectionné et de son état verrouillé. Échelle, X/Y, opacité et rotation restent les valeurs canoniques existantes. Boutons Réinitialiser (brouillon) et Appliquer (une révision), panneau escamotable par Inspecteur ou ×. Brouillons non appliqués réinitialisés lors d'un changement de sélection/révision ; la manipulation directe du moniteur actualise les champs après validation. Les raccourcis globaux sont suspendus lorsqu'un champ de saisie de l'inspecteur a le focus. Renommage de piste : fond et titre sombres explicites. Le moniteur et la timeline restent utilisables sans fenêtre bloquante. Aucun changement de modèle, moteur ni dépendances. Vérification visuelle et saisie Windows requises.

Le smoke intégré vérifie aussi l'affichage du panneau, les valeurs de sélection, l'absence de mutation au brouillon, le clic Appliquer, Undo et le retour de l'aperçu. Le contraste reste à vérifier visuellement.


## Lot 06D.2 — Espace réservé à la timeline

Retour capture Windows : l'espace moniteur/inspecteur s'étendait verticalement au détriment des pistes. Hauteur de l'espace supérieur explicitement bornée (286 px par défaut), calcul du maximum à partir de la hauteur de fenêtre et des barres fixes ; timeline d'au moins 220 px, défilement vertical existant conservé. Séparateur horizontal saisissable entre aperçu et commandes de montage, double-clic pour revenir à la hauteur initiale. Fenêtre minimale adaptée aux barres fixes ; le mode timeline seul démarre sans inspecteur. Smoke étendu : hauteur visible à l'ouverture, taille minimale, déplacement du séparateur sans disparition de la timeline. Validation graphique Windows requise. Aucun changement de modèle, moteur ou dépendances.


## Lot 06D.3 — Zoom et règle temporelle adaptative

Retour capture Windows : au zoom minimal, les 12 secondes occupaient 600 px et la partie droite de la timeline restait vide. La durée du prototype reste volontairement limitée à 12 s (graphes vidéo/PCM et fixtures). Le zoom minimal ajuste exactement cette durée à la largeur du viewport, mode initial et bouton Ajuster ; les boutons −/+ et le curseur permettent de zoomer jusqu'à 900 px/s (30 px/image). Les graduations majeures et mineures s'adaptent en nombre entier d'images à 30 i/s : secondes au zoom large, secondes + numéro d'image aux zooms rapprochés. Pas d'extension de durée implicite. La tête reste à la même position dans le viewport si elle est visible et que les limites de défilement le permettent ; sinon ancrage au centre. Aucun changement de document lors du zoom, aucune reconstruction du graphe. Barre horizontale seulement si nécessaire. Horizon exposé par le bridge à QML. Smoke : largeur ajustée, zoom plus fin, ancrage et absence de mutation, tests de tête adaptés à l'échelle effective. Vérification graphique Windows nécessaire. Aucun changement de dépendances, backend ni moteur.


## Lot 06E — Magnétisme dans le moniteur

Accrochage indépendant du magnétisme temporel. Pendant le déplacement direct d'un clip visible, rapprocher son cadre du centre horizontal/vertical ou des bords du programme : seuil inférieur à 9 pixels du moniteur, calcul sur le rectangle ajusté (y compris les rotations portrait), repères turquoise sur les axes concernés. Positions quantifiées au pourcentage entier du modèle : un alignement de bord peut donc rester légèrement approximatif. Bouton Align. pour activer/désactiver, touche Maj maintenue pendant le drag pour déplacement libre. Les coins conservent le redimensionnement proportionnel sans snap. Un clic sans déplacement ne modifie pas les propriétés. Aperçu temporaire MLT et commit unique au relâchement conservés ; Escape annule. Le smoke vérifie un déplacement près du centre avec guides avant relâchement, document intact pendant le geste, commit X/Y=0 et undo avec aperçu restauré. Les bords, le contournement Maj et l'ergonomie restent à vérifier sous Windows. Pas de modification du moteur, du backend ou du modèle canonique.


## Lot 07A — Fondus linéaires vidéo et audio

Paramètres canoniques v2 video_in/video_out et audio_in/audio_out en ticks, édition en nombre d'images (30 i/s) dans l'inspecteur : onglet Fondus pour vidéo, accès direct pour audio. Les deux durées ne dépassent pas la durée du clip. Appliquer en une révision, reset des seuls fondus sur cet onglet. Le passage entre onglets conserve les brouillons jusqu'à application ou changement de sélection/révision. Copie/duplication conservent les fondus ; transform conserve les fondus ; collage des propriétés vidéo les borne au clip cible. Trim borne proportionnellement les durées ; split et overwrite conservent seulement les fondus associés aux bords d'origine restants, sans générer de nouveau fondu au point de coupe. Cette politique ne prétend pas préserver exactement l'enveloppe au milieu d'un fondu scindé.

Vidéo : multiplier l'opacité par une enveloppe linéaire évaluée à chaque position, sur le worker, sans animation implicite ni dépendance à l'ordre des seeks. Aperçu temporaire des transformations conserve le fondu. Audio : traiter les échantillons des segments concernés dans des WAV temporaires, puis mixer avec le graphe MLT existant ; pas de modification des sources. Nettoyage des WAV temporaires au rebuild suivant après libération du graphe. Le mix reste offline et le prototype limité à 12 s. Test --check compare couleurs du composite à des mélanges attendus, tonalité 880 Hz pendant les rampes et seeks inverses, restauration après transformation temporaire. Six tests unitaires pour validation, copie, coupe, trim et enveloppe PCM. À qualifier sous Windows. Pas encore de transition croisée entre clips ni d'images clés, de volume réglable ou de rotation libre. Aucun changement backend ou main.


## Lot 08A.1 — Catalogue et ouverture structurelle des projets réels

Le lot 07G.4.4 est confirmé sous Windows par le propriétaire ; CI
48534323402 réussie. Le POC MLT reste lié aux quatre médias de fixture
et à un horizon de douze secondes. Ne jamais présenter ce rendu comme
un aperçu de projet réel. 08A est donc scindé : 08A.1 consultation
native et 08A.2 adaptation des médias/du moteur, à qualifier séparément.

Depuis la racine du dépôt, après arrêt du serveur individuel, utiliser
runtime.selected_text_enabled=false et lancer python -m ai_studio
serveur. Le navigateur Qt se lance avec :

    python -I outils/parcours/studio_native_editor.py --projects

Générer un lien neuf avec python -m ai_studio lien dans un autre
terminal, coller l'URL dans le champ masqué puis Connecter. La session
propriétaire reste en mémoire et remplace la précédente session
navigateur ; Oublier efface seulement sa référence locale. Le serveur
individuel refuse les routes de projet comme auparavant. Aucun moteur
autonome n'est nécessaire pour cette recette.

Le catalogue paginé (50 projets) affiche nom, archivage et révision ;
l'ouverture recharge le document courant, sans présumer que la révision
du catalogue est toujours la dernière. La vue Qt affiche format,
cadence, durée, pistes, états et positions des clips avec un schéma
temporel et un arbre de détails en ticks exacts. L'échelle graphique
est indicative ; la vue ne décode aucun fichier. Les documents v1/v2
restent inchangés. Projet archivé consultable, jamais modifiable.
Les pages sont des lectures distinctes, pas un snapshot global.

Deux GET propriétaires dans le port existant /api/studio-edit :
native-projects?offset=N et native-projects/ID. Le snapshot valide
le document et refuse les sources Creative réservées ; seules les
métadonnées des médias référencés (identifiant, nom, type, durée)
sont retournées, sans chemin, blob, licence détaillée ni secret.
Le Store utilise son initialisation et ses verrous habituels ;
aucune mutation métier, aucun accès disque au profil depuis Qt.
Client loopback fermé, pas de redirection automatique, réponse bornée,
contrat vérifié localement et travail hors thread UI. Les erreurs
effacent la vue et nécessitent une nouvelle connexion.
Le lanceur sans --projects conserve la démonstration 07G.4.
Aucune activation v3, sauvegarde, import, IA ou export dans 08A.1.
Tests HTTP locaux et fixtures ; CI et recette Windows à confirmer.


## Lot 08A.2.1 — Préparation des médias réels avant décodage

Recette 08A.1 sous Windows : connexion et ouverture d'un projet v1 vide
confirmées, CI 48543918964 réussie. La vue non vide reste à qualifier.

Le bouton « Vérifier les médias » du lanceur --projects récupère le
manifeste des seuls médias placés (même masqués/muets) pour la révision
courante, puis les copie dans un dossier temporaire dédié. Le serveur
réutilise le stream propriétaire et son contrôle SHA-256, identité de
fichier et exclusion Creative. Aucun chemin ou secret renvoyé. Un média
non placé est refusé par la route projet. Le contrôle révision est fait
avant chaque transfert et le manifeste est relu à la fin ; ces lectures
ne constituent pas une transaction distribuée atomique ni une révocation
instantanée des octets déjà transmis. Le client ne réutilise pas de cache.

Limites de qualification : 32 médias, 512 Mio cumulés, 256 Mio par
média, cible de délai 180 s (vérifiée entre lectures, socket 10 s) ;
annulation coopérative. HTTP loopback sans redirection ; en-têtes,
taille et SHA-256 vérifiés avant remise au consommateur. Les noms
locaux sont construits avec ID et extension autorisés, pas le nom
distant. Le contexte nettoie les copies lors de sa sortie normale
ou en cas d'erreur ; un arrêt brutal du processus peut laisser des
fichiers temporaires. La recette graphique ne conserve pas les copies.
Aucun décodage, proxy, export, édition ni appel fournisseur ; les
licences ne sont pas modifiées et la lecture ne confère aucun droit
de publication. Projet vide : message explicite, zéro transfert média.

Tests HTTP sur profil temporaire : média placé et non placé, empreinte
et corruption, annulation, révision concurrente, nettoyage et projet
vide. CI et recette Windows à confirmer. Étape suivante : qualifier les
proxies locaux et le moteur MLT sur ces sources vérifiées, avec refus
explicite des formats ou effets non supportés.


## Lot 08A.2.2 — Qualification locale des proxies FFmpeg

CI 08A.2.1 48545839292 réussie, retour utilisateur favorable. Le test
Windows d'un projet non vide n'est pas documenté par une capture.

Le bouton « Tester les proxies » du navigateur --projects vérifie
les sources associées à la révision, puis les convertit dans un
second dossier temporaire. Pas d'écriture du montage ni de l'original.
Formats : H.264 tout-intra YUV420p en MP4, cadence rationnelle du projet,
cadre ajusté dans 960×540 (sans étirement intentionnel), audio vidéo
AAC stéréo 48 kHz si présent ; audio indépendant WAV PCM s16le stéréo
48 kHz ; image PNG RGBA. Les sources à pixels non carrés et flux
multiples sont refusées. HDR, colorimétrie, alpha vidéo et synchronisation
audio vidéo ne sont pas qualifiés. Les sources compatibles peuvent être
refusées si la conversion ne couvre pas les bornes des clips.
La cadence et les dimensions sont contrôlées par FFprobe, la longueur
PCM par wave, les durées comparées au catalogue. Ce contrôle n'est
pas encore une preuve de parité pixel/son avec le rendu E1.

Limites provisoires : 120 s par source temporelle, 300 s cumulées,
32 médias / 512 Mio d'originaux (08A.2.1), 512 Mio de proxies ;
conversion limitée à 300 s hors préparation des copies, annulation
coopérative avec superviseur FFmpeg existant. Demuxers explicitement
autorisés, protocole fichier local, références externes MOV désactivées.
Aucune clé/API, URL source, commande utilisateur ou chemin serveur.
Le manifeste est revérifié après conversion ; les copies et proxies
sont supprimés à la sortie du contexte, sauf interruption brutale.
Les formats incompatibles échouent sans substitution. Pas de cache
persistant. Les fichiers ne sont pas encore remis au moniteur MLT.

Tests synthétiques FFmpeg réels en CI Linux : vidéo 25 i/s avec audio,
cadence fractionnaire, audio indépendant, image alpha, bornes de clip,
quotas, annulation, changement de révision et nettoyage. Recette Windows
sur projet non vide à effectuer. Le lanceur de démonstration est inchangé.


## Lot 08A.2.3 — Première qualification MLT des projets réels

CI 08A.2.2 48547130738 réussie ; retour Windows favorable, qualification
sur projet non vide non démontrée. Le navigateur --projects propose
« Aperçu MLT (muet) ». Le plan validé utilise la durée réelle du montage
(jusqu'à 300 secondes), sa cadence rationnelle et un moniteur de
proportions identiques borné à 960×540. Les coupes utilisent la grille
exacte des images, les intervalles sont convertis en bornes inclusives
MLT. Les pistes vidéo visibles sans chevauchement ni effets visuels
non neutres sont qualifiées, jusqu'à 24 clips. Les pistes masquées
sont omises, les pistes audio ignorées volontairement (aucun son).
Images fixes, textes, superpositions, cadrage source différent et
temps non alignés sont refusés ; un projet audio seul est refusé.
Le projet vide produit un message sans lancer MLT.

MLT 7 s'exécute dans un processus enfant supervisé, avec isolation
des plugins audio existante et uniquement les proxies locaux vérifiés.
Une playlist avec trous et coupes est construite, puis un maximum
de huit images réparties sur les points significatifs est décodé.
L'UI affiche les images par sélection, ce n'est pas encore un lecteur
continu ni une validation A/V. Taille RGB et durée MLT vérifiées ;
manifeste relu avant remise des images. Proxies et images temporaires
nettoyés, aucune sauvegarde, aucun appel IA. Le plan du POC existant
reste inchangé.

CI : tests du plan et d'un double de MLT, sans bindings natifs.
Recette native indépendante des projets vides (UCRT64) :
    python -I outils/parcours/studio_real_mlt.py --check
Deux vidéos synthétiques rouges/bleues, coupes avec source_in non nul,
trous noirs, 110 images à 25 i/s. La recette MLT réelle reste à
exécuter sous Windows ; aucune assertion de parité pixel/son avant.
Le lot 08A.2.4 étendra la lecture et la synchronisation, ainsi que
les cas de composition non encore qualifiés.


### Correctif 08A.2.3 — Espaces noirs explicites

CI 48552982571 réussie, mais recette native Windows refusée :
RuntimeError « Trou non noir ». Le RGB fautif n'était pas journalisé,
donc la cause exacte (valeur de noir, service blank, décodage) n'est
pas établie. Le graphe réel utilisait playlist.blank ; il est remplacé
pour tous les trous par un clip H.264 noir explicite, suivant la
méthode déjà utilisée par le POC multipiste. La source locale unique
couvre le plus long trou, à la cadence et aux dimensions du moniteur.
Coupes inclusives et durée totale vérifiées ; aucun blanc natif,
aucune conversion si aucun trou. Génération FFmpeg supervisée dans
le dossier temporaire de l'aperçu, quota additionnel 128 Mio, dans
le délai existant de 90 s partagé avec MLT. Aucun fichier du projet
modifié. Le seuil RGB (12) n'est pas assoupli ; les diagnostics
indiquent désormais l'image et le triplet RGB observé.
Tests de contrat actualisés ; recette native --check à refaire.
Pas de validation A/V ni nouvelle dépendance.


## Lot 08A.2.4.1 — Lecteur vidéo interactif muet

Recette Windows da88cd6 : 110 images à 25 i/s, 10 contrôles réussis ;
CI 48555035707 réussie. 08A.2.4 est scindé : lecteur muet puis audio
et synchronisation séparés. Le plan réel 08A.2.3 et ses refus
(superpositions, effets visuels, ratios différents, texte/image)
restent inchangés. Le nouveau bouton Moniteur interactif ouvre la
révision courante avec les proxies vérifiés et les trous noirs explicites.

Un processus MLT supervisé reste actif pendant la session. Le worker
hors Qt possède les fichiers temporaires et le processus ; protocole
local par fichiers atomiques, une demande en vol et une en attente
remplaçable. Les réponses d'une génération antérieure à un seek
sont écartées. Lecture à horloge monotone rationnelle, pause, slider
sur toutes les images et pas d'une image ; position demandée distincte
de l'image réellement affichée. Les sauts observés entre images
affichées sont comptés pendant la lecture (pas un benchmark complet
des images perdues). À la fin, le lecteur attend l'image finale.
Aucun audio, ni promesse de temps réel. L'aperçu échantillonné reste
accessible.

Le manifeste est contrôlé après initialisation et toutes les 5 s
pendant la session (hors durée de lecture HTTP) ; changement de
révision/session détecté => arrêt et effacement de l'image.
Pas de révocation instantanée ni de transaction distribuée.
Session maximale 30 min, initialisation 30 s, image 10 s,
annulation coopérative et arrêt du processus supervisé avant
nettoyage. Fermeture du dialogue après fin du worker. Les fichiers
temporaires ne sont pas un cache persistant ; arrêt brutal peut
laisser des résidus. Pas d'accès au profil depuis Qt, pas d'appel IA.

Recette UCRT64 autonome, sans serveur ni projet réel :
    python -I outils/parcours/studio_real_player.py --check
    python -I outils/parcours/studio_real_player.py --demo
Deux sources synthétiques, 150 images à 25 i/s, 11 contrôles
de couleurs/coupes et dernière demande après scrubbing rapide.
La démo permet de tester les commandes graphiques. CI sans
bindings MLT : horloge, générations, protocole, arrêt et erreurs.
La recette native, la fluidité et la lecture réelle non vide
restent à mesurer ; audio et mixage au sous-lot suivant.


## Lot 08A.2.4.2 — Mixage PCM et horloge audio du lecteur

CI 08A.2.4.1 48567156748 réussie, recette native 11/11, ouverture
graphique confirmée et retour utilisateur favorable. Le moniteur
interactif dispose maintenant d'un mixage FFmpeg local préparé avant
lecture, avec sources vidéo AAC et audio WAV issues des proxies.
Les pistes masquées ou muettes sont exclues, les coupes et silences
calculés en échantillons PCM 48 kHz ; stéréo, 16 bits en sortie.
Le plan visuel MLT n'est pas modifié. Le mixage refuse les effets
audio non neutres, les clips hors grille PCM (5 ticks), les sources
trop courtes, les valeurs non finies et l'écrêtage ; aucune
normalisation automatique. Pas de qualification des décalages PTS
originaux, effets, sources multicanales ou fidélité de la resynchronisation
AAC/VFR ; ni rendu d'export. Le projet reste en lecture seule.

Limites : 24 clips audio, 300 s, 57,6 Mo de PCM final et de sources
PCM décodées, 115,2 Mo de PCM flottant de vérification ; délai mixage
120 s, en plus de la préparation des proxies. Les sources décodées
et le mix intermédiaire sont supprimés après préparation normale ;
le PCM final reste en mémoire pendant la lecture. Aucun appel IA.

Qt QAudioSink 48 kHz stéréo int16 utilise processedUSecs comme
horloge de référence ; seek/reset du tampon et nouveau départ
à la position d'image (plancher rationnel en échantillons).
Pause/scrubbing sans audio. Le retard maximum observé en images
est affiché, ce n'est pas une mesure de latence physique.
En absence de piste sonore, horloge monotone ; sortie audio
indisponible ou erreur en lecture => blocage de la lecture sonore,
pas de basculement silencieux. Le volume de sortie de qualification
est fixé à 18 %, indépendant du mix. Les révisions invalidées
arrêtent le moniteur ; contrôle périodique inchangé.

Recette indépendante du serveur : --check et --demo du script
studio_real_player.py. Deux tonalités 440/880 Hz, silences et
superposition, 12 contrôles spectraux plus 11 contrôles vidéo.
Le test automatisé ne sollicite pas le périphérique audio.
La recette graphique Windows doit vérifier son, pause, reprise,
scrubbing et cohérence des changements de couleurs et tonalités.
La synchronisation physique sortie audio/écran et le rendu des
projets non vides restent à qualifier. Les restrictions visuelles
de 08A.2.3 restent en vigueur.


## Lot 08B.1 — Médiathèque commune et import local

CI 08A.2.4.2 48571081172 réussie, retour utilisateur favorable sur
la recette Windows. Pas de mesure physique de latence A/V enregistrée.
Le lot 08B est découpé : 08B.1 catalogue/import ; 08B.2 préparation
de placement dans un projet, puis sauvegarde révisionnée 08C.

Le bouton Médiathèque est accessible dès la connexion normale,
même sans projet. Dialogue Qt avec catalogue paginé (50), actualisation,
nom, type, durée, taille, dimensions, codec et statut de licence.
Les sources Creative réservées sont identifiées, sans donner accès à
leur contenu ni autoriser leur usage. Projection GET native-library,
aucun chemin, aucune donnée de provenance détaillée.

Import d'un fichier choisi localement, confirmation explicite, copie
temporaire bornée et SHA-256, puis POST existant assets/upload sur
loopback avec session et Origin exacte. Aucun chemin source transmis.
Le serveur conserve les validations FFprobe, formats, limites 256 Mio
par fichier et 4 Gio de médiathèque, stockage adressé par empreinte
et déduplication. Le client valide l'identité de la réponse ; une
réponse perdue ne prouve pas l'échec de la mutation, donc pas de
relance automatique. Actualiser le catalogue avant de réessayer.
Le fichier d'origine reste intact ; une réimportation identique
conserve la licence et la provenance existantes. Une nouvelle
entrée a une licence inconnue, pas de droit implicite.

Le dialogue utilise un worker unique hors Qt et refuse sa fermeture
pendant une requête. Pas d'annulation d'un import déjà envoyé.
Le projet courant, ses révisions et ses pistes ne sont pas modifiés.
Aucun placement, export, suppression, modification de licence, appel
IA ou second stockage. Les contrôles et les tests HTTP sont intégrés
à la recette test_studio_project_local_transport.py déjà en CI.
Recette Windows : --projects, connexion normale, Médiathèque,
import d'un média local puis réimport identique ; vérifier le catalogue
et l'absence de doublon. Le placement reste au sous-lot suivant.


### Correctif 08B.1 — Diagnostic et localisation de l'import

CI initiale 48572124468 réussie mais le propriétaire signale que les
fichiers importés n'apparaissent pas dans la médiathèque Windows.
Cause exacte non encore déterminée (aucun code HTTP ni message fourni).
La comparaison initiale mélangeait les métadonnées lstat et fstat ;
elles sont désormais comparées séparément avant/après lecture du même
objet, avec contrôle d'identité chemin/handle lorsque disponible,
taille et SHA-256. Aucun relâchement des contrôles du stockage serveur.
Les refus métier connus sont affichés avec le statut HTTP ; le texte
arbitraire du serveur, chemins et secrets ne sont pas propagés.
Après import confirmé, le GET paginé localise l'ID exact (y compris
doublon ancien) dans la même transaction que sa page, et Qt sélectionne
la ligne. Une erreur de rafraîchissement est distinguée d'un refus
d'import. Pas de relance automatique ni mutation du projet.
Tests de localisation, diagnostics, métadonnées et import HTTP WAV
avec FFprobe réel en CI après installation de FFmpeg. Recette Windows
à refaire ; en cas de refus, relever le message exact en bas du dialogue.


## Lot 08B.2 — Placement local des médias dans un brouillon réel

Le correctif d'import 0ed09b5 est validé sous Windows ; CI 48579274885
réussie après correction du PYTHONPATH. Le bouton « Éditer un brouillon
local » ouvre un dialogue à partir d'une révision de projet non archivé.
La médiathèque paginée est relue via le GET propriétaire existant.
Aucun POST, aucun accès disque au profil, aucun transfert de blob.
La référence serveur et le brouillon sont distincts et la fermeture
d'un brouillon modifié requiert une confirmation de perte.

Création de pistes vidéo/audio/image, glisser-déposer interne d'un
média du catalogue sur une piste à une position en images ; possibilité
alternative de préciser début, source et durée puis Ajouter. Vidéo et
audio : durée initiale entière en images (arrondie vers le bas) ;
image : trois secondes arrondies vers le bas. Sélection d'un clip dans
la vue ou l'arbre, modification de ses valeurs et piste de destination,
suppression du clip sans suppression du média. Annuler/rétablir local
(40 snapshots). Modèle indépendant du POC 30 i/s / 12 s ; grille entière
du projet, limite canonique de 6 h. Les références et le document sont
validés ensemble avant publication locale de la commande. Refus des
pistes verrouillées, collisions sur piste, média Creative réservé,
incompatibilités et dépassements de la source. Les clips préexistants
hors grille ne sont pas réécrits automatiquement ; rognage avec effets
non qualifié refusé. Pas de modification des textes, sous-titres ou
automations v3. Les sources réservées ne deviennent jamais utilisables
par le seul import.

Le brouillon ne peut pas encore être sauvegardé ni prévisualisé dans
MLT : le lecteur actuel reste lié à la révision serveur. Le schéma
temporel n'est pas un rendu. Pas de promesse de conservation à la
fermeture ni de parité avec le POC. Lot 08C : persistance explicite avec
contrôle de révision, puis réouverture et recette du moniteur réel
avec les médias importés. CI : modèle pur ; glisser-déposer et interface
à qualifier sous Windows.


## Lot 08C — Persistance et lecture de la révision enregistrée

Recette 08B.2 validée sous Windows et CI 48588406349 réussie.
Le bouton « Éditer le montage » ouvre le brouillon, avec Enregistrer,
Vérifier la révision, Recharger, Historique serveur et Lire le montage
enregistré. Enregistrement explicite uniquement, via POST natif
propriétaire (Origin exacte, cookie, X-AI-Studio, JSON strict borné).
Pas de nouveau stockage : Store._change est exécuté sous transaction
d'écriture avec contrôle expected_revision ; la projection native
est produite dans la même transaction avant commit. Le serveur
revalide le document et les références, refuse Creative et archivage,
ne modifie pas nom, format ou version de schéma par cette route.
Un document identique ne crée pas de révision supplémentaire.

Le client compare ID, numéro de révision, document et métadonnées des
médias à son candidat. Le succès actualise la base du brouillon sans
effacer l'annulation/rétablissement local. Une commande d'annulation
après sauvegarde est donc une nouvelle modification locale, pas une
annulation durable implicite. L'historique serveur est paginé au
transport ; le dialogue montre les 50 dernières entrées, en lecture
seule. Undo/redo/restore durable non exposé dans ce dialogue.

En cas de conflit ou réponse incertaine, le brouillon est conservé
et les modifications/enregistrements sont bloqués. Vérifier la révision
permet de confirmer un contenu identique à la révision attendue +1
(équivalence de contenu, pas preuve d'identité de la requête), ou de
constater que la base est inchangée. Aucun POST de relance automatique.
Une divergence reste bloquée ; Recharger demande explicitement
l'abandon des modifications locales. Pas de fusion ni autosave.
Fermer reste possible avec confirmation de perte. Le brouillon n'est
pas persistant en cas de crash. La fenêtre principale reçoit la
dernière révision confirmée, actualisation explicite si nécessaire.

Le moniteur est accessible seulement lorsque le brouillon correspond
à la base enregistrée et qu'aucun conflit n'est en attente. Il relit
le manifeste de la révision et utilise le lecteur MLT/PCM existant.
Les limites précédentes (notamment ratio, superpositions, images fixes,
effets non neutres, durée et proxies) demeurent. Pour la première
recette réelle, choisir une vidéo courte 16:9 compatible avec un
projet 16:9, sans image ni effet. Les tests de contrat HTTP couvrent
sauvegarde, réouverture, historique, concurrence, réponse perdue,
archivage, origine/session et absence de doublon. Recette réelle
Windows à effectuer ; la CI n'exécute pas Qt/MLT natif.


## Lot 08D — Déclarations de licence et bilan avant diffusion

08C : CI 48595650195 réussie et recette utilisateur Windows positive.
Le serveur de recette utilise désormais le port 18765 (8765 renvoyait
404 sur /session/challenge, conflit de port suspecté, non démontré).
Aucune modification de clé ni de données nécessaire.

Médiathèque : sélectionner un média, « Licence / droits », consulter
ou renseigner statut, titulaire, référence textuelle, notes, confirmer.
Pas de pièce justificative binaire, ni vérification juridique.
Mêmes déclarations que React, même table studio_licenses, même
validateur et même historique de provenance si présent. Le nouveau
port natif compare le document attendu et la version de provenance
dans une transaction ; la mutation appelle Store._set_license, partagé
avec Store.set_license. Pas de nouvelle version en cas de non-modification.
Les licences ordinaires non versionnées gardent le contrôle par contenu
existant (pas de détection ABA pour ces licences). Les sources Creative
réservées ou révoquées sont en lecture seule sur le port natif ;
le marqueur interne de révocation ne peut pas être saisi par ce port.
Après réponse incertaine, relire la licence avant une nouvelle demande ;
aucune relance automatique.

Projet ouvert : « Bilan des droits », lecture de la révision actuelle
avec contrôle de concurrence. Tous les médias effectivement placés,
y compris pistes masquées ou muettes ; médias non placés exclus.
Statuts déclaratifs suffisants selon ALLOWED_LICENSES existant,
hors sources réservées/révoquées. Ce bilan conservateur ne représente
pas un plan d'export précis ; il ne valide aucun droit réel.
Le contrôle de publication existant dans studio_publication reste
inchangé ; export local et publication ne sont pas déclenchés par le
Studio natif dans ce lot. Pas de durcissement global du port React
ni modification des règles historiques de rendu local.

Recette Windows : déclarer uniquement des droits réels sur un média
personnel, relire, fermer/rouvrir le catalogue et vérifier le bilan
sur un montage enregistré. Pour un média inconnu, le bilan indique
« À régulariser ». Ne pas attribuer une licence fictive à un média
réel. Tests HTTP : partage du registre, déclaration explicite,
conflit de contenu/version, révocation, révision obsolète, absence
de mutation des révisions projet. Le contrôle Creative côté natif
reste en lecture seule ; tests historiques de provenance conservés.


## Lot 08E — Lancement du Studio natif depuis React

Recette 08D Windows positive ; correction du test de révocation :
le helper owner_cookie créait une session et invalidait celle utilisée
par le test. Réutilisation du cookie existant dans ce test uniquement.

Le bouton « Ouvrir dans le Studio natif » est disponible sur la page
Montage React lorsque le serveur Windows normal a été démarré avec
--studio-natif, PySide6 installé et aucun processus natif déjà lancé
par ce serveur. GET native-launch renvoie disponibilité/occupation ;
POST avec confirmation, ID et révision attendue, contrôles communs de
session, origine exacte et mode normal. Pas de lancement en démo,
pas de chemin, commande, port ou jeton fourni par React. Le lanceur
utilise un script fixe du dépôt, le Python courant, -I, sans shell,
environnement restreint, et un pipe stdin anonyme vers le processus.
Le cookie propriétaire courant est transmis uniquement au processus
local ; pas de bootstrap ni rotation de session, pas de jeton dans
argv, URL, réponse HTTP, logs ou fichier. Le Studio relit le projet
et exige la révision attendue. Les deux interfaces partagent la
session et les protections de révision existantes ; une nouvelle
connexion ou l'arrêt du serveur invalide les deux.

202 signifie processus démarré et transfert écrit, pas ouverture
graphique confirmée. Un processus lancé via React à la fois par
instance serveur, aucun arrêt forcé du Studio (brouillon possible).
Un Studio lancé manuellement n'est pas détecté. La fermeture du serveur
ne tue pas le Studio ; il faudra reconnecter sa session ou le fermer.
Pas de synchronisation temps réel ni de changement de permissions
du moteur des agents. Relire le projet React après édition native.
Le bouton est désactivé si une modification React est en attente.

Recette Windows : fermer le Studio précédent, arrêter le serveur,
git pull, puis python -m ai_studio serveur --port 18765 --studio-natif
(le navigateur s'ouvre avec le bootstrap habituel). Depuis la page
React Montage d'un projet, confirmer « Ouvrir dans le Studio natif ».
Vérifier l'ouverture du bon projet et la session React toujours valide,
le refus d'un second lancement, la sauvegarde native, Relire côté React,
puis fermer et relancer. Aucune installation de protocole Windows
ni dépendance supplémentaire. Les tests simulent Popen et vérifient
le vrai transport HTTP et le contrat React ; ouverture graphique
Windows à qualifier.


## Lot 08F.1 — Qualification de l'hôte desktop hybride

08E : CI 48784955865 réussie et ouverture du Studio depuis React
confirmée par le propriétaire sous Windows. Le build frontend se
fait dans PowerShell (pnpm), Python/MLT dans UCRT64.

Objectif : une fenêtre principale unique, pas de réencastrement Win32
d'un processus étranger et pas de duplication du moteur de montage.
Le navigateur historique et le lancement 08E restent fonctionnels.

Point de vigilance technique : le catalogue PySide6 UCRT64 consulté
le 11/12/2026 ne liste pas les bindings QtWebEngineWidgets. Qt WebView
est un module distinct ; Qt 6.10+ sait utiliser WebView2 sous Windows,
mais la présence du package Qt WebView ne garantit ni le plugin
WebView2, ni ses bindings Python, ni son bon fonctionnement.
Sources publiques :
https://packages.msys2.org/packages/mingw-w64-ucrt-x86_64-pyside6
https://packages.msys2.org/packages/mingw-w64-ucrt-x86_64-qt6-webview
https://doc.qt.io/qt-6/qtwebview-index.html

Aucune installation ni migration de Qt dans ce lot. Le script
studio_desktop_probe.py --check signale les modules détectables,
la version Qt et les fichiers du dossier de plugins webview.
Ce diagnostic ne prouve pas qu'un moteur web est utilisable.

--host ouvre une vraie fenêtre Qt hôte avec le même QWidget Studio
que le lanceur 08E, construit dans l'unique QApplication. Les
opérations de catalogue, médiathèque, droits, montage et moniteur
restent celles du Studio existant. Les dialogues sont encore modaux,
pas encore des panneaux de la timeline intégrés à la page React.

Si QtWebEngineCore/Widgets sont importables, le panneau React
optionnel utilise un profil WebEngine non persistant, limite les
requêtes et navigations à l'origine loopback exacte du serveur,
refuse les fenêtres supplémentaires, téléchargements et permissions.
Il réutilise le cookie de la session native obtenue par connexion
manuelle ; le cookie n'est pas injecté via JS ni en URL. Le chargement
est déclenché après confirmation de l'ajout du cookie. Une
déconnexion native détruit le panneau et demande la suppression
des cookies. Aucun bridge JS natif, aucune commande depuis le web.
Ne pas considérer ces contrôles comme un audit de sécurité complet.
Un nouveau bootstrap invalide toujours les sessions précédentes.

Si WebEngine n'est pas disponible, le bouton React est désactivé
et le vrai espace Studio reste utilisable dans l'hôte. Ce n'est
pas encore une intégration web réussie. Ne pas installer le
PySide6 officiel pip dans le Python UCRT64 (risque d'incompatibilité
avec le MLT déjà qualifié). Si le diagnostic confirme l'absence,
qualifier un hôte WebView2 compatible ou une séparation du moteur
natif et du renderer React par IPC borné avant 08F.2 ; ne pas
présumer de la viabilité de ces solutions.

Recette UCRT64 :
    git pull --ff-only origin migration/react-frontend
    python -I outils/parcours/studio_desktop_probe.py --check
    python -I outils/parcours/studio_desktop_probe.py --host
Serveur normal sur port 18765, sans --studio-natif pour ce
prototype (éviter le lancement d'une fenêtre externe depuis React).
Générer le lien avec python -m ai_studio lien et le coller dans le
Studio intégré, pas dans un navigateur. Une seule connexion est
nécessaire. Vérifier ouverture d'un projet et navigation dans
l'hôte ; si le bouton Interface React est disponible, vérifier
l'affichage du build React existant, le retour au Studio et la
conservation de la session. Pas de rebuild React nécessaire ici.

CI : contrats purs du diagnostic, origine et format du cookie,
sans Qt/MLT et sans session réelle. Les comportements GUI,
WebEngine, son et performance sont à qualifier sous Windows.
L'intégration de la navigation React au Studio central,
l'harmonisation, l'IPC des agents et le lanceur unique restent
des lots suivants.


### Lot 08F.1.2 — Qualification WebView2 hors UCRT64

08F.1 : CI 48791182676 réussie, diagnostic propriétaire Windows :
Qt 6.12.1, QtWidgets/QtQuick/mlt7 présents, QtWebEngineWidgets/Core
et QtWebView absents, aucun plugin webview. Hôte Qt testé par le
propriétaire. Ne pas remplacer le PySide6 UCRT64 qualifié.

Un projet expérimental autonome desktop/CommandHQ.DesktopProbe.csproj
héberge le véritable build React via WinForms / .NET 10 Windows x64
et le SDK Microsoft.Web.WebView2 épinglé à 1.0.4370.26 (NuGet).
Pas de modification Python, du stockage, des agents, de pnpm,
du moteur MLT ni du lanceur 08E. Ce n'est pas encore le shell hybride
définitif : aucun panneau MLT intégré ni IPC audio/vidéo dans cette
recette. La qualification du rendu React et de la session constitue
le préalable à la décision d'architecture 08F.2.

Le formulaire local masque le lien à usage unique ; HttpClient
effectue le bootstrap sans proxy ni redirection, exige 303 Location /
et le cookie exact HttpOnly / SameSite Strict du serveur. L'hôte
réutilise le cookie dans un profil WebView2 InPrivate distinct.
Pas de lien secret dans la navigation web, dans les arguments ou
les fichiers du dépôt, pas de stockage applicatif du jeton.
Navigation et requêtes WebResourceRequested limitées à l'origine
locale exacte ; fenêtres supplémentaires, téléchargements et
permissions refusés, objets hôtes et messages natifs désactivés.
Ces contrôles ne sont pas un audit complet ni une garantie contre
toute activité réseau interne du runtime Chromium. Le profil temporaire
n'est pas réutilisé ; nettoyage au mieux à la fermeture.
Nouvelle connexion = rotation habituelle de session propriétaire,
le navigateur et le Studio Qt précédents peuvent perdre leur session.

SDK .NET 10 et runtime Edge WebView2 sont prérequis distincts de
l'installation UCRT64. Aucune installation automatique. Sources :
https://www.nuget.org/packages/Microsoft.Web.WebView2/1.0.4370.26
https://learn.microsoft.com/en-us/dotnet/api/microsoft.web.webview2.winforms.corewebview2creationproperties
https://learn.microsoft.com/en-us/microsoft-edge/webview2/concepts/distribution

Recette :
- Fermer l'ancien Studio et le serveur, pull sur la branche.
- PowerShell (racine dépôt) : dotnet --list-sdks ; si SDK 10 absent,
  installer explicitement Microsoft.DotNet.SDK.10 via winget après
  vérification de disponibilité. Ne pas modifier le Python UCRT64.
- PowerShell : dotnet build desktop/CommandHQ.DesktopProbe.csproj -c Release
  puis dotnet run --project desktop/CommandHQ.DesktopProbe.csproj -c Release --no-build.
- UCRT64 : python -m ai_studio serveur --port 18765 --sans-navigateur
  (sans --studio-natif pour cette qualification).
- Autre UCRT64 : python -m ai_studio lien ; coller le lien entier
  dans le formulaire masqué de l'hôte. Vérifier la version WebView2,
  le catalogue, les pages React, le projet et les médias existants.
  Ne pas partager le lien. Si build React absent, le compiler avec
  pnpm depuis frontend dans PowerShell comme en 08E.
- Le bouton de lancement Qt externe est normalement indisponible
  dans cette recette. Il n'y a pas encore de montage Qt embarqué.

CI Windows : build du projet .NET et --self-test (contrats de lien,
origine et cookie). Aucun test GUI WebView2 ni chargement de données
réelles dans la CI ; recette locale requise. Version du runtime
installé et fonctionnement effectif restent à mesurer.


#### Correctif 08F.1.2 — compilation Windows locale

CI 48793444276 réussie (build .NET et self-test inclus). Sur le PC
propriétaire, restauration NuGet réussie avec SDK 10.0.101 mais MSB3277
(WindowsBase 4/5, référence WebView2.Wpf inutile) et MSB6006 (csc.exe
-1073741819 / 0xC0000005). Le conflit WPF est traité à la résolution
des références MSBuild : retirer exclusivement WebView2.Wpf, conserver
WinForms et Core, sans activer WPF ni masquer les avertissements.
CI : traiter MSB3277 comme erreur lors du build desktop.

Le crash csc.exe est distinct, cause locale non démontrée. Un rapport
public décrit le même crash sur SDK 10.0.101 :
https://github.com/dotnet/sdk/issues/52288
https://github.com/dotnet/runtime/issues/121596
Essayer après pull : dotnet build-server shutdown ; puis
dotnet build desktop/CommandHQ.DesktopProbe.csproj -c Release
--disable-build-servers -p:UseSharedCompilation=false
Si le crash persiste, mettre à jour le SDK .NET 10 vers une version
de maintenance disponible (winget upgrade --id Microsoft.DotNet.SDK.10
--exact) ou tester un projet console vierge hors dépôt pour isoler
le compilateur. Ne pas désactiver les protections Windows. Pas de
modification du moteur Qt/MLT, du runtime WebView2 ni de l'API.


### Lot 08F.2 — Shell desktop et serveur supervisé

08F.1.2 validé sur le PC propriétaire : Windows mis à jour, SDK
.NET 10.0.405, compilation sans avertissement, WebView2 et catalogue
React réel affichés. CI 48796096259 réussie.

Le shell WinForms remplace la barre provisoire par un écran de
connexion sombre séparé, puis laisse React occuper la fenêtre.
Menu Application minimal (Accueil, Studio, Actualiser, Nouvelle
connexion, Quitter). La connexion manuelle reste disponible avec
dotnet run ; la reconnexion est explicite et peut invalider la
session précédente. Pas de relance automatique d'une écriture.
Le profil InPrivate et les filtres locaux du prototype sont conservés.
Ce n'est pas encore une fenêtre sans bordure ni un thème natif
entièrement harmonisé.

Nouvelle commande Windows, depuis UCRT64 dans le dépôt :
    python -m ai_studio desktop --port 18765

Elle vérifie mode normal et existence des builds React et .NET,
démarre le serveur existant sans navigateur, crée un lien unique
en mémoire, lance uniquement l'exécutable Release du dépôt avec
--launch-stdin et transmet le lien ASCII par stdin anonyme fermé
après l'unique message. Le shell lit au maximum 256 octets,
vérifie le format et initialise WebView2 avant le bootstrap HTTP.
Pas de secret dans argv/env, de copie vers le presse-papiers,
de commande web, de lancement du moteur des agents ni de lancement
du Studio externe. Le mode --studio-natif n'est pas activé.
La protection du port, des sessions et du profil reste celle du
serveur normal. Aucun réemploi silencieux d'un serveur existant.

Le parent attend la fermeture de la fenêtre et arrête son serveur
dans finally, même en cas d'échec du lancement. Un Ctrl+C pendant
l'attente arrête le serveur et révoque la session ; il peut laisser
la fenêtre ouverte, à fermer manuellement. Aucun arrêt forcé du
GUI et aucune garantie de nettoyage après arrêt brutal de Windows.
Si la connexion automatique expire ou échoue, demander un lien
avec python -m ai_studio lien dans un autre UCRT64 et utiliser
le formulaire ; ne pas relancer une action métier sans vérifier.
Les erreurs de navigation postérieures à la connexion restent
traitées par les pages React ; le menu permet une reconnexion.
Le lanceur ne confirme pas à lui seul que le rendu web a réussi.

Recette : fermer le prototype et arrêter le serveur précédent,
pull. PowerShell : dotnet build desktop/CommandHQ.DesktopProbe.csproj
-c Release (build React existant, inchangé). UCRT64 : python -m
ai_studio desktop --port 18765. Vérifier arrivée directe sur Accueil,
navigation vers Studio, projets existants et menu Application.
Fermer la fenêtre et vérifier le retour du terminal. Relancer.
Vérifier également le refus d'un deuxième serveur sur le même port.
Le moteur MLT reste indépendant ; moniteur et montage dans React
feront l'objet de 08F.3. Les tests CI couvrent les contrats du pipe
et la supervision simulée, pas la recette graphique.


### Lot 08F.3.1 — Contrat HTTP du moteur natif

08F.2 : CI 48815344884 réussie ; démarrage/fermeture/relaunch
confirmés sous Windows. Le serveur desktop active maintenant
native_monitor_enabled, distinct du lancement Qt externe.
GET /api/studio-edit/native-monitor : capacité, occupation et
session du propriétaire courant. POST /native-monitor/open :
project_id, expected_revision, confirm=true ; POST
/native-monitor/<id>/seek : position entière ; POST
/native-monitor/<id>/close : objet vide. Les contrôles existants
session, origine exacte, X-AI-Studio, mode normal et P0 restent
applicables. Un seul worker par serveur, ID aléatoire, cookie
propriétaire en mémoire, aucune commande/chemin/URL du client.
Le worker réutilise project_player.worker, les manifestes, proxies
vérifiés, mixage PCM et processus MLT isolé (Job Object Windows).
Pas de nouveau port ni de pont JavaScript WebView2, aucun accès IA.
Révision courante contrôlée à l'ouverture et à chaque état/commande ;
révision divergente ou nouvelle session propriétaire demande
l'arrêt de l'ancienne capacité. Le worker vérifie aussi le manifeste
toutes les cinq secondes lorsqu'il est prêt. Fermeture explicite,
annulation, nettoyage au shutdown ; arrêt non confirmé bloque
le remplacement du worker. Un worker est borné par les délais de
préparation existants et la durée de lecture 30 minutes. Quitter
la page React ne ferme pas automatiquement le worker : revenir à
un montage et Fermer le moniteur, ou fermer Command HQ.
Le diagnostic React permet de préparer, demander première/médiane/
dernière image, lire le numéro reçu et fermer. Aucune image RGB
ni PCM transférés au navigateur ; pas encore de lecture continue
ou synchronisation. Les limites 08A.2.3 restent en vigueur : vidéo
visible simple, sans superposition, image fixe, texte ou effet,
cadence/ratio compatibles, 300 s, 24 clips. Les montages image
fixe du premier test ne conviennent pas. Préparer un projet vidéo
simple, idéalement 16:9 avec une vidéo 16:9, clip aligné sur grille.
Tests CI : vrai HTTP et worker simulé, vérification contrat React,
refus des commandes invalides, révision, rotation session,
absence de mutation. Qualification réelle MLT sur Windows requise.
Recette : fermer l'application, pull, PowerShell cd frontend ;
pnpm run build. UCRT64 python -m ai_studio desktop --port 18765.
Ouvrir un montage vidéo simple dans React ; Préparer le moniteur
natif, attendre Prêt, demander les trois positions et vérifier
image demandée = décodée, fermer. Relancer puis modifier et
enregistrer le projet, vérifier Révision obsolète. Fermer desktop.
Pas de build .NET nécessaire dans ce lot.


#### Ajustement UX — confirmations modales du Studio React

Les confirmations de montage, projets/import, propositions assistées,
exports, publication, modèles, voix et lancement Qt passent dans le
composant partagé ConfirmationDialog. Dialog HTML modal (top layer
Chromium/WebView2), thème Command HQ, fond bloqué, contenu défilable,
focus initial sur le titre, retour du focus au déclencheur si possible.
Échap annule seulement hors écriture ; pas de fermeture au clic extérieur.
Conservation des cases de consentement, messages de coût/droits,
validations de révision et fonctions de mutation existantes.
Aucune nouvelle dépendance, aucun changement CSP, backend, droits ou
moteur. Périmètre Studio uniquement ; autres modules à harmoniser
progressivement. Recette Windows : ouvrir la timeline, ajouter une
piste, vérifier dialogue centré et fond inactif, annuler/Échap sans
écriture, réouvrir et confirmer, vérifier nouvelle révision.
Vérifier également la confirmation de création de projet.


### Lot 08F.3.2 — Affichage RGB natif dans React

08F.3.1 validé sous Windows (révision 5, 960 × 540, 30 i/s,
180 images, positions 0/90/179), CI 48818715931 réussie.
Confirmations modales validées également, CI 48822542281 réussie.

Le statut native-monitor expose frame_serial (null avant réception).
GET /native-monitor/<id>/frame/<serial> renvoie exclusivement
le dernier résultat RGB immuable du worker, lié à la session,
au projet, à la révision, au numéro de décodage et à la position.
En-têtes X-Studio-* vérifiés, taille exacte largeur × hauteur × 3,
maximum 960 × 540 × 3 = 1 555 200 octets, no-store, same-origin,
pas de chemin ou média original, une seule transmission à la fois.
Une demande remplacée ou une révision obsolète est refusée.
Le verrou de contrôle est relâché avant l'écriture HTTP bornée
par timeout ; la vue React ignore les réponses devenues obsolètes.

Le panneau natif est déplacé dans le moniteur central, onglet
Natif MLT sélectionné initialement. Source et Aperçu navigateur
restent distincts. React lit les octets bornés, contrôle tous les
en-têtes et convertit RGB vers RGBA opaque dans un canvas, sans
fichier, base64, blob URL, encodeur JPEG ni modification CSP.
Un nouveau numéro de décodage remplace le canvas ; changement
de révision, commande en cours ou état non prêt masque l'image.
Les images restent ponctuelles (première, médiane, dernière),
sans lecture continue, son ni liaison à la tête de lecture.
Le worker reste actif si on change d'onglet ; revenir au moniteur
natif pour le fermer, ou fermer Command HQ.
Pas de modification .NET, pas de dépendance ajoutée.
CI : HTTP avec faux worker RGB déterministe, validation des
en-têtes, taille, ancienne image, révision et origine, tests de
conversion RGB/RGBA. Qualification graphique réelle sous Windows
requise. Aucun benchmark de débit ou de colorimétrie réalisé.
Recette : fermer desktop, pull, pnpm run build dans frontend
(PowerShell), python -m ai_studio desktop --port 18765 (UCRT64).
Ouvrir montage vidéo simple, onglet Natif MLT, préparer, demander
0/90/179 si montage de 180 images, observer le canvas et les
numéros. Tester une image répétée puis fermeture ; vérifier
qu'une ancienne image ne reste pas visible après édition.


### Lot 08F.3.3 — Lecture native muette et tête de lecture

08F.3.2 validé sous Windows et CI 48824531313 réussie.
Nouveau POST /native-monitor/<id>/sample : position et expected_revision
strictes ; mêmes contrôles propriétaire/Origin/X-AI-Studio. Un seul
slot commun au transfert RGB précédent. Demande MLT révisionnée,
attente bornée 12 s hors verrou global, résultat exact epoch/serial/
position, recontrôle de session et révision avant envoi. Un seek
concurrent invalide la réponse. Timeout HTTP en écriture 10 s.
Pas de modification de projet, pas d'appel IA, pas de relance auto
en erreur. Les anciens endpoints restent utilisables.
NativePlayback utilise un canvas persistant, une requête à la fois
et une horloge performance.now avec cadence rationnelle. La tête
React est actualisée à chaque image acceptée ; les positions
intermédiaires sont sautées en cas de retard. Les générations
invalident les réponses d'avant une pause ou un seek. Déplacement
sur timeline ou slider, pas image, première/médiane/dernière,
lecture/pause, retour au début si lecture depuis dernière image.
Espace hors champ interactif et hors dialogue. Visibilité de page,
changement de moniteur, révision ou modification suspendent la
lecture ; une demande déjà en vol peut se terminer, sans image
obsolète acceptée. Aucun son, pas encore d'horloge audio.
Le compteur indique les images acceptées/sautées lors de la lecture,
pas une garantie de 30 fps. Les contraintes MLT et le transport RGB
restent inchangés ; les performances doivent être mesurées sous
Windows. Le worker reste ouvert après pause ou changement d'onglet,
fermeture explicite ou arrêt desktop requis.
Tests : horloge, générations, requête binaire et contrôles HTTP
sur faux worker. Pas de test graphique ou de benchmark CI réel.
Recette : fermer desktop, pull, pnpm run build dans frontend,
relancer depuis UCRT64. Préparer montage simple, vérifier image
initiale automatique, Lire, Pause, déplacement de tête, pas,
Espace hors contrôles, fin de lecture, révision modifiée et fermeture.

Le glisser continu sur la règle de timeline utilise pointer capture,
avec échelle figée pendant le geste et une seule demande d'image en vol.


### Lot 08F.3.3 opt.1 — Transport mémoire et instrumentation

08F.3.3 : CI 48830241151 réussie, fonctionnement Windows confirmé ;
fluidité perçue inférieure à l'ancien aperçu Chromium. Aucun compteur
avant optimisation fourni, donc aucun gain chiffré annoncé.

Le moniteur desktop sous Windows sélectionne maintenant player_memory :
SharedMemory de la stdlib, capacité bornée à 960×540×3 + 40 octets
d'en-tête, deux événements Win32 auto-reset de noms aléatoires locaux.
Le processus MLT reste supervisé par le Job Object existant ; le
parent crée et ferme les handles, l'enfant ouvre les mêmes objets,
pas de nouveau port ni fichier de pixels/requête/réponse par image.
La configuration initiale plan.json, les proxies et les autres fichiers
de préparation restent nécessaires. Le lecteur Qt historique conserve
le chemin fichier. Aucune nouvelle dépendance. Si l'IPC mémoire ne
fonctionne pas, échec explicite, pas de repli silencieux.

Un seul tampon et une demande en vol, serial/position/taille exacts,
événements pour synchroniser publication/lecture, arrêt et timeout
bornés. La boîte utilise Condition pour réveiller worker et serveur
sans attente périodique de 5 ms sur le chemin critique. Les contrôles
session, révision, provenance, accès P0 et en-têtes HTTP restent
inchangés. Le RGB est toujours transporté par HTTP vers le canvas.
Le canvas réutilise ImageData et le tampon RGBA ; si une image est
déjà due après réception, la demande suivante part sans attendre
un raf supplémentaire. Toujours une requête en vol et abandon des
positions en retard.

Mesures par image : décodage MLT, IPC hors décodage (signal, copie,
attente), serveur avant envoi (inclut les deux précédents), requête
HTTP complète (inclut serveur), conversion + putImageData (CPU,
pas un chronométrage GPU). Les durées se recouvrent, ne pas les
additionner toutes. Compteur i/s effectives = images acceptées /
temps écoulé de la lecture. Aucun benchmark réel CI MLT/WebView2.
Tests Windows : véritable mapping et événements avec enfant synthétique
supervisé, erreurs d'identité/format, arrêt, mesures ; Linux : contrat
binaire et test du chemin historique. Test UCRT64 réel :
    python -I outils/parcours/studio_real_player.py --check-memory
Le contrôle reprend les assertions couleur et audio de --check puis
décode 150 images consécutives, affiche médiane et p95 des durées.
Le test Qt historique --check reste inchangé. Recette desktop :
fermer, pull, pnpm run build dans frontend, relancer ; comparer
la même vidéo du début à la fin, relever images affichées/sautées,
i/s effectives et durées. Tampon de prélecture, réduction de taille
du proxy, pipeline GPU et synchronisation son restent à qualifier.


### Lot 08F.3.4 — Son et horloge audiovisuelle dans WebView2

Optimisation 08F.3.3 opt.1 validée : CI 48834983233 réussie ;
recette mémoire 23 contrôles, 150 images à 320×180, médiane
aller-retour 0,561 ms, p95 0,643 ms. Lecture réelle du montage
test à 960×540, 180/180 images, 0 saut, 30,0 i/s. Dernière image
24 ms requête, 1,4 ms canvas. Pas de généralisation à tous les
montages ni au 60 i/s.

GET /native-monitor/<id>/audio/<revision> : mixage s16le stéréo
48 kHz, identité session/projet/révision et nombre d'échantillons
dans les en-têtes, taille exacte, maximum 57 600 000 octets.
Zéro échantillon signifie aucune piste sonore active (pas une
erreur). Mêmes contrôles propriétaire, origine, révision, P0,
no-store et transfert borné ; un seul transfert PCM à la fois.
Pas de fichier ni URL choisi par le client. Le PCM vient du
mixage FFmpeg déjà qualifié, pas d'un nouveau moteur.
React charge une fois le mixage lors de la disponibilité du
moniteur, vérifie le contrat et convertit les échantillons vers
un AudioBuffer stéréo Float32. AudioContext créé sur geste
utilisateur, volume initial 18 %, mute et volume local.
La lecture se base sur currentTime du contexte Web Audio et
l'offset PCM rationnel ; les images demandées suivent cette
horloge, sans piste active l'horloge monotone reste utilisée.
Lecture refusée en cas d'échec de chargement ou démarrage audio,
pause/seek/fermeture/changement d'onglet arrêtent la source.
Un changement de révision invalide la session au contrôle HTTP
et au polling ; le tampon audio déjà chargé n'est pas révoqué
instantanément côté navigateur, arrêt au prochain contrôle.
La fin sonore n'est pas coupée à l'affichage de la dernière
image. Le compteur de retard mesure le décalage entre position
audio calculée et image décodée, pas le retard physique haut-
parleur/écran ; latence matérielle, dérive et stabilité réelle
restent à mesurer. Pas de prélecture vidéo ni accélération GPU.
Tampon PCM complet et conversion Float32 : jusqu'à environ
173 Mo côté client (hors copies internes), durée max 300 s
inchangée. Pas de streaming audio continu dans ce premier lot.
Tests CI : PCM simulé HTTP, validation binaire, horloge,
conversion et cycle de source Web Audio simulé. Recette Windows :
fermer, pull, pnpm run build dans frontend, relancer desktop.
Utiliser un montage 16:9 compatible contenant du son, préparer
MLT, attendre PCM stéréo 48 kHz, lecture, pause, reprise, seek,
mute/volume, fin et fermeture. Vérifier également projet sans
son. Pour la synchro perceptive utiliser idéalement un média
avec événements sonores et visuels simultanés. Pas de build .NET.


#### 08F.3.4 — correctif UX scrubbing

CI 48837598955 réussie ; propriétaire signale un moniteur saccadé
lors du déplacement de la tête. Le précédent NativeClock invalidait
la génération à chaque position à l'arrêt ; à une cadence d'entrée
supérieure au décodage+HTTP, aucune image intermédiaire ne pouvait
être peinte. Mode de geste explicite partagé entre règle, sliders
timeline et moniteur. Pendant le geste, une image terminée de la
génération courante peut être affichée ; la prochaine demande prend
la dernière cible, sans accumuler de file. Inversion de direction,
relâchement, annulation, changement lecture/pause invalident les
générations précédentes. Après relâchement, résultat exact requis
avant lecture. Le moniteur ne déplace pas la tête pendant le geste.
Le son reste arrêté. Aucun changement backend, dépendance, résolution,
mixage ou transfert. Tests horloge : glissement continu, inversion,
fin du geste et reprise. Recette Windows : tirer la règle lentement
et rapidement dans les deux sens, relâcher et vérifier image exacte,
tester les deux sliders, lecture/pause et son. Fluidité réelle et
synchro audiovisuelle restent à qualifier ; pas de benchmark annoncé.

### Lot 08F.3.5.1 — Gestes d'édition de la timeline

Correctif scrubbing CI 48838706175 réussi et geste confirmé par
le propriétaire. Déplacement de clip avec fantôme live, trim des
deux bords (poignées à partir de 12 px de largeur, zoom si nécessaire),
magnétisme optionnel sur tête et bords des clips de la piste cible
à 8 px, désactivable par Alt. La grille relative au clip préserve
les bords fixes et l'entrée source ; un bord hors grille relative
n'attire pas le clip. Trim vidéo/audio borné au média, image/texte
sans décalage source. Prévalidation locale sans clone intégral à
chaque mouvement ; rejet chevauchement, verrou, incompatibilité,
effets invalides. Pas de ripple ni écrasement. Annulation sur Échap,
perte de capture, perte de focus ou changement de révision.
Une seule proposition au relâchement, via editDoc et ConfirmationDialog
existants ; enregistrement CAS inchangé. Le moniteur ne rend pas le
fantôme ; lecture mise en pause au début du geste. Actualisation
MLT, sélection multiple, glisser-déposer médiathèque et raccourcis
supplémentaires restent aux sous-lots suivants.
Recette Windows : tirer un clip, observer fantôme, relâcher et
annuler, recommencer et confirmer ; raccourcir puis étendre chaque
bord, vérifier source/durée dans inspecteur, magnétisme et Alt,
chevauchement et piste verrouillée. Aucun changement backend ou .NET.

#### Raccourcis d'historique (anticipation du lot 08F.3.5.5)

Ctrl+Z : annuler une révision ; Ctrl+Y ou Ctrl+Maj+Z : rétablir.
Meta+Z et Meta+Maj+Z également reconnus. Les raccourcis ouvrent
la même confirmation modale que les boutons ; aucune écriture
avant validation. Ignorés pendant saisie, composition, dialogue,
scrubbing, déplacement/trim, opération bloquée ou indisponible.
Pas de répétition automatique. Échap annule le geste non enregistré.
Indication sur les boutons et tests unitaires du mapping clavier.
Recette : déplacer/trim puis confirmer, Ctrl+Z et confirmer, Ctrl+Y
ou Ctrl+Maj+Z et confirmer ; vérifier que Ctrl+Z dans un champ
texte conserve l'annulation de saisie. Pas de modification .NET.


### Lot 08F.3.5.2 — Actualisation du moniteur après édition

Raccourcis d'historique : CI 48842733605 réussie. Après une écriture
locale confirmée (save/undo/redo), la page transmet la transition
de révision au moniteur visible. Si celui-ci avait une session prête
pour le même projet et l'ancienne révision, il attend que le serveur
arrête cette session obsolète (contrôle déjà présent), puis prépare
une seule fois la nouvelle révision, avec les mêmes contrôles CAS,
session propriétaire, compatibilité et limites MLT. La position de la
tête est conservée et bornée par le lecteur ; lecture en pause, sans
reprise automatique du son. Annulation possible pendant l'attente.
Un autre lecteur, une session absente, un arrêt non confirmé, une
révision divergente, une erreur HTTP ou un délai de 45 s interrompent
l'automatisme. Aucun renvoi automatique de commande après échec.
Pas d'ouverture automatique si le moniteur n'avait pas été préparé,
si la modification est annulée, si l'écriture n'est pas confirmée,
ou si l'onglet natif est quitté. Les changements externes restent
à relire manuellement. Les proxies et le mixage sont reconstruits
pour la nouvelle révision ; pas de rendu du brouillon ni cache
incrémental. Une modification incompatible avec MLT affiche l'erreur
existante. Recette Windows : préparer un montage compatible, déplacer
ou trimmer un clip, confirmer, attendre la nouvelle révision dans le
moniteur, vérifier image/position, Ctrl+Z et Ctrl+Y avec confirmation,
annuler une modale sans relance, fermer le lecteur puis modifier sans
réouverture automatique. Aucun changement backend ou .NET.

#### 08F.3.5.2 — ergonomie des confirmations de montage

CI 48861809139 réussie, actualisation automatique confirmée par
le propriétaire. Les confirmations répétées gênent le montage.
Déplacement, trim, insertion, ajout de piste/texte, scission,
propriétés appliquées depuis l'inspecteur et bascules de piste
sont enregistrés directement, sans seconde validation. Ctrl+Z,
Ctrl+Y et les boutons d'historique déclenchent directement leur
opération révisionnée. Le retrait d'un clip garde sa modale et
le média source reste conservé. Une opération nouvelle non
classée reste confirmée par défaut. Les autres modules, exports,
publications et opérations sensibles ne sont pas modifiés.
Le port d'écriture existant, le verrou synchrone d'une opération
en vol, CAS, validation, absence de retry, blocage sur conflit
ou issue inconnue, historique serveur et actualisation MLT après
réponse confirmée sont conservés. Pas de sauvegarde par caractère
ni de mise à jour optimiste. L'inspecteur utilise Appliquer les
modifications, sans modale supplémentaire. Recette Windows :
déplacement/trim direct, Ctrl+Z/Ctrl+Y direct, retrait annulé puis
confirmé, vérifier révisions et rendu MLT. La reconstruction MLT
reste non instantanée ; plusieurs éditions pendant une préparation
peuvent nécessiter une nouvelle préparation manuelle du lecteur.

### Lot 08F.3.5.3 — Sélection multiple et opérations groupées

CI 48864402505 réussie. Ctrl/cmd+clic ou Maj+clic ajoute/retire un
clip ; clic dans une zone libre de piste désélectionne. Maximum
100 clips. Cliquer un membre déjà sélectionné conserve le groupe.
Les bords de trim des membres du groupe sont masqués ; inspecteur
et scission individuels exigent une sélection unique. Glissement
horizontal de l'ensemble, même delta sur toutes les pistes, conservation
des écarts, sources et effets. Magnétisme sur tête et bords des clips
non sélectionnés des pistes concernées. Fantôme par clip, refus
global si une collision, une limite ou un verrou est rencontré.
Une seule sauvegarde CAS directe pour le déplacement groupé ;
suppression groupée avec une seule confirmation, sans effacer les
médias. Une révision et un undo pour l'opération entière.
Pas de déplacement vertical groupé, de sélection rectangle ni de
trim collectif dans ce lot. Tests des opérations pures et politique
de confirmation ; recette Windows : sélectionner plusieurs clips
sur une ou plusieurs pistes, glisser, contrôler les écarts,
Ctrl+Z/Ctrl+Y, collision/verrou, suppression annulée puis confirmée.


### Cycle automatique du moniteur natif (08F.3.5.3 bis)

CI sélection multiple 48866130493 : échec sur -0 JS à la borne
gauche, normalisé à 0. Le moniteur natif prépare automatiquement
la révision enregistrée à l'entrée dans la vue, sans clic de
confirmation supplémentaire. Ne lance pas un projet vide/archivé
ou un serveur sans moteur natif. Une session prête/en préparation
de la même révision est adoptée. Sur révision obsolète, attendre
l'arrêt ; sur autre projet, fermer la session propriétaire observée
puis attendre. Ouverture avec expected_revision et contrôles
serveur inchangés. Les révisions intermédiaires annulées ne sont
pas ouvertes si leur commande n'est pas encore partie. Un POST
déjà parti n'est pas annulé : sa réponse est mémorisée pour
libérer la session si la vue a disparu. File unique par frontend,
annulation des attentes au changement de vue/révision, arrêt
non confirmé bloquant, pas de renvoi après échec. Sortie de la
vue native : fermeture best-effort de la seule session connue
par son ID, même si l'ouverture était en cours. La fermeture
brutale du client / réseau ne garantit pas la requête ; les
limites et l'arrêt du serveur existants restent les garde-fous.
Diagnostics repliés avec arrêt manuel, relance et relecture.
Arrêt volontaire suspend l'automatisme jusqu'à relance ou nouvelle
entrée dans la vue. Pas de démarrage automatique du son ni de
lecture. Échecs de préparation affichés ; pas de boucle de retry.
Les proxies/mixages sont toujours reconstruits : pas encore de
cache incrémental. Tests du contrôleur simulé et de la file.
Recette Windows : ouvrir projet compatible sans clic Préparer,
attendre image, éditer plusieurs fois, vérifier dernière révision,
passer à Source puis Natif, quitter/changer de projet, projet vide,
arrêter via diagnostics et vérifier absence de relance. Le test
de cycle réel WebView2/MLT reste manuel.

### Lot 08F.3.5.4 — Glisser-déposer depuis la médiathèque

CI cycle automatique 48870240100 réussie. Les médias déjà importés
sont glissables vers une piste existante. Type MIME interne et jeton
éphémère lié au projet/révision/asset ; aucune URL, chemin, fichier
externe ni donnée étrangère utilisée. Le dépôt recalcule la cible,
la grille, le magnétisme (8 px, Alt désactive) et la compatibilité.
Fantôme par média, rouge si collision, piste verrouillée/incompatible
ou limite. Durée identique au bouton insertion (image 5 s, autres
médias durée source), entrée source 0. Une seule sauvegarde CAS
sans confirmation, sélection du nouveau clip et historique existant.
Le bouton insertion à la tête reste accessible. Pas de création
automatique de piste, import depuis Explorateur, insertion ripple,
écrasement ni dépôt multi-média dans ce lot. Tests calcul/contrat.
Recette Windows : glisser une vidéo sur piste vidéo libre, vérifier
fantôme et magnétisme, Ctrl+Z/Y, refuser collision et piste audio,
annuler hors timeline, tester audio sur piste audio. Vérifier rendu
MLT automatique sur montage compatible ; limites MLT inchangées.


### Lot 08F.3.5.5 — Raccourcis complémentaires

CI glisser-déposer 48874161711 réussie. Ctrl+A sélectionne tous
les clips dans la limite existante de 100 (refus explicite au-delà).
Ctrl+C copie un instantané des clips dans un presse-papiers local
au montage ; Ctrl+V colle à la tête sur les pistes d'origine,
avec identifiants neufs, écarts, effets, sources et durées conservés.
Collage atomique validé par editDoc et CAS, sans modale ; collision,
piste absente/verrouillée et limite refusent tout le groupe.
Ctrl+X ouvre la même confirmation de retrait que Suppr ; le
presse-papiers est remplacé seulement après retrait confirmé.
Ctrl+B scinde un clip sélectionné. Flèches, Début/Fin (dernière
image), +/− zoom et Échap désélectionnent hors geste en cours.
Espace, K et L utilisent les contrôles de lecture existants ;
K pause, L lecture avant à vitesse normale. J / lecture arrière
et vitesses multiples non implémentés. Les champs, dialogues,
contrôles et gestes actifs conservent leurs comportements.
Pas de clipboard système ni collage inter-projets. Les raccourcis
sont visibles dans un panneau replié et les actions copier/couper/
coller/tout sélectionner restent accessibles par bouton.
Tests unitaires de mapping et collage ; recette Windows : copier
plusieurs clips, coller en zone libre, contrôler écarts et effets,
Ctrl+Z/Y, couper puis annuler/valider, Suppr, Ctrl+B, navigation,
zoom, K/L, et Ctrl+Z dans une saisie. Aucune dépendance nouvelle.


### Lot 08F.3.6.1 — Qualification réelle du chemin HTTP / MLT

CI raccourcis 48959577932 réussie. La recette intégrée opt-in
`test_native_monitor_real_qualification` utilise le serveur local de
test, son profil temporaire et les vrais imports, FFprobe, copies
contrôlées, proxies, FFmpeg PCM, MLT et mémoire partagée Windows.
Aucun fournisseur, projet utilisateur, média privé ou serveur externe.
Pas de mock du lecteur. Trois vidéos 720p synthétiques (dont une
avec audio intégré), deux WAV, six clips vidéo visibles sur deux
pistes, pistes audio superposées, piste muette, piste vidéo masquée,
espaces noirs, coupes source et changements de couleur internes.
11,5 secondes, 345 images à 30 i/s, proxy 960x540.
Toutes les images sont vérifiées par leur couleur au centre ; les
positions non séquentielles sont vérifiées également. PCM stéréo
48 kHz : contrôle fréquentiel par canal sur fenêtres de silence,
tonalité seule, mixage, piste masquée/muette. Après save, undo,
redo HTTP : ancienne capacité refusée pour image et audio, arrêt
du lecteur, préparation de la révision suivante, images et PCM
contrôlés, historique intact. Vérification finale arrêt du worker
et aucune opération budgétaire.

Recette UCRT64 depuis la racine du dépôt (fermer Desktop pour ne
pas concurrencer le benchmark) :

    git pull --ff-only origin migration/react-frontend
    PYTHONPATH=tests HQ_REAL_MLT_CHECK=1 python -m unittest discover -s tests/integration -p test_studio_project_local_transport.py -k test_native_monitor_real_qualification -v

Ne pas utiliser -I ici : le module de test partagé test_server est
résolu par PYTHONPATH. Sur un environnement sans moteur réel, la
recette explicitement activée échoue ; en CI ordinaire elle est
ignorée et le test HTTP à worker simulé reste exécuté.
Le rapport MLT_QUALIFICATION contient les latences médianes et
P95 de décodage, IPC, serveur et aller-retour HTTP, préparation
des quatre révisions et débit séquentiel. Le débit mesuré est un
benchmark de requêtes successives, pas le FPS d'affichage.
Aucun seuil matériel arbitraire : l'intégrité est bloquante, les
mesures servent de référence pour les optimisations.
La génération de la source rouge/jaune et le changement à l'image
60 ont été vérifiés avec FFmpeg local ; MLT 7 n'est pas disponible
dans cet environnement de développement. Exécution UCRT64 réelle
à confirmer par le propriétaire. Pas de qualification WebView2,
sortie sonore physique, dérive audio/vidéo réelle, 29,97 i/s,
montage avec images/texte/effets ou superpositions dans ce sous-lot.
Aucun changement du code de production.


### Lot 08F.3.6.2 — Qualification WebView2, lecture et scrubbing

Référence 08F.3.6.1 confirmée sur le poste du propriétaire :
345 images séquentielles, 10 sauts, 36 images de révision,
108 contrôles PCM, quatre révisions, OK en 24,761 s.
Débit HTTP 53,08 i/s ; médiane/P95 MLT 3,462/8,696 ms,
IPC 0,431/0,512, serveur 8,236/13,522, HTTP 16,361/33,679 ms.
Préparations 3815,6 / 3376,9 / 3341,1 / 3503,1 ms.
CI 48960302928 réussie.

La fixture est partagée avec la recette HTTP précédente (inchangée
par défaut). Le nouveau lanceur crée un profil temporaire distinct,
sans .env réel, sans clés fournisseur héritées, ni moteur d'agents.
Il ajoute un motif mobile en haut de chaque vidéo pour juger la
fluidité. FFmpeg local a confirmé la génération de la vidéo
rouge animée, 120 images et 4 s audio/vidéo ; la CI Ubuntu
qualifie la fixture entière avec vrais FFmpeg/FFprobe.
Le lanceur réutilise le shell WebView2, la session propriétaire et
le nettoyage serveur. Ne pas utiliser le profil temporaire pour
un travail à conserver. Fermer normalement la fenêtre pour
nettoyer le profil. Ne pas lancer le Desktop habituel en parallèle.

PowerShell : pnpm run build dans frontend après git pull.
UCRT64 depuis la racine :

    python -I outils/parcours/studio_desktop_qualification.py --port 18766

Ouvrir Studio > Qualification MLT 30 images. Attendre la première
image et le PCM. Première image, Play jusqu'à la fin. Ouvrir
« Mesures de qualification WebView2 », sélectionner et copier
le JSON (Ctrl+A/C dans la zone). Garder ce premier rapport.
Faire dix allers-retours sur la tête, relâcher et attendre l'image
finale entre chaque geste ; recopier le JSON. Vérifier les tonalités,
la fin de lecture, pause/reprise et les transitions noir/couleur.
Déplacer de cinq images le premier clip (sans chevauchement),
vérifier reconstruction, Ctrl+Z puis Ctrl+Y, et refaire une lecture.
Le rapport est local et réinitialisé au démontage de la session ;
copier avant de modifier le montage. Aucun identifiant, chemin ni
donnée média dans le JSON. Mesures bornées (20 000 images par
lecture, 200 fins de scrub), agrégées à la fin de la lecture.
Le compteur de sauts ne compte plus l'image initiale si déjà
affichée. Mesures : appels canvas, pas présentation écran réelle ;
horloge Web Audio de rendu, pas retard acoustique physique.
Scrub : temps entre prise en compte du relâchement dans React et
peinture de la cible finale ; 0 si déjà affichée, gestes annulés
non comptés. Comparer les appels canvas au budget de 33,33 ms.
CPU/mémoire : relever dans le Gestionnaire des tâches Windows
au repos (moteur prêt), en lecture, puis après fermeture (Python,
CommandHQ.DesktopProbe, WebView2, FFmpeg/MLT). Relevés indicatifs,
pas de télémétrie système ni mesure de synchronisation physique.
Le rapport technique et la recette manuelle ne qualifient pas
encore les effets, textes, superpositions, 29,97 i/s ni le rendu
de sortie physique ; aucune affirmation de parité complète.


### Lot 08F.3.6.3 — Recette scriptée de scrubbing WebView2

Lecture 08F.3.6.2 confirmée sur le poste du propriétaire :
345 images dont la première déjà peinte, 344 nouvelles, zéro saut,
29,8 appels canvas/s, 11 557 ms, PCM 552 000 échantillons par canal.
Médiane/P95/max HTTP 21,05/30,7/40,3 ms ; canvas 1,3/1,8/2,5 ms ;
requête+canvas 22,4/32/41,7 ms. Retard horloge audio 0 à 1 image.
CI 48961694076 réussie. Scrub manuel non mesuré (null), sortie
physique audio/vidéo non qualifiée.

Dans « Mesures de qualification WebView2 », bouton Mesurer 10
scrubs (montage >=30 images, lecteur en pause, cible déjà peinte).
Dix trajectoires bornées, sept positions intermédiaires à 20 ms,
inversion pendant chaque geste, relâchement à cible exacte.
Utilise les setters de tête/scrubbing, NativeClock, le pump HTTP
et le canvas existants. Aucun appel direct au moteur supplémentaire,
aucun événement souris synthétique, aucune modification persistée.
Le résultat scripted_scrub sépare les mesures scriptées du
scrub_release manuel, compte les cibles finales confirmées et
les appels canvas intermédiaires. Latence observée par polling
10 ms après demande de relâchement (inclut React et délai
d'observation ; pas une mesure de présentation physique).
Délai cible 2 s, délai global 30 s, arrêt sans retry sur erreur.
Interaction souris/clavier, perte de focus, masquage, démontage
ou bouton Interrompre annulent le test. La tête reste à la dernière
position demandée. Pas de lecture sonore automatique.
Tests unitaires de trajectoire, succès, timeout, annulation et panne.
Recette Windows : rebuild React, lanceur qualification port 18766,
lecture en pause, ouvrir diagnostics, Mesurer 10 scrubs, attendre
le résultat, copier le JSON. Vérifier visuellement les mouvements.
Objectif P95 <=100 ms ; la recette manuelle reste complémentaire.
La qualification physique, les cadences fractionnaires et le rendu
avec effets/superpositions restent ouverts. Aucun changement backend.


#### Correctif shell Desktop après incident au lancement du scrub scripté

CI 48974188801 réussie. Sur le poste du propriétaire, le bouton
Mesurer 10 scrubs a été suivi du retour au login avec message
générique Processus WebView2 interrompu. La nature précise de
l'événement n'a pas été capturée par l'ancien shell. Le gestionnaire
traitait tous les ProcessFailed comme fatals, alors que Microsoft
documente la récupération automatique de GpuProcessExited et
UtilityProcessExited :
https://learn.microsoft.com/fr-fr/microsoft-edge/webview2/concepts/process-related-events
Ces deux types (hors ProfileDeleted/Unresponsive) ne ferment plus
la session locale ; le runtime gère leur recréation. Tout autre
type reste bloquant, sans reload ni rejeu automatique. Menu
Application > Dernier incident WebView2 : compteur, type, raison,
code de sortie, décision ; aucun lien, cookie, chemin ou description
libre. L'écran d'échec fatal affiche les mêmes informations.
Une interruption fatale pendant le bootstrap ne réactive pas la
session après les await. Tests de classification dans --self-test.
Ne pas conclure que l'incident observé était GPU : la capture ne
l'établit pas. Recompiler le shell .NET Release, relancer le profil
de qualification et refaire Mesurer 10 scrubs. Si incident, relever
le diagnostic exact avant fermeture. Pas de changement du pump MLT,
des permissions, du cloisonnement réseau ni du test de scrubbing.


### Lot 08F.4.1 — Espace de montage redimensionnable

Scrubbing 08F.3.6.3 confirmé : 10/10 cibles, 28 images
intermédiaires, médiane 55,4 ms, P95/max 66,5 ms, durée 2517 ms.
Correctif shell WebView2 CI 48975514709 réussie. Type exact
de l'incident initial non fourni. Qualification limitée au
montage vidéo sans superposition ni effets natifs, 30 i/s ;
pas de mesure physique de synchronisation.

Le conteneur StudioWorkspace conserve les composants existants
(médiathèque, moniteur, inspecteur, timeline) et leur cycle
de vie pendant le redimensionnement. Deux séparateurs
horizontaux en déplacement (largeurs 18/22/26/30 %, CSS
bornées 150–320 px), un séparateur vertical en déplacement
(hauteur 280–640 px par 40 px). Contrôles accessibles par
flèches/Home/End, réinitialisation. Scroll interne indépendant
des trois panneaux sur largeur disponible >=760 px ; en dessous,
empilement sans séparateurs. CSS statique et container query,
aucun style inline ou changement de CSP. Dimensions conservées
pendant la session du projet, pas encore persistées au redémarrage.
Réorganisation : médias avec icônes et durées, recherche/état vide,
barre d'outils avec icônes shadcn/Lucide et labels, texte et réglages
de piste repliables sous la timeline, Studio Qt en outils historiques.
Actions et confirmations existantes conservées ; arrangement/export
restent sous l'espace de montage. Feedback d'écriture près du titre.
Aucun changement MLT, API, .NET, dépendance ou pnpm-lock.
Tests calculs bornés. Recette Windows : agrandir/réduire les
panneaux à la souris, au clavier, réinitialiser, réduire la fenêtre
et la sidebar ; vérifier lecture continue sans réouverture,
drag/drop média, trim, inspecteur, raccourcis, réglages et export.
Pas encore de docking libre, d'onglets personnalisables, ni de
persistance globale de la disposition ; qualification visuelle
Windows nécessaire.
