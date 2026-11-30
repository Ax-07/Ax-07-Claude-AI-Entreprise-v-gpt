# Studio Arrangement — phase B

Base 4c1aae3, branche indépendante. Le moteur éditorial historique reste intact. Le nouveau module est propriétaire uniquement, sans accès agent ni fournisseur IA. SQLite dédié (data/studio-arrangement/projects.sqlite3), migrations versionnées par user_version (v2 : licences), transactions BEGIN IMMEDIATE et synchronous FULL. Les médias sont copiés en flux, identifiés par SHA-256, sans modification de l'original. L'adaptateur historique vérifie statut et empreinte ; une copie immuable est nécessaire car la capture historique peut être remplacée. Aucun chemin fourni par HTTP n'est utilisé pour ouvrir un fichier.

Le modèle v1 utilise 240 000 ticks/s, cadences rationnelles, IDs opaques, dimensions paires, pistes et clips bornés. Chaque sauvegarde validée crée une révision ; undo/redo écrivent de nouvelles révisions sans effacer le passé. Une sauvegarde identique est sans effet. Le numéro attendu empêche les écrasements concurrents. La restauration historique est une nouvelle édition.

Interface autonome HTML/CSS/JS accessible depuis le studio existant ; elle permet de gérer les projets, d'associer des médias et d'éditer les déclarations de licence ; elle ouvre désormais l'éditeur C1 pour monter les clips visuellement. La sauvegarde automatique du nom intervient après 450 ms ; une requête non acquittée n'est pas garantie durable. Les changements non enregistrés déclenchent un avertissement de navigation. Un rechargement récupère la dernière révision validée.

## Archives et sauvegarde
Archive ZIP v1 sans compression : manifeste JSON et empreinte du manifeste, blobs adressés par SHA-256. Import de projet = nouvelle identité et révision 1, références de clips remappées, déduplication locale, licences existantes préservées en cas de conflit. Sauvegarde complète logique = tous les projets et révisions, curseurs undo/redo, médias catalogués même non associés et licences. Pas de secrets, ni données du socle, ni temporaires ou orphelins non catalogués. Restauration dans un nouveau data_dir exclusivement, avec validation du manifeste, de l'historique, des empreintes et des métadonnées FFprobe. Aucun remplacement de fichier actif. Une destination partielle après échec doit être conservée pour diagnostic et ne pas être utilisée. Les empreintes détectent la corruption, ne constituent pas une signature ni une preuve de provenance.

## Intégration socle
Raccordements : server.py (délégation après authentification et CSRF), index_source.html et sa sortie générée (lien dans les onglets), smoke_browser.py (recette). Aucun changement aux tables métier, auth, agents, budgets, orchestration ou sauvegardes globales. La base dédiée n'est PAS incluse dans les sauvegardes globales existantes ; le nouveau mécanisme local est indépendant. Avant usage réel : coordonner le verrou partagé, les sauvegardes planifiées, la restauration et les permissions du socle P0. Voir GUIDE_UTILISATEUR.md pour les commandes. Aucune promesse de récupération après panne disque sans copie externe.

## Sécurité / limites
Import 256 Mio par fichier, quota catalogué 4 Gio ; quota physique 4 Gio + 256 Mio sur assets/staging/quarantine, compté avant écriture. Verrou SQLite exclusif indépendant pour les imports, exports, sauvegardes et récupération ; refus immédiat d'une opération concurrente. Les temporaires abandonnés identifiés sont déplacés en quarantaine, jamais supprimés automatiquement. Les blobs publiés avant une transaction échouée restent orphelins et comptés ; ils sont adoptables à la réimportation de la même empreinte et extension. Les données validées ne sont jamais supprimées.

FFprobe : format imposé, protocole file uniquement, références externes MOV désactivées, timeout 20 s et limite d'allocation individuelle. Ce n'est pas un sandbox OS : isolation système, limite mémoire totale et protection contre une attaque locale simultanée restent à renforcer. Les répertoires sont présumés privés au compte propriétaire. Les archives refusent entrées inattendues, doublons, liens, compression et tailles incohérentes ; pas d'extraction de chemins. Limites de format : 5 000 médias, 10 000 révisions, manifeste 64 Mio, 4 Gio de médias. Sauvegarde sur disque externe recommandée. La déclaration de licence n'est pas une vérification juridique.

## Suite
Recherche/tags, streaming authentifié, prévisualisation et import/export par interface graphique à ajouter ; intégration sauvegarde automatique globale ; puis prévisualisation réelle, rendu et arrangement GPT. Aucun appel payant ni téléchargement de modèle. Données fictives jusqu'à consolidation.

## Phase C1
Voir PHASE_C.md : éditeur autonome, même schéma et API, commandes client sur copie et validation serveur. Aucune génération ni lecture réelle.


## Phase D1
Voir PHASE_D.md. stream.py est appelé depuis l'API studio après les contrôles communs ; preview.js synchronise les lecteurs natifs avec la tête de lecture. Pas de modification du serveur commun, de table ni de dépendance de production. Lecture bornée, pas de transcodage ni de rendu.


