"""B2 : écriture explicite d'un brouillon scoped, pas de licence ni d'export.

Le document est validé par le Store existant. L'effet (CAS local) a lieu sous
la réservation commune qui sérialise la révocation, puis le mutex Cloud et
le verrou d'import Studio. Aucune nouvelle autorité persistante.
"""
import re
import os
import hashlib
from contextlib import contextmanager
from .models import fields, require, ident, integer, validate
from .integration import _same_store
from .guard import import_gate
from .provenance import history, is_creative, _asset_matches
from .repository import asset_license, EMPTY_LICENSE
from .security import checked
from .file_identity import OPEN_FLAGS, descriptor_identity, verify_path
from ..multimedia.source_authorization import _owner, _host, _transaction, _repo, _scope, _read, _exact


def exact_sources(sources, *, empty=False):
    require(isinstance(sources,list) and (0 if empty else 1)<=len(sources)<=500,
            "Sources exactes requises")
    expected={}
    for source in sources:
        fields(source,("asset_id","version","sha256"))
        aid=ident(source["asset_id"])
        require(aid not in expected and type(source["version"]) is int and source["version"]==1
                and isinstance(source["sha256"],str) and re.fullmatch(r"[a-f0-9]{64}",source["sha256"]),
                "Version ou empreinte Creative invalide")
        expected[aid]=source["sha256"]
    return expected


def document_sources(local,doc):
    """Références historiques, jamais une décision d'accès."""
    items=[]
    for aid in sorted(doc["asset_ids"]):
        record=history(local,aid)
        if record is not None and is_creative(record["source"]):
            items.append({"asset_id":aid,"version":1,"sha256":record["source"]["sha256"]})
    return items


def verify_document(store,repository,common,local,project_id,binding,doc,expected):
    require(not doc["archived"],"Montage archivé")
    assets=store.assets(local)
    validate(doc,assets)
    actual={}
    for aid in doc["asset_ids"]:
        record=history(local,aid)
        if record is None or not is_creative(record["source"]):
            continue
        source=record["source"]
        consent=source["authorization"]
        ref=consent["reference"]
        require(consent["project_id"]==project_id and consent["binding"]==binding
                and _read(common,ref["id"])==consent,
                "Consentement Creative absent, révoqué ou hors mission")
        require(asset_license(local,aid)==EMPTY_LICENSE and len(record["versions"])==1,
                "Média Creative local restreint ou modifié")
        require(_asset_matches(assets[aid],source),"Catalogue Creative divergent")
        _exact(repository,ref)
        path=checked(checked(store.blobs,"dir")/(ref["sha256"]+assets[aid]["suffix"]),"file")
        require(path.is_file(),"Média Studio absent")
        with os.fdopen(os.open(path,OPEN_FLAGS),"rb") as stream:
            identity=descriptor_identity(stream.fileno())
            require(identity[2]==ref["size_bytes"],"Taille Studio divergente")
            verify_path(path,identity)
            digest=hashlib.sha256()
            remaining=ref["size_bytes"]
            while remaining:
                chunk=stream.read(min(128*1024,remaining))
                require(bool(chunk),"Média Studio tronqué")
                remaining-=len(chunk)
                digest.update(chunk)
            require(not stream.read(1) and digest.hexdigest()==ref["sha256"] and
                    descriptor_identity(stream.fileno())==identity,"Média Studio divergent")
            verify_path(path,identity)
        actual[aid]=ref["sha256"]
    require(actual==expected,"Liste des sources Creative différente du brouillon")


@contextmanager
def document_reservation(cfg,store,db,repository,project_id,*,session,confirmed):
    _owner(cfg,session,confirmed)
    _same_store(cfg,store)
    _repo(cfg,repository)
    project_id=ident(project_id)
    with _host(cfg,db) as contracts,store.access(),_transaction(cfg,db,contracts) as common:
        binding=_scope(cfg,store,db,project_id)
        with repository.operation_lock(),import_gate(store),store.transaction(True) as local:
            _owner(cfg,session,confirmed)
            require(not store.current(local,project_id)["document"]["archived"],"Montage archivé")
            yield common,local,binding


def save_creative_draft(cfg,store,db,repository,project_id,*,expected_revision,
                        document,sources,session,confirmed):
    """B2 : document exact, aucune licence ni autorisation de rendu."""
    _owner(cfg,session,confirmed)
    integer(expected_revision,1,2**63-2)
    expected=exact_sources(sources)
    with document_reservation(cfg,store,db,repository,project_id,session=session,
                              confirmed=confirmed) as (common,local,binding):
        def guard(conn,doc):
            verify_document(store,repository,common,conn,project_id,binding,doc,expected)
            _owner(cfg,session,confirmed)
        return store._change(local,project_id,expected_revision,"save",document,_creative_guard=guard)
