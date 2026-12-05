"""Composition du véritable éditeur Studio, contexte de brouillon propriétaire.

Lecture bornée aux actifs du document et à la source explicitement sélectionnée.
Aucun port générique Studio, import, worker, rendu ou nouvelle autorité.
"""
from copy import deepcopy

from .models import require,ident
from .repository import public_asset,asset_license
from .provenance import history,is_creative
from .creative_draft import document_reservation,document_sources,exact_sources,verify_document
from .creative_history import history_targets
from ..multimedia.source_authorization import _owner,_read


def editor_context(cfg,store,db,repo,pid,jid,*,session):
    _owner(cfg,session,True)
    pid,jid=ident(pid),ident(jid)
    with document_reservation(cfg,store,db,repo,pid,session=session,
                              confirmed=True) as (common,local,binding):
        consent=_read(common,jid)
        require(consent is not None and consent["state"]=="authorized"
                and consent["project_id"]==pid and consent["binding"]==binding,
                "Source Creative non autorisée pour ce projet")
        project=store.current(local,pid)
        assets=store.assets(local)
        selected=[]
        for aid in assets:
            record=history(local,aid)
            if record is not None and is_creative(record["source"]):
                source=record["source"]
                if source["id"]==jid and source["authorization"]==consent:
                    selected.append(aid)
        require(len(selected)==1,"Média Creative importé unique requis")
        # La source explicitement choisie peut être absente du document
        # courant après undo. Vérifier aussi ses véritables octets avant
        # de l'afficher ; cette copie n'est jamais enregistrée.
        scope=deepcopy(project["document"])
        if selected[0] not in scope["asset_ids"]:
            scope["asset_ids"].append(selected[0])
        sources=document_sources(local,scope)
        verify_document(store,repo,common,local,pid,binding,scope,exact_sources(sources))
        _owner(cfg,session,True)
        catalog=[{**public_asset(assets[aid]),
                  "license":{"status":asset_license(local,aid)["status"]}}
                 for aid in scope["asset_ids"]]
        return {"project":project,"assets":catalog,"sources":sources,
                "history_targets":history_targets(store,local,pid),
                "rights_granted":False,"render_allowed":False}
