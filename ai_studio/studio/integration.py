"""I1 : port explicite vers P2, non enregistré par l'application autonome.

Le socle reste propriétaire des services, de leurs droits et de la maintenance.
Une demande de relecture n'est ni une autorisation de montage ni un transport.
Les imports P2 sont différés : aucun remplacement de service sur Studio autonome.
"""
from pathlib import Path
from contextvars import ContextVar
import re
from .models import fields, ident, integer, require, StudioError
from .arrangement.repository import Arrangement
from .security import checked

VERSION = 1
MODULE_ID = "studio_arrangement"
MODULE_VERSION = "1.0.0"
SOCLE_SHA = "57b09b00c257293f26c44e359bd4cc2a1a7d521a"
SHA = re.compile(r"[0-9a-f]{64}\Z")
REVIEW_FIELDS = ("version","kind","project_id","proposal_id","revision","digest")
MEDIA_FIELDS = ("version","kind","id","sha256")
MEDIA_LIMIT = 16*1024*1024
# Marque de composition interne, pas une autorisation métier ni un jeton client.
_REVIEW_CALL = ContextVar('studio_review_call',default=None)


def _sha(value):
    require(isinstance(value,str) and SHA.fullmatch(value),"Empreinte invalide")
    return value


def validate_review(ref):
    fields(ref,REVIEW_FIELDS)
    require(type(ref["version"]) is int and ref["version"]==VERSION and ref["kind"]=="studio_review",
            "Contrat de relecture inconnu")
    ident(ref["project_id"]);ident(ref["proposal_id"])
    integer(ref["revision"],1,2**63-2);_sha(ref["digest"])
    return dict(ref)


def _same_store(cfg,store):
    require(store.root.resolve()==(Path(cfg.data_dir)/"studio-arrangement").resolve(),
            "Store Studio différent du socle")


def review_reference(store,pid,aid):
    """Référence opaque de la proposition actuelle, sans contenu ni autorisation."""
    p=Arrangement(store).get(pid,aid)
    require(p["status"] in ("pending","approved") and store.get(pid)["revision"]==p["revision"],
            "Proposition indisponible ou obsolète")
    return validate_review({"version":VERSION,"kind":"studio_review","project_id":pid,
                            "proposal_id":aid,"revision":p["revision"],"digest":p["digest"]})


def register_review(registry,cfg,store):
    """Composition explicite hôte P2, jamais chargée automatiquement."""
    from ..module_contracts import ModuleManifest, ModuleContractError, WRITE_CONTRACT_VERSION
    from ..module_maintenance import module_access
    _same_store(cfg,store)
    manifest=ModuleManifest(MODULE_ID,MODULE_VERSION,WRITE_CONTRACT_VERSION,("request_owner_decision",))

    def handle(services,payload):
        try:
            ref=validate_review(payload)
            call=_REVIEW_CALL.get()
            if call is None or call[:4]!=(registry,cfg,store,ref):
                raise ModuleContractError("Passage par le port hôte requis")
            with module_access(cfg):
                if review_reference(store,ref["project_id"],ref["proposal_id"])!=ref:
                    raise StudioError("Proposition modifiée")
                from .mission import require_review_scope
                require_review_scope(call[4],store,ref["project_id"],ref["proposal_id"])
                # Texte construit uniquement à partir d'identifiants validés.
                context=("Relecture informative Studio v1 ; projet "+ref["project_id"]+
                         " ; proposition "+ref["proposal_id"]+" ; révision "+str(ref["revision"])+
                         " ; SHA-256 "+ref["digest"]+
                         ". Cette décision ne donne aucun droit d'application ou d'appel fournisseur.")
                return services.invoke("request_owner_decision",{
                    "question":"Souhaites-tu examiner cette proposition de montage dans Studio ?",
                    "context":context})
        except StudioError as exc:
            raise ModuleContractError(str(exc)) from None

    registry.register(manifest,handle)
    return manifest


def request_review(registry,cfg,store,ctx,pid,aid):
    """Point d'entrée hôte de confiance : contexte et tâche P2 réels obligatoires."""
    from ..module_contracts import current_task, ModuleContractError
    from ..module_maintenance import module_access
    _same_store(cfg,store)
    if ctx.cfg is not cfg or Path(ctx.db.path).resolve()!=Path(cfg.db_path).resolve():
        raise ModuleContractError("Contexte de socle incohérent")
    from .mission import require_review_scope
    current_task(ctx)
    with module_access(cfg):
        require_review_scope(ctx,store,pid,aid)
        ref=review_reference(store,pid,aid)
        token=_REVIEW_CALL.set((registry,cfg,store,dict(ref),ctx))
        try:
            return registry.run(MODULE_ID,ctx,ref)
        finally:
            _REVIEW_CALL.reset(token)


def validate_media(ref):
    fields(ref,MEDIA_FIELDS)
    require(type(ref["version"]) is int and ref["version"]==VERSION and ref["kind"]=="socle_image",
            "Contrat média inconnu")
    integer(ref["id"],1,2**63-2);_sha(ref["sha256"])
    return dict(ref)


