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

## Qualification du contrat source et intégration native P2
CI 46467410343 / 05ecf7c : 9/9, neuf journaux, 464 tests par environnement
(2784), 35 contrats R05 par OS (70), six nouveaux tests H sur six suites (36),
aucun skip média, FFmpeg/FFprobe réels, Chromium H.264/PNG/WAV/JSON/R05
positif, artefact 15400393906. Pas de régression G ni de correction métier
démontrée. Contrat source v1 validé sur son périmètre.

CI socle 46463695914 / 33071c8 : 7/7, sept journaux, 530 tests + sept
recettes natives par environnement (3180 + 42), aucun skip, Chromium
15399053831. Correction mutex Windows et vrai bundle P2 qualifiés sur
les sources épinglées. Nouveau candidat 7e714b45 (CI 46468569586 en cours au
relevé) et Studio 812958f consultés en lecture seule : provenance encore
socle_image v2, _studio_sources du socle encore lié à medias ; Automation
f51433c inchangée. Ne pas promouvoir le candidat avant qualification.

Port hôte d'inspection verify_native_bundle_reference : vérification réelle
du bundle P2 et de son digest indépendant par module_native_backup.verify,
lecture immutable du store Cloud de l'archive après contrôle des sidecars,
mêmes vérificateurs natifs MP4/PNG/WAV et référence exacte, recontrôle complet
du bundle. Barrière P0 partagée ; aucun Repository instancié dans l'archive,
pas de mutation de l'archive, pas de restauration ni droit accordé. Pas de
fallback historique. Le socle reste seul propriétaire du journal et du
mécanisme de capture/restauration.

Quatre recettes supplémentaires sur le socle qualifié 33071c8 et ses pins
Studio 9bd4280, Automation 682c509, CRM eac4156, avec Cloud courant monté
uniquement dans le processus de recette. Stores natifs réels, les trois
formats Creative, provenance/versions Studio indépendantes et mission liée,
workflow Automation désactivé, reçu R05 terminal. Vérification du bundle
sans modification, refus digest/référence divergents, refus natif du
transfert même si projet lié à une mission, crash interprocessus avant
publication Cloud, blocage P0, récupération et restauration des trois stores
sans remplacement de la base commune, altération archive refusée. Aucun
patch des checkouts ni contournement de validateurs. 464 tests principaux,
35 contrats R05 et quatre recettes natives H par OS attendus ; les anciennes
recettes Chromium sont maintenues. La nouvelle CI doit qualifier ce lot.
H reste ouverte : aucune importation Creative native, ACL média et licence
source non disponibles, Chromium global de transfert impossible à ce stade.

## Recettes H validées sur 33071c8 et qualification du socle P2 final
46469600897 / b28efb4 : les deux jobs contractuels réussissent 35 R05 et
quatre natives H par OS, huit recettes H au total, sans skip, FFmpeg/FFprobe
réels. Inspection immutable, trois formats, reçus, droits Studio historiques,
veto natif et arrêt brutal des trois stores validés. Chromium 142027567001
échoue sur l'assertion de décodage PNG 512x512 (timeout 30 s, ligne 193),
après H.264 réussi ; WAV/JSON/R05 Chromium non atteints. Cause exacte
non établie, aucun défaut du moteur démontré. Instrumenter la réponse HTTP
image réellement reçue par Chromium (statut, MIME, octets), conserver
l'assertion de dimensions, GET indépendant et capture d'échec. Pas de retry
automatique, pas de skip, pas de modification du moteur média.
Au relevé avant publication : 7/9 jobs success, un failure, un Windows
3.10 encore en cours ; cinq suites 464/464 sans skip. Journal restant
à récupérer à la fin de la CI ; relance ciblée du seul job en échec
si disponible et pertinente, aucun résultat anticipé.

