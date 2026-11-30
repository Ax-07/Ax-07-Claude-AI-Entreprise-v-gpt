# Studio Arrangement — phase B

Base 4c1aae3, branche indépendante. Le moteur éditorial historique reste intact. Le nouveau module est propriétaire uniquement, sans accès agent ni fournisseur IA. SQLite dédié (data/studio-arrangement/projects.sqlite3), migrations versionnées par user_version, transactions BEGIN IMMEDIATE et synchronous FULL. Les médias sont copiés en flux, identifiés par SHA-256, sans modification de l'original. L'adaptateur historique vérifie statut et empreinte ; une copie immuable est nécessaire car la capture historique peut être remplacée. Aucun chemin fourni par HTTP n'est utilisé pour ouvrir un fichier.

Le modèle v1 utilise 240 000 ticks/s, cadences rationnelles, IDs opaques, dimensions paires, pistes et clips bornés. Chaque sauvegarde validée crée une révision ; undo/redo écrivent de nouvelles révisions sans effacer le passé. Une sauvegarde identique est sans effet. Le numéro attendu empêche les écrasements concurrents. La restauration historique est une nouvelle édition.

Interface autonome HTML/CSS/JS accessible depuis le studio existant ; elle permet de gérer les projets et d'associer des médias, pas encore de monter les clips visuellement. La sauvegarde automatique du nom intervient après 450 ms ; une requête non acquittée n'est pas garantie durable. Les changements non enregistrés déclenchent un avertissement de navigation. Un rechargement récupère la dernière révision validée.

## Intégration socle
Raccordements : server.py (délégation après authentification et CSRF), index_source.html et sa sortie générée (lien), smoke_browser.py (recette). Aucun changement aux tables métier, auth, agents, budgets, orchestration ou sauvegardes globales. La base dédiée n'est PAS incluse dans les sauvegardes globales existantes. Avant usage réel : intégrer le verrou partagé, la sauvegarde cohérente des fichiers et de SQLite, la restauration et les permissions du socle P0. En attendant, sauvegarder le répertoire complet uniquement application et processus arrêtés ; restauration manuelle dans un nouvel environnement de test, sans écraser les données. Pas de promesse de récupération après panne disque.

## Sécurité / limites
Import 256 Mio par fichier, quota catalogué 4 Gio, format imposé, protocole file uniquement, FFprobe avec timeout et limite d'allocation individuelle. Ce n'est pas un sandbox OS : isolation système et limites cumulées des imports simultanés à renforcer avant production. Le dossier local est présumé privé au compte propriétaire ; les contrôles de liens ne protègent pas contre un attaquant local capable de modifier simultanément les dossiers. Les fichiers publiés avant un commit interrompu sont adoptés si la même empreinte est réimportée ; les stagings laissés par un kill ne sont pas supprimés automatiquement. Aucun nettoyage destructif. Pas de données réelles avant consolidation. Les licences des médias et codecs seront traitées avant distribution.

## Suite
Import/export portable de projet, métadonnées de licence, recherche, streaming authentifié, récupération des stagings et intégration sauvegarde complète ; puis timeline, rendu et arrangement GPT. Aucun appel payant ni téléchargement de modèle.
