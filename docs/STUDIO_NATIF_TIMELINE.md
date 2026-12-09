# Studio natif — Lot 04A : contrat d'édition et timeline locale

Le lot 03 est qualifié sur sa fixture. Le POC multipiste reste intact. Cette tranche 04A est indépendante : aucune lecture MLT, aucun média réel, aucune sauvegarde, aucun appel serveur. La fenêtre indique explicitement l'absence de moniteur. Ne pas interpréter ce lot comme une intégration complète.

Le modèle réutilise ai_studio/studio/models.py (validate et new_document), 240 000 ticks/s, identifiants 32 hex, champs start/source_in/duration, pistes et flags canoniques. Le prototype accepte uniquement v1, vidéo/audio, 30 i/s, horizon 12 s. Aucun support v2/texte/images/effets à ce stade. Les règles supplémentaires d'édition (non-chevauchement, alignement image, verrouillage, archivage) sont cohérentes avec la timeline React pour ce sous-ensemble. Les opérations sont atomiques : copie, validation, commit. Historique 40 snapshots, undo/redo et identité locale de cache monotone, y compris après undo. Cette identité n'est pas la révision CAS du serveur et doit être couplée à l'identité de projet lors du raccordement MLT.

Recette UCRT64, depuis la racine :

    git pull --ff-only origin migration/react-frontend && python -I outils/parcours/studio_native_timeline.py --smoke
    python -I outils/parcours/studio_native_timeline.py

Le smoke charge QML et appelle déplacement, undo et redo via le bridge. Il ne simule pas les gestes souris. Recette manuelle : Ctrl+clic sélection multiple, glisser horizontalement (commit au relâchement), trim via bords, cliquer la règle pour placer la tête et scinder, supprimer, changer de piste avec la flèche de la piste cible (un clip, compatibilité requise), zoom/scroll, undo/redo. Un clip ne peut ni dépasser le média ni chevaucher un autre clip de sa piste. Le magnétisme rapproche le début du groupe ou le bord édité des autres bords et de la tête à trois images maximum ; pas de snapping du bord droit d'un groupe en déplacement. Les déplacements et trims sont appliqués au relâchement, sans aperçu de fantôme durant le drag. Les tests sans Qt couvrent modèle, opérations atomiques et identité locale.

04B à faire : adaptateur des snapshots au graphe MLT, reconstruction hors thread GUI, mixage recalculé, cache (identité de projet/révision/position/qualité), invalidation des résultats obsolètes et qualification de la lecture après édition. Pas de modification du backend ni de main. La persistance réelle exigera CAS, autorisations, provenance et contrôles de média. 