Socle 7e714b45 / 46468569586 : 7/7 jobs et sept journaux, six fois
530+9 tests (3234/3234, 54/54 natifs), zéro skip. Qualification de la
facturation CRM et des références Cloud, clôture logicielle P2 par le socle.
Nouveau socle eb0ed97 (P3), Studio 06dc764 et Automation bed1bf8 relus
en lecture seule : Studio ajoute bind_media_owner, bind_order_owner et
source_scope avant analyse/validation/export, mais validate_source reste
socle_image v2. Le coordinateur _studio_sources reste lié à medias.
Ne pas simuler une liaison de mission ni une licence pour Creative.
Pins H natifs avancés vers le socle qualifié 7e714b45 et ses pins
Studio 812958f, Automation f51433c, CRM 74ab7b4, Cloud courant. Le pin
R05 historique reste inchangé. Le nouveau Studio n'est pas adopté
sans sa qualification propre.

Port verify_native_bundle_references : groupe fermé 1..32 références
distinctes, validation intégrale avant inspection, même digest natif,
même verrou P0, vérification native complète avant et après lecture
immutable, aucune réponse partielle sur divergence. Le port unitaire
délègue à ce même code. Aucune licence ou autorisation de transfert.
Cinquième recette native : ordre exact, doublons/limites refusés, référence
périmée, archive inchangée et aucune recréation de store manquant.
Recette crash étendue au refus du nouveau port sous journal P0 actif.
464 tests principaux, 35 R05 et cinq recettes natives H par OS attendus.
CI requise. H reste ouverte ; transfert réel et Chromium intégré
bloqués par la provenance native et les permissions source manquantes.

## Qualification H et protection des preuves de stockage manquant
CI 46471162638 / 36d85b3 : 9/9 jobs, neuf journaux, six suites 464/464
(2784), 35 R05 par OS (70), cinq recettes natives H par OS (10), aucun
skip média. FFmpeg/FFprobe réels, Chromium HTTP 200 image/png et décodage
512x512, H.264/WAV/JSON/R05 positifs, artefact 15402128438. L'ancien
timeout PNG n'est pas reproduit ; cause exacte historique inconnue.
Relance ciblée 46469600897 tentative 2 : huit jobs success reportés par
GitHub et nouveau Chromium 142039172558 en cours au relevé.
Aucune modification moteur PNG ni affaiblissement des assertions.

Audit 06dc764 (Studio), eb0ed97 (socle P3), 95a61cb (Automation) en lecture
seule : les droits d'usage et scope Studio progressent mais provenance
reste socle_image v2 et le coordinateur _studio_sources reste lié à medias.
Automation a qualifié ses recettes natives V10 (CI 46468916739), sa
composition suivante reste distincte. Pins P2 qualifiés inchangés.

Défaut démontré par lecture du constructeur Cloud et reproduction isolée
SQLite 3.46.1 : une base absente avec faux -journal orphelin, ouverture
sqlite3.connect puis BEGIN IMMEDIATE/CREATE TABLE/commit crée la base et
supprime le journal. Ce n'est pas une reproduction sur profil réel ni
une exécution locale de l'intégralité du Repository. Le constructeur
ouvrait toujours en mode création, y compris si un bundle P2 ou un témoin
financier prouvait un stockage antérieur. Correction : garde P0 conservée
pendant toute initialisation ; refus avant mkdir/connect si sidecars,
médias, mutex, témoin Cloud, archive Creative ou bundle natif contenant
multimedia sont présents. Un bundle Studio seul ne bloque pas une vraie
première initialisation. Les transactions ordinaires ouvrent mode=rw et
refusent une base absente, pas de création implicite ; mutex d'opération
refusé si la base manque. Aucun effacement de preuve, aucun changement de
schéma, aucun nouveau mécanisme de restauration. Le coordinateur P2 reste
seul responsable de la restauration de stores manquants.
Quatre nouveaux tests Python et sixième recette native H : refus des trois
sidecars orphelins, perte après ouverture, preuves historiques, première
utilisation légitime, nouvelle tentative de construction sur store déplacé
avant restauration native, conservation du bundle/commun et reçu R05.
468 tests principaux, 35 R05 et six natives H par OS attendus. CI obligatoire,
pas de test complet local revendiqué. H ouverte : port de transfert Studio
et permissions/licences Creative toujours incompatibles.