def approved_media_reference(cfg,db,ref):
    with _approved_source(cfg,db,validate_media(ref)):
        return dict(ref)


from contextlib import contextmanager


@contextmanager
def _approved_source(cfg,db,ref,*,transfer=False):
    """Hôte seulement, pas un outil agent : vérification réelle via médias du socle.

    Ne retourne jamais le chemin ni les octets et n'accorde aucune licence Studio.
    La v2 du registre P2 ne contient pas de service de transfert de médias.
    """
    from .. import medias
    from ..module_maintenance import module_access
    from .provenance import validate_source
    require(isinstance(ref,dict) and ref.get("kind")=="socle_image","Utiliser le port Creative distinct")
    ref=validate_source(ref) if ref.get("version")==2 else validate_media(ref)
    require(Path(db.path).resolve()==Path(cfg.db_path).resolve(),"Base du socle incohérente")
    with module_access(cfg):
        require(not db.conn.in_transaction,"Transaction hôte déjà ouverte")
        # Même instantané SQLite pour le chemin contrôlé et le service historique.
        # Le transfert fige aussi les écritures concurrentes de la base commune.
        db.conn.execute("BEGIN IMMEDIATE" if transfer else "BEGIN")
        try:
            yield _checked_source(cfg,db,ref)
        finally:
            db.conn.rollback()


def _checked_source(cfg,db,ref):
    """Validation native historique ; l'appelant possède la transaction commune."""
    from .. import medias
    row=db.one("SELECT file FROM medias WHERE id=? AND status='approved'",(ref["id"],))
    require(row is not None,"Média non approuvé")
    root=checked(Path(cfg.data_dir),"dir")/"medias"
    root=checked(root,"dir")
    path=Path(row["file"])
    # Refus avant lecture du service historique : pas de chemin externe,
    # lien, reparse point, fichier excessif ou chemin relatif.
    require(path.is_absolute() and ".." not in path.parts,"Chemin média invalide")
    try:
        relative=path.relative_to(root)
    except ValueError:
        raise StudioError("Média hors médiathèque") from None
    require(bool(relative.parts) and path.suffix.lower() in medias.IMAGE_EXT,"Image invalide")
    parent=root
    for part in relative.parts[:-1]:
        parent=checked(parent/part,"dir")
    path=checked(path,"file")
    require(path.is_file() and 0<path.stat().st_size<=MEDIA_LIMIT,"Image absente ou hors quota")
    item=medias.get_approved(db,ref["id"])
    require(item is not None and item["file"]==str(path) and item["sha256"]==ref["sha256"],
            "Image modifiée ou référence obsolète")
    if ref["version"]==2:
        require(item["updated_at"]==ref["updated_at"],"Version source obsolète")
    return item,path


@contextmanager
def source_scope(store,ids):
    """Contrôle d'usage, sans droit positif ni surveillance active.

    Ordre commun -> Studio identique au transfert. La réservation commune
    reste détenue jusqu'à la fin de la décision locale, jamais pendant FFmpeg
    ou l'appel au fournisseur fictif. Un refus constaté est persisté par CAS.
    """
    from .provenance import history,REVOKED_REFERENCE,is_creative
    from .repository import asset_license
    from importlib.util import find_spec
    with store.access():
        with store.transaction() as conn:
            records=[record for aid in sorted(set(ids)) if (record:=history(conn,aid)) is not None]
        require(not any(is_creative(r["source"]) for r in records),"Usage Creative non qualifié")
        if not records:
            yield
            return
        cfg=store.cfg
        path=checked(Path(getattr(cfg,"db_path",Path(cfg.data_dir)/"studio.db")),"file")
        require(path.is_file() and find_spec("ai_studio.module_maintenance") is not None,
                "Preuve source commune indisponible : usage refusé")
        from ..db import DB
        db=DB(path)
        try:
            db.conn.execute("BEGIN IMMEDIATE")
            for record in records:
                aid=record["asset_id"]
                try:
                    _checked_source(cfg,db,record["source"])
                except StudioError:
                    with store.transaction() as conn:
                        latest=history(conn,aid)
                        old=asset_license(conn,aid)
                    require(latest is not None and latest["source"]==record["source"],"Provenance modifiée")
                    restricted={"status":"restricted","holder":"","reference":REVOKED_REFERENCE,
                                "notes":"Référence source révoquée ou différente ; aucune réactivation automatique."}
                    store.set_license(aid,restricted,old,expected_version=latest["versions"][-1]["version"])
                    raise StudioError("Source révoquée ou différente : droits restreints") from None
            yield
        finally:
            db.conn.rollback()
            db.conn.close()


def backup_preflight(cfg):
    """Le socle doit déclarer la couverture : aucun contournement du garde P2."""
    from ..module_maintenance import module_access, require_covered
    with module_access(cfg):
        require_covered(cfg)
        return {"version":VERSION,"global_coverage":"no_dedicated_store"}


