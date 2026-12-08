# API du montage (`/api/studio-edit`)

Mis à jour le 08/12/2026. Référence des routes du montage vidéo, servies par `ai_studio/studio/api.py`. Les sections portent le nom de la phase qui les a introduites (B à I) ; le détail de ces phases reste consultable dans l'historique Git (dossier `docs/studio/`, supprimé le 08/12/2026).

Toutes les routes sous /api/studio-edit exigent le cookie propriétaire. POST exige X-AI-Studio: 1 et les contrôles Origin existants. JSON strict, 100 000 octets maximum. Upload binaire Content-Type application/octet-stream, Content-Length obligatoire, nom via query encodée.

GET projects ; GET projects/{id} ; GET projects/{id}/history ; GET assets.
POST projects : name, preset (16:9, 9:16, 1:1).
POST projects/{id}/save : expected_revision, document (format models.py).
POST projects/{id}/duplicate : expected_revision, name.
POST projects/{id}/undo et redo : expected_revision.
POST projects/{id}/restore : expected_revision, revision.
POST assets/upload?name=... : octets bruts.
POST assets/legacy : id numérique d'une image validée (table medias, statut approved).
POST assets/agent-video : id numérique d'une vidéo de l'agent Vidéo (table videos ; refusée si en rendu ou en échec). Fichier relu sous data/videos et comparé à l'empreinte du rendu ; licence « inconnue » à l'import ; pas de doublon (même empreinte = même média). Ajouté le 08/12/2026.

201 création ; 200 succès ; 400 validation ; 401 session ; 403 origine ; 404 absent ; 409 révision obsolète ; 413 taille ; 503 stockage occupé. Les réponses n'exposent pas les chemins physiques. Aucun DELETE ni publication. Le format des projets est défini et validé dans models.py. Archivage par document.archived, renommage par document.name. La liste des médias ne confère aucun droit agent.

## Licences v2
GET assets inclut license : status (unknown, owned, licensed, public_domain, restricted), holder, reference, notes.
POST assets/{id}/license : document et expected (objet précédent complet). 409 si la déclaration a changé. Une déclaration n'est ni une approbation juridique ni une permission agent. Les opérations d'archives sont des commandes locales explicites, pas de nouvelles routes HTTP.


## Flux de médias D1
GET assets/{id}/stream (session propriétaire, même origine). 200 complet, 206 plage unique (bytes=start-end, bytes=start-, bytes=-suffix), 416 plage invalide ou multiple, Content-Range bytes */taille. ETag SHA-256 ; If-Range non correspondant renvoie la réponse complète. 400 intégrité invalide, 404 média absent, 503 saturation. Aucun chemin physique exposé, aucun HEAD ni multipart.


## File d'export E1
GET exports (option project=ID) ; GET exports/{id} ; POST exports avec project_id, expected_revision, profile (draft/standard/high/uhd) ; POST exports/{id}/cancel avec objet vide. Authentification et protections POST communes. États queued, running, cancelling, cancelled, succeeded, failed, interrupted. Progression 0–100, horodatages, erreur générique et métadonnées/chemin relatif uniquement en cas de succès. Plan de rendu interne non exposé. Aucune route d'exécution ou de commande arbitraire, aucun téléchargement HTTP des exports à ce stade. Rendu : automatique dans la fenêtre du moteur (voir « Rendu automatique » plus bas) ou à la main par `python -m ai_studio.studio --data-dir data render-next`.

## Documents F1
Le POST de sauvegarde accepte schema_version=1 (contrat initial) ou 2. v2 : clips média avec effects facultatif, clés volume (0–100), gain_db (-24..12), audio_in/audio_out et video_in/video_out (ticks, somme <= durée), scale (25–200), x/y (-100..100), rotation (0/90/180/270), opacity (0–100). Entiers seulement, effets compatibles avec le type. Clips des pistes text/subtitle : asset_id null, source_in 0, text imprimable 1–160 caractères, durée/position habituelles. Aucun chemin, commande, style arbitraire ou champ inconnu accepté. Les réponses et transactions CAS restent inchangées.


