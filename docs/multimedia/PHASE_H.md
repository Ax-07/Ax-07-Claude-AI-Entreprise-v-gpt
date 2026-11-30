# Phase H — intégration Studio (ouverte)

## Prérequis
G clôturée logiciellement : 46459057868 / 2943f47 et 46461405333 / acd6310,
18/18 jobs, 18 journaux, 458 tests Python par environnement et 34 contrats
R05 par OS sur chacune des deux CI, aucun skip média. Chromium PNG/WAV/JSON/R05
positif. Aucun transport ou coût réel.

## Contrat source Creative v1
Port Python hôte uniquement : studio_source.verified_media_reference(repo,id)
et revalidate_reference(repo,ref). Référence fermée creative_verified_media,
identité du job et révision, hash de requête canonique, version catalogue,
tentative et token natifs, MIME MP4/PNG/WAV, taille, dimensions, durée,
empreinte SHA-256, simulated=true et rights_granted=false. Le document
n'est ni une autorisation, ni un jeton de transfert ni une licence.
Aucune exposition HTTP/agent, aucun chemin, prompt, secret ni octet retourné.
Le port utilise le Repository existant et son verrou d'opération/P0, lecture
SQLite sans migration, statut succeeded et approbation existante, tentative
verified unique et historique de tentatives antérieures failed, contrôle
structure/empreintes via les véritables vérificateurs Cloud. Aucun téléchargement,
rejeu, réécriture, réparation, attribution de droits ou nouvelle comptabilité.
Refus des références périmées, données divergentes, sources non vérifiées et
transcriptions JSON (documents textuels, pas un média Studio). Runway simulé
reste volontairement hors de ce premier contrat, faute de raccordement exact
des droits mission/R05. Ce port ne constitue pas un transfert Studio.
Les accès non coopératifs OS ne sont pas garantis.

## Contrats interbranches relus (lecture seule)
- Studio 655089aabcc4f0f0a8e3d9f7fae63df9ecc30682 : integration.transfer_media,
  provenance.validate_source/attach, import_locked, mission.bind_owner et
  reconcile_source. Le validateur natif n'accepte que socle_image v2,
  entier id et média image ; Cloud possède des identifiants opaques distincts.
  Impossible de transmettre honnêtement un MP4/PNG/WAV Cloud ou de conserver sa
  provenance native sans élargissement explicite du contrat Studio. Ne pas
  convertir en socle_image, appeler import_locked seul, insérer une provenance
  manuellement, attribuer une licence unknown artificielle ou copier un moteur.
- Socle 33071c88723bbf74e497294cd0e415df823ea5ba : module_native_backup
  délègue à backup_bridge._validate_cloud et _finance_state, exclut les fichiers
  de mutex Cloud de l'inventaire sous verrou, maintient P0 exclusif et témoin,
  journal v2, restauration de stores manquants seulement. Validation candidate
  CI 46463695914 non acquise au relevé ; ne pas promouvoir le pin R05 éprouvé.
  Le socle contrôle encore les sources Studio via la table medias : le
  contrat commun doit reconnaître explicitement une provenance Creative.
  Les recettes candidates incluent un vrai JSON de transcription et un reçu R05.
- Automation f51433c99926d530b975ccfdb6efc04546571dfc : contrat natif V10 en
  attente de qualification coordonnée, pas de nouveau moteur de restauration.

## Recettes de ce lot
Six tests Python : vrais MP4/PNG/WAV, références exactes et relecture après
réouverture, refus champs supplémentaires/versions/rejeu divergent, refus
données non vérifiées et JSON, corruption et disparition sans réparation,
mutex interprocessus et os._exit. Une recette supplémentaire sur le socle
R05 épinglé : barrière P0, sauvegarde Cloud existante, refus d'écrasement,
restauration du store fictif manquant, même référence et reçu R05 conservé.
Attendus : 464 tests par environnement, 35 contrats R05 par OS, Chromium
existant et garde FFmpeg/FFprobe inchangés. Nouvelle CI obligatoire.
Aucune exécution complète locale : accès DNS GitHub indisponible.

## Critères H encore ouverts
Port natif Studio de provenance Creative, permissions par mission et
révocations versionnées vérifiées aux deux extrémités, transfert réel
idempotent sous verrous communs, importation et licence via services existants,
coordination des vrais stores par le socle P2 qualifié et recette Chromium
intégrée. Ne pas exposer de transfert ou de droits avant ces preuves ; aucune
phase intermédiaire artificielle. Pas de fusion, migration réelle,
activation fournisseur ou appel payant.
