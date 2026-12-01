# Guide utilisateur — phase B

Ouvrir Command HQ via son lien local authentifié, puis Studio vidéo → Ouvrir les projets de montage. Créer un projet et choisir 16:9, 9:16 ou 1:1. Le nom est sauvegardé automatiquement après 450 ms ; vérifier le statut « Enregistré ». Les autres actions enregistrent immédiatement. L'historique permet de restaurer une révision. Archiver n'efface rien.

Importer un média local dans la médiathèque (256 Mio maximum) et l'associer au projet. Les originaux restent intacts. Cliquer sur Modifier la licence : statut déclaré, titulaire, référence, notes ; ne pas y saisir de secrets. Une licence inconnue ne signifie pas une autorisation d'exploitation. Les licences sont des métadonnées courantes du média, pas des révisions du montage.

## Portabilité et sauvegarde locale

Depuis la racine du dépôt, avec Python 3.10+ et FFprobe installé sur le PATH (ou option --ffprobe avant la sous-commande). Les chemins suivants sont des exemples relatifs, à adapter. Le répertoire data doit exister pour les opérations normales.

    python -m ai_studio.studio --data-dir data list
    python -m ai_studio.studio --data-dir data export ID_PROJET projet.zip
    python -m ai_studio.studio --data-dir data import projet.zip
    python -m ai_studio.studio --data-dir data backup sauvegarde-studio.zip
    python -m ai_studio.studio --data-dir data restore sauvegarde-studio.zip data-restauree
    python -m ai_studio.studio --data-dir data recover

L'export portable transporte le montage courant et les médias associés ; l'import crée un nouveau projet. Les conflits de licences sont signalés par ID, sans écraser les déclarations locales. La sauvegarde complète transporte l'ensemble des données validées du studio et l'historique, mais pas le reste de Command HQ. Les archives ne sont pas chiffrées. Stocker une copie en lieu sûr, tester la restauration et ne pas partager de médias confidentiels.

La destination de sauvegarde ne doit pas exister ; une archive interrompue peut rester sur le disque et doit être considérée comme invalide tant qu'une restauration de test ne réussit pas. La restauration crée un nouveau répertoire, jamais dans les données actives. Pour examiner le contenu restauré, utiliser list avec --data-dir data-restauree. Une intégration à une installation complète doit être coordonnée avec le socle ; ne pas remplacer le dossier de production. Si FFprobe retourne des métadonnées différentes (versions/codecs), la restauration est refusée : utiliser un environnement compatible. La commande recover déplace les temporaires connus en quarantaine, sans effacer leur contenu. Si une opération concurrente est active, réessayer après sa fin.

L'interface d'archives graphique, la timeline et le rendu sont hors de ce lot. Ne pas lancer le moteur d'agents pendant les essais.
