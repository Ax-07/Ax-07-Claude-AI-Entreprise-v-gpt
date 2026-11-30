# Validation phase B

python -m unittest discover -s tests -p "test_studio*.py" -v
python -m unittest discover -s tests -v
python outils/tableau/build.py
python -m outils.tableau.smoke_browser

Les tests de projet couvrent historique, duplication, conflit concurrent, révision invalide, arrêt de processus avant commit, version inconnue, reprise simulée d'un import, chemins et limites. Les tests FFprobe réels utilisent un WAV créé par la bibliothèque standard et un MP4 créé par FFmpeg CPU ; ils ne constituent pas un rendu de timeline. Les tests API utilisent le serveur local et les protections communes. Le parcours Chromium couvre création, sauvegarde automatique, annulation/rétablissement et réouverture. Aucun appel IA payant. Aucun essai GPU. Vérifier les sept jobs de CI avant validation ; distinguer les éventuels tests ignorés.

## Lot B complémentaire
test_studio_archive.py : round-trip portable, remappage, déduplication, restauration complète avec historique et médias non associés, conflit de licence, archive altérée ou traversante, entrée ZIP double/compressée, historique invalide, verrou concurrent, quarantaine, quota physique, migration v1→v2. Une recette supplémentaire utilise un WAV réel et FFprobe pour sauvegarde/restauration ; les autres tests d'archives simulent l'analyse de médias. Test API : licence avec contrôle optimiste et session. Aucun GPU ni API métier.
La CI s'exécute aussi sur push integration-studio-arrangement, même si la PR n'est pas fusionnable. Aucun test ignoré ne doit être compté comme réussi. Le résultat exact du dernier SHA doit être contrôlé avant recette.
