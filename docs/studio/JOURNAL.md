# Journal

2026-11-30 — phase B initiale : modèle v1, stockage dédié, historique, import local, API propriétaire et écran de gestion. La branche est isolée du socle P0 et de ComfyUI. Sauvegarde automatique = révisions SQLite ; sauvegarde globale et import/export portable restent à réaliser. Aucun modèle, service payant, fusion ou suppression de données existantes.

2026-11-30 — lot complémentaire : CI indépendante sur push studio, migration licences v2, verrou d'import, quarantaine non destructive et quota physique, archives portables et sauvegarde logique complète avec restauration dans un nouveau dossier. Le chevauchement avec V2 sur la ligne modal("Studio vidéo", ...) a été supprimé en déplaçant notre lien vers les onglets ; aucune fusion. Reste à vérifier la CI, les conflits effectifs, les conditions matérielles et l'intégration P0. Les sauvegardes globales et la planification ne sont pas modifiées.