## Recettes de récupération et concurrence des aperçus
46473245427 / c9fe1da : 35 R05 et six natives H par OS réussies, 12/12
natives H, aucun skip, FFmpeg/FFprobe réels. La restauration du store
manquant et le reçu R05 sont conservés. Chromium 142040446939 : H.264 lu,
PNG HTTP 200 image/png et 512x512 décodé ; timeout de métadonnées WAV
ligne 235, 30 s, artefact 15403443336. Pas de preuve du statut HTTP
historique de cette requête audio. Suites principales à relever en fin de CI.

Défaut indépendant démontré dans le code : chaque aperçu prend le même
mutex exclusif non bloquant ; deux descripteurs du mutex réel ne peuvent
l'acquérir ensemble (reproduction locale flock EAGAIN/11 puis acquisition
après libération). Le serveur transforme operation_busy en HTTP 409.
Une page qui reconstruit les aperçus peut donc échouer sur un GET en
concurrence ; cause historique du timeout WAV plausible, pas prouvée.
Correctif limité au GET preview_asset : acquisition du mutex existant
par tentatives bornées à 2 s, toutes sous le garde P0 existant, seul
operation_busy permet une nouvelle tentative d'acquisition. Aucun retry
du corps, aucune relance de génération, aucun retry P0/erreur d'intégrité,
aucun cache de média, aucune modification du moteur. Si le mutex reste
occupé, le refus 409 est conservé. Deux recettes HTTP réelles : trois
formats simultanés pendant contention forcée du vrai verrou (observation
du premier refus, libération, SHA-256 et historiques exacts) et contention
persistante refusée sans mutation. Diagnostic Chromium de toutes les
réponses preview et de la réponse WAV réelle, assert du bon lecteur
ciblé, décodage/lecture/signature conservés, capture en cas d'échec.
470 tests principaux, 35 R05 et six natives H par OS attendus. CI requise.

Studio 446b111 : inspect_creative_bundle appelle désormais directement
verify_native_bundle_references du Cloud, sous réservation commune et
mission active. Retour explicite transfer_allowed=false,
rights_granted=false. Le validateur Studio et le coordinateur P2 restent
socle_image v2 ; pas d'import Creative ni permission source. Socle
6c3fdf0 P3 et Automation 95a61cb lus en lecture seule. La CI du nouveau
Studio n'est pas encore qualifiée au relevé, pins P2/R05 maintenus.
Aucune phase artificielle, aucune attribution de licence, pas de
contournement ni appel payant. H reste ouverte.

## Autorisation source propriétaire H — contrat natif Cloud
c9fe1da / 46473245427 : 8/9 jobs, neuf journaux, 468/468 dans les six
suites (2808), 35 R05 et six natives H par OS, aucun skip média. Chromium
échec WAV historique. Studio 446b111 / 46473389180 : 7/7 jobs et sept
journaux, 438 tests principaux par suite (un Job Object Windows ignoré
dans chacune des trois suites Linux), 40 recettes croisées par suite
(240/240), preuve grouped native avec mission et refus de transfert
6/6. Chromium 15402384949. Dernière tête Studio 1ea7938 précise le contrat
source requis ; socle 6c3fdf0 et Automation 1e66508 lus en lecture seule.
Cloud 4724094 / 46474323055 : Chromium positif (15403569786), PNG 200,
WAV/MP4 206, lecture et R05 positifs ; les deux contrats OS réussis,
première suite Windows 470/470 avec les deux tests HTTP concurrentiels.
Autres journaux encore en cours au relevé. Aucun résultat anticipé.