## Templates G1
GET templates (search et category facultatifs), GET templates/{id} (versions), GET templates/{id}/{version} (document et paramètres). POST templates : project_id, expected_revision, name, category. POST templates/{id}/versions : mêmes champs + expected_version (CAS). POST templates/{id}/{version}/duplicate : name. POST templates/{id}/{version}/instantiate : name, parameters (objet de clés déclarées par cette version ; omettre les valeurs inchangées). Retour 201, erreurs 400/404/409 selon contrat. Les paramètres media acceptent seulement un ID catalogué de même type et durée compatible, text un texte littéral validé, integer une valeur entière dans les bornes déclarées. Licences courantes et intégrité des médias retenus vérifiées avant écriture. Aucun lancement de rendu, chemin arbitraire, suppression ni modification d'une version. Authentification et protections POST communes.


## Arrangement H1
GET arrangements/{project_id} : historique des propositions (résumés), GET arrangements/{project_id}/{proposal_id} : détail avec snapshots, empreinte et états. POST arrangements/{project_id} : expected_revision, brief, duration_ticks (1 à 144000000), asset_ids (1 à 12). Retour 201 avec proposition pending. POST arrangements/{project_id}/{proposal_id}/approve, /reject, /apply : expected_revision et digest exact (64 hex). Retour 200 ; apply retourne {project,proposal}. Les deux étapes approve/apply sont distinctes et ne prennent jamais de document, fournisseur ou paramètre de chemin. 409 pour état/révision/empreinte incompatibles, 400 pour contrat ou droits invalides, 404 pour identifiant absent. Les contrôles propriétaire/anti-CSRF existants restent en vigueur et les clés JSON dupliquées sont refusées sur ces routes.

## Arrangement H2
POST arrangements/{project_id} accepte facultativement mode: append (défaut H1) ou reorganize (H2), mêmes autres champs. H2 : 1–4 médias, 128 Mio, clips existants non verrouillés, analyse locale. Réponse : analysis[].technical (video: sample_ticks,scene_ticks ou null ; audio: sample_ticks,peak,rms,silences ou null), mêmes snapshots et décision. GET arrangements/{project_id}/audit : résumés historiques lecture seule, y compris audit restauré ; aucune route d'application depuis l'audit. Anciennes routes inchangées.


### Ajustement propriétaire H2
POST arrangements/{project_id}/{proposal_id}/revise : expected_revision, digest, plan (schema:2, operations move/split ; contrat H2 identique). 201 avec nouvelle proposition pending, replaces:{id,digest}, provider:owner_adjustment. Révision et médias sélectionnés d'origine conservés ; réanalyse locale et contrôle des licences. Rejet atomique de l'ancienne proposition uniquement si l'insertion réussit. Nouvelle approbation distincte nécessaire. 400 pour contrat invalide/H1, 409 pour état/révision/empreinte incompatibles, 404 si absent/restauré inerte. Aucun fournisseur choisi par le client ; aucune modification du montage.

## Port hôte I1 (non HTTP, non activé)
register_review(registry,cfg,store), request_review(registry,cfg,store,ctx,pid,aid) : module P2 v2, demande informative uniquement. Contrat studio_review v1 (version,kind,project_id,proposal_id,revision,digest), aucun droit H issu de la décision socle. approved_media_reference(cfg,db,ref) : socle_image v1 (version,kind,id,sha256), référence approuvée vérifiée sans chemin ni transfert. backup_preflight(cfg) et export_studio_only(cfg,store,destination) : barrière P0, garde global non contourné. Aucun endpoint ni activation automatique.

## I2 — transfert hôte et licences versionnées
transfer_media(cfg,store,db,ref) : socle_image v2 (version,kind,id,sha256,updated_at) ; copie locale contrôlée d'image approuvée, hash et marqueur source exacts, provenance atomique, déduplication, aucune licence implicite. Port Python uniquement. set_license(...,expected_version=n) : CAS hôte pour média avec provenance ; anciennes routes documentaires inchangées. provenance.history(conn,aid) : historique local. inspect_offline(cfg) : précontrôle du socle, pas de permission de restauration. Archive Studio backup v4 avec media_provenance, restauration des versions sans réactivation H.

