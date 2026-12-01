"""Aperçu propriétaire borné B3 du blob Studio, jamais du transport Cloud."""
from contextlib import contextmanager
import hashlib
import os

from .models import require, ident, integer
from .integration import _same_store
from .guard import import_gate
from .provenance import history, is_creative, _asset_matches
from .repository import asset_license, EMPTY_LICENSE
from .security import checked
from .file_identity import OPEN_FLAGS, descriptor_identity, verify_path
from ..multimedia.source_authorization import _owner, _host, _transaction, _repo, _scope, _read, _exact

MAX_PREVIEW=16*1024*1024


@contextmanager
def preview_creative(cfg,store,db,repository,project_id,*,asset_id,expected_revision,
                     version,sha256,session,confirmed):
    """Réserver jusqu'à la fin de la réponse ; ne pas réutiliser les octets après ce port."""
    _owner(cfg,session,confirmed)
    _same_store(cfg,store)
    _repo(cfg,repository)
    pid,aid=ident(project_id),ident(asset_id)
    integer(expected_revision,1,2**63-2)
    require(type(version) is int and version==1,"Version de consentement invalide")
    with _host(cfg,db) as contracts,store.access(),_transaction(cfg,db,contracts) as common:
        binding=_scope(cfg,store,db,pid)
        with repository.operation_lock(),import_gate(store),store.transaction(True) as local:
            _owner(cfg,session,confirmed)
            project=store.current(local,pid)
            require(project["revision"]==expected_revision and not project["document"]["archived"]
                    and aid in project["document"]["asset_ids"],"Média hors brouillon courant")
            record=history(local,aid)
            require(record is not None and is_creative(record["source"]),"Provenance Creative requise")
            source=record["source"]
            consent=source["authorization"]
            ref=consent["reference"]
            require(consent["project_id"]==pid and consent["binding"]==binding
                    and _read(common,ref["id"])==consent and sha256==ref["sha256"],
                    "Consentement ou empreinte Creative divergent")
            require(asset_license(local,aid)==EMPTY_LICENSE and len(record["versions"])==1,
                    "Média Creative restreint")
            asset=store.assets(local)[aid]
            require(_asset_matches(asset,source),"Catalogue Creative divergent")
            require(0<ref["size_bytes"]<=MAX_PREVIEW,"Aperçu limité à 16 Mio")
            _exact(repository,ref)
            path=checked(checked(store.blobs,"dir")/(ref["sha256"]+asset["suffix"]),"file")
            with os.fdopen(os.open(path,OPEN_FLAGS),"rb") as stream:
                identity=descriptor_identity(stream.fileno())
                require(identity[2]==ref["size_bytes"],"Taille Studio divergente")
                verify_path(path,identity)
                data=stream.read(MAX_PREVIEW+1)
                require(len(data)==ref["size_bytes"] and hashlib.sha256(data).hexdigest()==ref["sha256"]
                        and descriptor_identity(stream.fileno())==identity,"Octets Studio divergents")
                verify_path(path,identity)
            _owner(cfg,session,confirmed)
            yield data,ref["mime"]
