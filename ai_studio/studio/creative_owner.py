"""Ports propriétaire B3, sans création de job, activation ou droits."""
from .models import fields, require, ident, integer
from .provenance import history, is_creative
from .creative_transfer import transfer_creative,reconcile_creative
from .creative_history import history_targets,change_history
from .creative_editor import editor_context
from ..multimedia.source_authorization import (_owner,_host,_transaction,_scope,_read,_repo,
                                             authorize_source,revoke_source)
from ..multimedia.studio_source import verified_media_reference


def recover_consent(cfg,db,pid,jid,session):
    """Inspection restrictive d'une référence déjà connue, même sans les stores.

    Ne requiert pas une mission encore active, pour permettre sa révocation.
    Ne prouve ni disponibilité des octets ni autorité de réutilisation.
    """
    _owner(cfg,session,True)
    pid,jid=ident(pid),ident(jid)
    with _host(cfg,db) as contracts,_transaction(cfg,db,contracts) as common:
        record=_read(common,jid)
        require(record is not None and record['project_id']==pid,"Consentement historique introuvable")
        return {'consent':record,'historical_only':True,'rights_granted':False,'render_allowed':False}



def inspect(cfg,store,db,repo,pid,jid,session):
    _owner(cfg,session,True)
    _repo(cfg,repo)
    pid,jid=ident(pid),ident(jid)
    with _host(cfg,db) as contracts,store.access(),_transaction(cfg,db,contracts) as common:
        binding=_scope(cfg,store,db,pid)
        consent=_read(common,jid)
        require(consent is None or (consent["project_id"]==pid and consent["binding"]==binding),
                "Source réservée à un autre projet")
        ref=verified_media_reference(repo,jid)
        require(consent is None or consent["reference"]==ref,"Source modifiée")
        with store.transaction() as local:
            project=store.current(local,pid)
            require(not project["document"]["archived"],"Montage archivé")
            sources=[]
            imported=None
            assets=store.assets(local)
            for aid in assets:
                record=history(local,aid)
                if record is None or not is_creative(record["source"]):
                    continue
                source=record["source"]
                if source["authorization"]["project_id"]!=pid:
                    continue
                if aid in project["document"]["asset_ids"]:
                    sources.append({"asset_id":aid,"version":1,"sha256":source["sha256"]})
                if source["id"]==jid:
                    imported={"asset_id":aid,"sha256":source["sha256"],
                              "license_version":record["versions"][-1]["version"],
                              "kind":assets[aid]["kind"],"duration_ticks":assets[aid]["duration_ticks"]}
            return {"project":project,"reference":ref,"consent":consent,"imported":imported,
                    "sources":sources,"history_targets":history_targets(store,local,pid),
                    "rights_granted":False,"render_allowed":False}


def execute(cfg,store,db,repo,action,data,session):
    if action=="editor-context":
        fields(data,("project_id","job_id"))
        return editor_context(cfg,store,db,repo,data["project_id"],data["job_id"],session=session)
    if action=="history":
        fields(data,("project_id","expected_revision","action","target_revision","document_sha256","sources","confirmed"))
        args=dict(data)
        pid=args.pop("project_id")
        return {"project":change_history(cfg,store,db,repo,pid,session=session,**args),
                "rights_granted":False,"render_allowed":False}
    if action=="inspect":
        fields(data,("project_id","job_id"))
        return inspect(cfg,store,db,repo,data["project_id"],data["job_id"],session)
    if action=="reconcile":
        fields(data,("asset_id","expected_version","confirmed"))
        return reconcile_creative(cfg,store,db,data["asset_id"],expected_version=data["expected_version"],
                                  session=session,confirmed=data["confirmed"])
    if action=="revoke":
        fields(data,("reference","expected_version","confirmed"))
        return revoke_source(cfg,db,data["reference"],expected_version=data["expected_version"],
                             session=session,confirmed=data["confirmed"])
    fields(data,("project_id","reference","expected_version","confirmed"))
    _owner(cfg,session,data["confirmed"])
    if action=="authorize":
        return authorize_source(cfg,store,db,repo,data["project_id"],data["reference"],
                                expected_version=data["expected_version"],session=session,confirmed=True)
    require(action=="transfer","Action inconnue")
    return transfer_creative(cfg,store,db,repo,data["project_id"],data["reference"],
                             expected_version=data["expected_version"],session=session)