def export_studio_only(cfg,store,destination):
    """ZIP Studio isolé sous barrière P0 partagée ; jamais nommé backup global."""
    from ..module_maintenance import module_access
    from . import archive
    _same_store(cfg,store)
    with module_access(cfg):
        return archive.export(store,destination)


def transfer_media(cfg,store,db,ref):
    """Hôte explicite : image approuvée, hash et version source exacts, jamais de licence implicite."""
    import os
    from .provenance import validate_source,attach
    from .media import import_locked
    from .guard import import_gate
    from .file_identity import OPEN_FLAGS, descriptor_identity,verify_path
    _same_store(cfg,store)
    ref=validate_source(ref)
    require(ref["kind"]=="socle_image","Utiliser le port Creative distinct")
    with store.access(),_approved_source(cfg,db,ref,transfer=True) as (_,path),import_gate(store):
        with store.transaction(True) as conn,os.fdopen(os.open(path,OPEN_FLAGS),"rb") as source:
            identity=descriptor_identity(source.fileno())
            require(0<identity[2]<=MEDIA_LIMIT,"Image hors quota")
            verify_path(path,identity)
            asset=import_locked(cfg,store,source,path.name,identity[2],ref["sha256"],conn)
            require(asset["kind"]=="image" and descriptor_identity(source.fileno())==identity,"Image modifiée")
            verify_path(path,identity)
            return {"asset":asset,"provenance":attach(conn,asset["id"],ref)}


def inspect_offline(cfg):
    """Nouveau précontrôle du socle ; ne donne aucun droit de restauration."""
    from ..module_coordination import inspect_profile
    return inspect_profile(cfg)


def reconcile_source(cfg,store,db,aid,*,expected_version,confirmed):
    """Réconciliation propriétaire explicite, restrictive uniquement.
    Aucun transport, aucune attribution de licence, aucune réparation automatique.
    """
    from .provenance import history,REVOKED_REFERENCE,is_creative
    from .repository import asset_license
    from .models import ident,integer,Conflict
    from ..module_maintenance import module_access
    require(confirmed is True,"Confirmation propriétaire requise")
    _same_store(cfg,store)
    require(Path(db.path).resolve()==Path(cfg.db_path).resolve(),"Base commune différente")
    aid=ident(aid);integer(expected_version,1,100)
    with module_access(cfg),store.access():
        with store.transaction() as conn:
            record=history(conn,aid)
            require(record is not None,"Provenance absente")
            require(not is_creative(record["source"]),"Utiliser la réconciliation Creative")
            old=asset_license(conn,aid)
            if record["versions"][-1]["version"]!=expected_version:
                raise Conflict("Version de licence obsolète")
        # Erreur de validation = preuve source non satisfaite ; les erreurs de
        # disponibilité SQLite remontent, sans transformer une panne en décision.
        require(not db.conn.in_transaction,"Transaction hôte déjà ouverte")
        try:
            with _approved_source(cfg,db,record["source"],transfer=True):
                return {"status":"source_exact","version":expected_version}
        except StudioError:
            restricted={"status":"restricted","holder":"","reference":REVOKED_REFERENCE,
                        "notes":"Référence source révoquée ou différente ; aucune réactivation automatique."}
            store.set_license(aid,restricted,old,expected_version=expected_version)
            return {"status":"restricted","version":expected_version+(old!=restricted)}


def inspect_creative_bundle(cfg,store,db,pid,name,digest,refs,*,confirmed):
    """Précontrôle propriétaire de preuves Cloud, jamais un port de transfert.

    La preuve du bundle est historique ; elle ne confère ni licence, ni
    permission d'import, ni preuve de révocation actuelle. Le coordinateur
    doit d'abord reconnaître explicitement la provenance Creative.
    """
    from .mission import PREFIX,_decode
    from ..module_maintenance import module_access
    require(confirmed is True,"Confirmation propriétaire requise")
    pid=ident(pid)
    _same_store(cfg,store)
    require(Path(db.path).resolve()==Path(cfg.db_path).resolve(),"Base commune différente")
    try:
        from ..multimedia.studio_source import verify_native_bundle_references
    except ImportError as exc:
        raise StudioError("Contrat Cloud natif groupé indisponible") from exc
    with module_access(cfg),store.access():
        require(not db.conn.in_transaction,"Transaction hôte ouverte")
        db.conn.execute("BEGIN IMMEDIATE")
        try:
            require(not store.get(pid)["document"]["archived"],"Montage archivé")
            try:
                binding=_decode(db,db.kv_get(PREFIX+pid))
            except (ValueError,TypeError,KeyError,IndexError):
                raise StudioError("Mission absente, invalide ou terminale") from None
            verified=verify_native_bundle_references(cfg,name,digest,refs)
            require(not store.get(pid)["document"]["archived"],"Montage archivé")
            return {"version":1,"project_id":pid,"binding":binding,
                    "references":verified,"transfer_allowed":False,"rights_granted":False,
                    "reason":"native_provenance_contract_required"}
        finally:
            db.conn.rollback()

