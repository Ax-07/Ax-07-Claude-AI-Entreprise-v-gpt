# Validation phase B

python -m unittest discover -s tests -p "test_studio*.py" -v
python -m unittest discover -s tests -v
python outils/tableau/build.py
python -m outils.tableau.smoke_browser

Les tests de projet couvrent historique, duplication, conflit concurrent, révision invalide, arrêt de processus avant commit, version inconnue, reprise simulée d'un import, chemins et limites. Les tests FFprobe réels utilisent un WAV créé par la bibliothèque standard et un MP4 créé par FFmpeg CPU ; ils ne constituent pas un rendu de timeline. Les tests API utilisent le serveur local et les protections communes. Le parcours Chromium couvre création, sauvegarde automatique, annulation/rétablissement et réouverture. Aucun appel IA payant. Aucun essai GPU. Vérifier les sept jobs de CI avant validation ; distinguer les éventuels tests ignorés.