## Phase E1
Voir PHASE_E.md. Nouveau sous-package render isolé, file SQLite dédiée et worker CLI explicite. Aucun changement de tables communes, agents, orchestration, autorisations ou sauvegardes globales. La sauvegarde B n'inclut pas les exports E1. Sources copiées/vérifiées, résultat publié sans écrasement seulement après validation FFprobe. Le socle P0 et le durcissement OS restent des conditions de production.

## Phase F1
Voir PHASE_F.md. Documents v1/v2, pas de réécriture de l'historique ni de migration SQLite. Effets audio/visuels et textes littéraux, inspecteur adapté au type, rendu FFmpeg avec fichiers internes et police locale. Preview simplifiée et rendu font l'objet de recettes distinctes. Pas de modification des protections E1 ni du socle.

## Phase G1
Sous-package templates et catalogue dans l'écran projets. Deux tables additives dans la base studio dédiée, versions immuables et contrôle CAS, création de projets dans une transaction atomique après vérification des médias/droits. Pas de changement du format projet, de tables communes ou de socle. Le catalogue n'est pas inclus dans les ZIP B ; voir PHASE_G.md.

## G2 — sauvegardes et portabilité
Le ZIP de sauvegarde inclut désormais le catalogue lorsqu'il existe (manifeste v2), avec capture transactionnelle des projets et versions. Import portable de toutes les versions d'un template via CLI, remappage et droits locaux préservés. Les anciennes archives v1 restent lisibles ; file/résultats E1 non inclus. Voir PHASE_G.md (G2 remplace la limitation G1).

## H1
Sous-package arrangement, fournisseur simulé local, plan fermé, snapshots et états persistants, digest, application CAS et consommation atomiques avec les révisions existantes. Interface dans montage.html. Aucun fournisseur réseau, aucune modification du socle ; audit H hors ZIP B/G2 (autorisations non restaurées). Voir PHASE_H.md.

## H2
Analyse échantillonnée FFmpeg sous verrou interprocessus dans workspace privé, opérations move/split bornées sur clips non verrouillés, deux lecteurs de snapshots sans mutation. Audit v3 dans le ZIP B/G2, restauration des traces dans une table inerte séparée. Aucune autorisation restaurée ; anciens ZIP lus. Voir PHASE_H.md.

### Consolidation H2
Le propriétaire peut remplacer une proposition H2 par une nouvelle via revise ; rejet de l'ancienne et insertion pending atomiques, sans appel fournisseur ni mutation du projet. Les liens de remplacement sont dans le payload actif, pas dans l'audit résumé. CI exige FFmpeg/FFprobe exécutables et aucune recette réelle ignorée. Voir PHASE_H.md pour limites et preuves.

## I1 — intégration de recette
Port explicite integration.py, contrats opaques versionnés, relecture informative par ModuleRegistry/ModuleServices P2, références média via medias.get_approved, barrière P0 et export Studio seul. Pas d'activation, de route, de transfert de média ou de moteur financier parallèle. Recette isolée sur socle épinglé 606904f ; sauvegarde globale refusée par le socle en présence du store Studio. Voir PHASE_I.md.

## I2
cooperation.access : barrière P0 existante en composition consolidée, verrous natifs conservés, accès API/CLI/transactions/import/stream/rendu/arrangement/templates couverts. Provenance et versions de licence locales des médias transférés via tables additives, empreinte et version H, ZIP Studio v4 si provenance. Recette multibase du payload Studio dans le store de fixture P2 séparé, aucun contournement du veto global des vrais stores. Voir PHASE_I.md.

## Intégration — restrictions mission, droits et coordination native
Liaison mission dans KV commun, aucune ACL parallèle ; réconciliation explicite source et historique restrictif v4 ; versions de droits E1 au snapshot et à la publication. native_policy inspecte les résultats terminaux sous P0 exclusif. Candidat 6e50a0a non adopté : collision P0 exclusif/partagé et erreurs Cloud Windows. Contrat de capture/restauration reste au coordinateur socle. Composition HTTP/CLI testée dans copie éphémère avec ancres contrôlées, aucun patch production. Voir PHASE_I.md.

### Composition native candidate
33071c8 ne réouvre plus le Store vivant sous P0 exclusif. Le coordinateur fige les bases et valide E1, puis construit l'archive Studio sur une copie à barrière indépendante. Le journal global et la restauration sans écrasement restent exclusivement sous contrôle du socle. Le nouveau parcours de qualification est isolé et ne modifie aucun fichier du checkout du socle.

### Ordre des verrous et qualification multibase
P0 partagé, réservation commune SQLite, puis transaction Studio pour décision locale H/E1. La réservation commune n'est jamais conservée pendant FFmpeg ; nouveau contrôle sous réservation avant publication. Le coordinateur P0 exclusif est seul propriétaire du bundle/journal/restauration ; la recette reprend les neuf tests du socle 7e714b4 en copie jetable avec les namespaces courants épinglés, aucun changement de validateur. Le KV commun porte les restrictions mission/commande/média ; l'archive portable ne leur confère aucun droit.

### Frontière Creative
Les preuves historiques MP4/PNG/WAV sont inspectées par le véritable contrat Cloud groupé, sous P0 et réservation commune, sans importer d'octets ni conférer de droit. Le coordinateur doit prendre en charge la nouvelle famille de provenance avant toute persistance. Contrat socle_image inchangé ; les validateurs v4 refusent une réactivation historique après révocation et une première attache ne peut hériter de droits locaux par déduplication.
