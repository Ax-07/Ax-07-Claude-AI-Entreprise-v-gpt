"""Cible exacte du vrai historique Studio, aucune autorité de relecture implicite."""
import hashlib
import json

from .models import require, integer, Conflict
from .creative_draft import document_sources,exact_sources,document_reservation,verify_document
from ..multimedia.source_authorization import _owner


def _target(store,local,pid,action):
    require(action in ("undo","redo"),"Action historique inconnue")
    row=store.row(local,pid)
    if action=="undo":
        rev=store.revision(local,pid,row["cursor"])["parent_edit"]
    else:
        redo=json.loads(row["redo"])
        rev=redo[-1] if redo else None
    if rev is None:
        return None
    raw=store.revision(local,pid,rev)["document"]
    doc=json.loads(raw)
    return {"target_revision":rev,"document_sha256":hashlib.sha256(raw.encode("utf-8")).hexdigest(),
            "sources":document_sources(local,doc),"tracks":len(doc["tracks"]),
            "clips":sum(len(t["clips"]) for t in doc["tracks"])}


def history_targets(store,local,pid):
    return {action:_target(store,local,pid,action) for action in ("undo","redo")}


def change_history(cfg,store,db,repository,pid,*,expected_revision,action,target_revision,
                   document_sha256,sources,session,confirmed):
    _owner(cfg,session,confirmed)
    integer(expected_revision,1,2**63-2)
    integer(target_revision,1,2**63-2)
    expected=exact_sources(sources,empty=True)
    with document_reservation(cfg,store,db,repository,pid,session=session,
                              confirmed=confirmed) as (common,local,binding):
        store._expect(store.row(local,pid),expected_revision)
        target=_target(store,local,pid,action)
        if target is None or target["target_revision"]!=target_revision or target["document_sha256"]!=document_sha256:
            raise Conflict("Cible historique obsolète")
        # Même révision cible, vérification des octets et du consentement
        # de chaque source qui serait réintroduite par le vrai undo/redo.
        def guard(conn,doc):
            verify_document(store,repository,common,conn,pid,binding,doc,expected)
            _owner(cfg,session,confirmed)
        return store._change(local,pid,expected_revision,action,_creative_guard=guard)