Développement du véritable critère source H demandé par Studio :
source_authorization.authorize_source, revoke_source, authorized_source.
Contrat v1 fermé, référence Creative exacte, un seul projet natif et sa
liaison mission/commande existante, consentement propriétaire/session
réelle, CAS version 0 -> 1 authorized -> 2 revoked terminal, jamais de
réattribution ou de réactivation silencieuse. Registre KV commun
creative:source:v1:<job_id>, pas de table ni moteur parallèle. Réutilise
le témoin de profil Cloud existant (bind_profile), sans créer de coût,
réservation ni autorisation fournisseur. Vérification R09 et témoin P2
sous réservation SQLite commune puis mutex Cloud ; pas de migration,
pas de constructeur de destination. Les octets bornés (4 MiB max) et
l'empreinte sont revérifiés sous verrous ; flux hôte seulement, pas de
route HTTP/agent, aucun droit d'usage/ licence positive. Une lecture
exacte dans le même périmètre n'est pas un reçu d'import ; l'anti-rejeu
de publication doit rester dans le vrai importateur Studio.
Révocation possible sans source vivante ni mission active ; version
terminalement restrictive. Limite 5000 consentements.
Le validateur natif Cloud de sauvegarde vérifie les enregistrements et
la référence active dans le store archivé immutable ; les révocations
restent historiques. P2 compare déjà l'intégralité du commun avant
restauration ; aucun nouveau moteur, aucun changement du digest R05.
La garde historique de restauration commune voit le marqueur Cloud
existant ; la restauration Cloud seule vérifie les références actives
contre le commun courant.

Deux recettes natives H ajoutées sur socle P2 7e714b45, Studio 446b111
qualifié, autres pins inchangés : trois formats, session, périmètre,
versions et empreintes exactes, refus de réattribution, inspect_creative_bundle
et veto transfer_media, reçu R05 préservé ; révocation après pause,
refus de réactivation, ancien bundle refusé après révocation et
restauration du bundle courant sans retour des droits. 470 principaux,
35 R05 et huit natives H par OS attendus. Aucune exécution complète
locale revendiquée. Le code est source seulement : Studio et socle
doivent encore accepter la nouvelle provenance et le scope au moment
de l'import et de l'usage, aucune importation brute ou licence locale
de substitution. H reste ouverte ; qualification CI requise.

### Protection du témoin de profil et commande native
Audit du nouveau contrat : le garde historique _has_history et
_contains_creative ne reconnaissait que creative:r05:* ; un profil
sans reçu R05 avec autorisation source et perte des deux identifiants
pouvait être considéré non lié malgré son historique source. Étendre
ces deux requêtes au préfixe creative:source:v1:* ; aucune modification
des reçus ni du schéma ni du digest R05. Neuvième recette native sur
profil temporaire sans coût : vraie commande native liée, consentement
refusé avant première liaison, réutilisation du témoin existant au premier
consentement, lecture exacte, commande livrée refusée, révocation, perte
simulée du marqueur et de la clé avec store déplacé, refus de nouvelle
liaison et restauration commune historique, zéro coût/réservation.
470 tests principaux, 35 R05 et neuf natives H par OS attendus.
CI obligatoire ; aucune qualification locale complète revendiquée.

## Qualification des aperçus et protection du store avec seul historique commun
4724094 / 46474323055 : 9/9 jobs, neuf journaux, 470/470 par environnement
(2820), 35 R05 et six natives H par OS, 12/12 nouveaux tests de contention,
zéro skip média. FFmpeg/FFprobe réels, Chromium PNG 200, WAV/MP4 206,
lecture et réconciliation, artefact 15403569786. Correctif qualifié.
87aceba / 46476512997 : annulée par GitHub avant tout job, aucun journal
et aucune qualification. b237841 / 46476886645 : Chromium positif
(15404789310), huit autres jobs en cours au relevé ; aucune anticipation.
La file concurrency précédente protégeait les jobs actifs mais GitHub
remplace le pending du même groupe. Isoler le groupe par SHA uniquement
pour la branche Cloud, sans annuler les autres workflows en cours.

