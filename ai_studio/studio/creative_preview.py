"""Aperçu propriétaire borné B3 du blob Studio, jamais du transport Cloud."""
from contextlib import contextmanager
import hashlib
import os
import re

from .models import StudioError, require, ident, integer
from .integration import _same_store
from .guard import import_gate
from .provenance import history, is_creative, _asset_matches
from .repository import asset_license, EMPTY_LICENSE
from .security import checked
from .file_identity import OPEN_FLAGS, descriptor_identity, verify_path
from ..multimedia.source_authorization import _owner, _host, _transaction, _repo, _scope, _read, _exact

MAX_PREVIEW=16*1024*1024
MAX_RANGE=128*1024
HASH_CHUNK=128*1024


class RangeRefused(StudioError):
    status=416


@contextmanager
def _verified_preview(cfg,store,db,repository,project_id,*,asset_id,expected_revision,
                      version,sha256,session,confirmed,range_value=None):
    """Même garde pour la réponse complète ou une plage ; aucune autorité parallèle."""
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
            size=ref["size_bytes"]
            require(0<size<=MAX_PREVIEW,"Aperçu limité à 16 Mio")
            if range_value is None:
                start,end=0,size-1
            else:
                # Intervalle unique et explicite, sans réponse intégrale implicite.
                match=re.fullmatch(r"bytes=([0-9]{1,10})-([0-9]{1,10})",range_value) if isinstance(range_value,str) else None
                if match is None:
                    raise RangeRefused("Plage explicite requise")
                start,end=map(int,match.groups())
                if not (0<=start<=end<size and end-start+1<=MAX_RANGE):
                    raise RangeRefused("Plage hors limites")
            _exact(repository,ref)
            path=checked(checked(store.blobs,"dir")/(ref["sha256"]+asset["suffix"]),"file")
            with os.fdopen(os.open(path,OPEN_FLAGS),"rb") as stream:
                identity=descriptor_identity(stream.fileno())
                require(identity[2]==ref["size_bytes"],"Taille Studio divergente")
                verify_path(path,identity)
                # Vérifier le fichier ENTIER sur le même descripteur avant de
                # servir un seul octet, y compris hors de la plage demandée.
                data=bytearray()
                digest=hashlib.sha256()
                pos=0
                while pos<size:
                    chunk=stream.read(min(HASH_CHUNK,size-pos))
                    require(bool(chunk),"Média Studio tronqué")
                    digest.update(chunk)
                    stop=pos+len(chunk)
                    lo,hi=max(start,pos),min(end+1,stop)
                    if lo<hi:
                        data.extend(chunk[lo-pos:hi-pos])
                    pos=stop
                require(not stream.read(1) and len(data)==end-start+1
                        and digest.hexdigest()==ref["sha256"]
                        and descriptor_identity(stream.fileno())==identity,"Octets Studio divergents")
                verify_path(path,identity)
            _owner(cfg,session,confirmed)
            yield bytes(data),ref["mime"],(start,end,size)


@contextmanager
def preview_creative(cfg,store,db,repository,project_id,*,asset_id,expected_revision,
                     version,sha256,session,confirmed):
    """Contrat B3 historique : aucune lecture hors du contexte réservé."""
    with _verified_preview(cfg,store,db,repository,project_id,asset_id=asset_id,
            expected_revision=expected_revision,version=version,sha256=sha256,
            session=session,confirmed=confirmed) as (data,mime,_):
        yield data,mime


@contextmanager
def preview_creative_range(cfg,store,db,repository,project_id,*,asset_id,expected_revision,
                           version,sha256,session,confirmed,range_value):
    if range_value is None:
        raise RangeRefused("Plage explicite requise")
    with _verified_preview(cfg,store,db,repository,project_id,asset_id=asset_id,
            expected_revision=expected_revision,version=version,sha256=sha256,
            session=session,confirmed=confirmed,range_value=range_value) as result:
        yield result