## Missions et droits source (hôte, non HTTP)
mission.bind_owner(cfg,store,db,pid,objective_id,confirmed=True) : liaison unique à objectif actif, KV commun. request_review : restriction à la mission de la tâche acquise et allowed_tools existant. reconcile_source(cfg,store,db,aid,expected_version=n,confirmed=True) : vérification source, restriction persistante uniquement, aucun droit positif. Plans E1 : license_versions pour sources transférées ; recontrôle avant publication. native-inspect-exports : précontrôle hors ligne, jamais sauvegarde globale.

### Qualification du coordinateur P2 natif
Le candidat 33071c8 appelle le validateur E1 interne sous sa propre barrière exclusive et crée le ZIP Studio depuis une copie isolée. Aucun nouveau point d'entrée de production, aucun droit de sauvegarde ou restauration ajouté par Studio. Les recettes invoquent capture, verify, restore_missing et recover_restore du socle uniquement sur profils fictifs ; le pin de référence reste inchangé jusqu'aux preuves CI.

### Port hôte de restriction par mission et contrôle source
bind_order_owner(cfg,store,db,pid,order_ref,confirmed=True) lie à la commande native non terminale ; bind_media_owner(cfg,store,db,pid,aid,confirmed=True) restreint au même périmètre. Aucun endpoint ni outil agent ajouté. La relecture P2 exige tâche acquise et permission existante, références projet et médias exactes ; sans liaison aucun média lié n'est accessible par ce port. source_scope(store,ids) est interne : vérifie la source native, écrit uniquement une restriction CAS et refuse H/E1 si la preuve source n'est plus valable. Aucune autorisation positive ni surveillance automatique.

### Clips Creative dans le montage (périmètre, 08/12/2026)
Un projet sans rattachement reçoit le périmètre libre `{"version": 3}` (`multimedia/source_authorization.FREE_SCOPE`, ADR-023) : un clip Creative y est autorisé (un consentement par clip), transféré et monté sans mission ni commande. Un projet rattaché à une mission (v1) ou à une commande (v2) garde son périmètre, refusé à la clôture ; rattacher après coup un projet libre en change le périmètre. Un clip reste autorisé pour un seul projet. Une première attache de provenance sur un blob déjà doté d'une licence locale est refusée ; le rejeu de la même provenance existante reste idempotent. Les historiques réactivant des droits après révocation sont refusés à la lecture et à la validation v4.

## Rendu automatique (07/12/2026)
Le moteur (`run`, `demarrer.bat`) relève la file des exports toutes les `studio.render_poll_seconds` secondes (10 par défaut) et rend un export à la fois (`ai_studio/studio/render/auto.py`, fil `exports-montage`). Plafond quotidien : `studio.auto_render_max_per_day` (20). `studio.auto_render: false` dans `config.json` le désactive. À l'arrêt du moteur, le rendu en cours est interrompu proprement et marqué en échec. Un export resté « en cours » après un arrêt brutal n'est jamais repris tout seul : `render-recover --confirmed-stopped`.

## Envoi au Centre de décisions (07/12/2026)
`POST /api/studio/publication` (route du socle, `ai_studio/studio_publication.py`), session propriétaire et protections POST communes :
- `{"action":"status","exports":[...]}` : état de publication de 200 exports au plus ;
- `{"action":"propose","export_id","channel","title","description","tags","privacy","confirm"}` : un export rendu (`succeeded`) devient une demande `youtube_upload`. Le fichier est relu et comparé à l'empreinte du rendu, copié dans `data/videos/<id>/video.mp4`, et chaque média doit avoir des droits déclarés suffisants (détenus, sous licence ou domaine public). Rien ne part sans la relecture du Juridique puis ta validation. 409 si l'export est déjà proposé ou a changé depuis son rendu.