Défaut démontré par inspection du constructeur : si le store et les
marqueurs sont absents mais que la base commune contient encore
creative:profile-id, creative:r05:* ou creative:source:v1:*, la garde
d'initialisation ne consultait pas cet historique et pouvait créer un
store neuf. Réutiliser recovery_guard._contains_creative en lecture
seule sous P0, avant mkdir/connect, sans migration ni nouveau registre.
Une base commune illisible est refusée ; un KV sans preuve Cloud ne
bloque pas la première utilisation. Deux nouveaux tests principaux
sur SQLite temporaire et extension de la neuvième recette native sur
la vraie base commune sans R05. 472 principaux, 35 R05 et neuf natives
H par OS attendus ; CI requise. Pas de test local complet revendiqué.

Studio 1ea7938, socle 4efbb0f (P4), Automation 68a5047 relus en lecture
seule ; validate_source et _studio_sources restent limités à
socle_image v2. Le port Cloud ne doit pas servir de reçu de publication
ni de licence. Aucun transfert, mutation Studio, activation réelle ni
appel payant. H ouverte en attente des contrats natifs et de la CI.

## Qualification intégrale de la source H et refus contractuels
46476886645 / b237841 et 46478324729 / 8abd1e5 : 18/18 jobs,
18 journaux, 470 puis 472 tests par environnement (5652), 35 R05 et neuf
natives H par OS et par workflow (140 R05, 36 natives), zéro skip.
FFmpeg/FFprobe réels, Chromium PNG 200, WAV 206, H.264, transcription
et R05 réussis ; artefacts 15404789310 et 15407047471 identifiés dans
les journaux. Les deux tests de garde supplémentaires passent dans
les six environnements. Les deux workflows se sont exécutés avec
chevauchement sans annulation du précédent : protection CI confirmée
pour ce cas. L'ancien workflow 46476512997 reste annulé et non relançable
(403), aucune qualification autonome de son commit.
Source v1, consentement, CAS, mission/commande, révocation, refus ancien
bundle, restauration native et garde d'historique commun qualifiés
sur le périmètre épinglé, sans régression G ni changement R05/P0/P2.

Défaut de frontière démontré par inspection du code : _exact appelle
_read_locked, qui appelle _inspect ; pour un PNG/WAV invalide _inspect
lève MediaError (RuntimeError, non CloudError) et pour un MP4 invalide
subprocess.run(check=True) lève CalledProcessError. Ces exceptions
échappaient à authorize_source/authorized_source et au contrôle
d'autorisation archivée. Le refus reste restrictif mais n'est pas
contractuel et peut faire échouer un consommateur de provenance.
Normalisation des seules erreurs de vérification attendues en
Conflict creative_source_integrity (live) et
source_authorization_archive_integrity (archive) ; lecture des octets
protégée contre OSError, sans intercepter les exceptions du consommateur
après yield ni relancer une mutation. Aucun changement de permission.
Deux recettes natives supplémentaires : corruption réelle des trois
formats avant consentement et après consentement, refus typed, copie
offline et validateur d'autorisation, preuve/état inchangés, révocation
sans média valide ; deux consentements concurrents sur DB natives,
un seul CAS réussi, réservation commune observée sur deuxième
connexion pendant lecture des octets, révocation unique puis refus
de rejeu. 472 principaux, 35 R05 et onze natives H par OS attendus.
CI requise ; pas de reproduction locale complète revendiquée.

### Frontière de composition restante — pas de transfert simulé
Studio 1ea7938, socle 25fe9f2 (P4), Automation 2b0b285 relus uniquement.
Studio validate_source et socle _studio_sources restent limités à
socle_image v2. Le Studio inspect_creative_bundle est historique et
transfer_allowed=false. Les services bind_media_owner et transfer_media
actuels ouvrent eux-mêmes BEGIN IMMEDIATE : ils ne doivent pas être
appelés en imbriquant la réservation d'authorized_source. La future
destination doit composer explicitement le verrou commun déjà détenu,
son import_gate et sa transaction native de provenance/liaison ;
la vérification du projet dans la transaction Studio de publication
est indispensable (un projet peut être archivé indépendamment de la
base commune). Le Cloud ne peut pas garantir cette publication ou
une révocation d'usage Studio en l'absence de ce contrat natif.
Ne pas appeler import_locked seul, copier un moteur ou attribuer
une licence locale pour contourner ce refus. Le coordinateur doit
résoudre la provenance dans le vrai store Cloud du même bundle et
la preuve commune versionnée. Pas de modification externe. H ouverte.

## Relevé de qualification et passage de relais natif — 30/11/2026
CI 46481695283 / 1c6ea63, huit jobs sur neuf réussis et huit journaux
accessibles au relevé 18:18 UTC : Linux 3.10/3.11/3.13 et Windows
3.10/3.13, 472/472 chacun (2360 tests attestés), 35 R05 et onze natives H
par OS (70 R05, 22 H), zéro skip dans les suites lues. Windows 3.11
142070448173 encore en cours, journal BlobNotFound ; ne pas anticiper
le résultat. Les nouvelles recettes de corruption et de consentement
concurrent passent sur les deux OS : erreurs contractuelles, CAS unique,
réservation commune pendant le flux, révocation terminale, historiques
et reçu R05 préservés. Chromium réel réussi, PNG HTTP 200, WAV HTTP 206,
H.264, transcription et R05 ; FFmpeg/FFprobe réels sur les huit jobs lus.
Artefact 15407248615 téléchargé indépendamment : 4090251 octets,
SHA-256 616f6086c58a62b1b0f2c59b72a3ea665530c92cb3f21e1628b07b4b97fb74b0
identique au digest GitHub, CRC ZIP intègres et 14 PNG décodés.
Les captures documentent le parcours Cloud, pas un transfert Studio.
Aucun défaut Cloud bloquant démontré par ces preuves.

### Contrat de passage de relais aux responsables 01 et 02
Têtes relues : Studio 1ea79384df4c3581407ce39901c950066e959e9d,
socle 25fe9f223c578e9210f1780dbb2ee553ed29eca2,
Automation 44eea134dda1fe49f1dbdb6c78b53437830ca0eb.
Pins qualifiés historiques conservés. Le port d'inspection Studio
renvoie toujours transfer_allowed=false ; validate_source impose
socle_image v2 et _studio_sources ne reçoit que common et media_zip,
pas le store Creative du bundle. Le transfert natif n'existe pas.
Cloud propose le contrat source v1 déjà qualifié sur 8abd1e5 :
authorize_source (consentement exact), authorized_source (contexte
hôte, réservation commune et mutex Cloud déjà détenus, record et
octets bornés vérifiés), revoke_source (CAS terminal), validation
offline via backup_bridge. Ce n'est pas une API HTTP, un reçu
d'import, une licence ou une autorité de publication.
Le responsable Studio doit adopter la provenance Creative dans son
registre existant, composer import_gate et import_locked avec sa
transaction native, contrôler le projet non archivé et son scope
dans cette transaction, préserver l'idempotence et le refus des
collisions (y compris média déjà importé par hash), réconcilier la
révocation à l'usage sans droit implicite. Ne pas imbriquer les
BEGIN IMMEDIATE de transfer_media ou bind_media_owner dans
authorized_source ; traiter explicitement l'atomicité et la reprise
des écritures entre les deux bases. Le responsable socle doit
valider cette provenance contre le vrai store Creative du même
bundle et l'autorisation commune, refuser absence/divergence,
préserver les versions restrictives, le journal P0 et le témoin
P2 sans remplacer la base commune ni ouvrir un store vivant
sous verrou exclusif. Ce sont des critères de destination, pas des
ports déjà disponibles ou des modifications réalisées.
Après publication et qualification de ces deux contrats : recettes
croisées sur MP4/PNG/WAV, rejeu, collision, mission, révocation,
arrêt brutal, restauration P2 et Chromium de transfert réel.
Aucun contournement par import brut, fausse provenance ou licence.
Cette intervention est documentaire uniquement : aucun nouveau
runtime, aucun test périphérique, aucun changement de pin ou de
workflow, aucune réouverture G. H reste ouverte ; les travaux
Cloud supplémentaires sont conditionnés à un défaut bloquant
démontré ou à la disponibilité des contrats natifs.
