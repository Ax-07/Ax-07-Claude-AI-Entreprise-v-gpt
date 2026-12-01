"""B2 : écriture explicite d'un brouillon scoped, pas de licence ni d'export.

Le document est validé par le Store existant. L'effet (CAS local) a lieu sous
la réservation commune qui sérialise la révocation, puis le mutex Cloud et
le verrou d'import Studio. Aucune nouvelle autorité persistante.
"""
import re
from .models import fields, require, ident, integer
from .integration import _same_store
from .guard import import_gate
from .provenance import history, is_creative, _asset_matches
from .repository import asset_license, EMPTY_LICENSE
from .security import checked, digest
from ..multimedia.source_authorization import _owner, _host, _transaction, _repo, _scope, _read, _exact


def save_creative_draft(cfg,store,db,repository,project_id,*,expected_revision,
                        document,sources,session,confirmed):
    """Confirmation propriétaire distincte pour ce document et cette révision.

    Le consentement d'import versionné est revalidé avant chaque effet. Le
    brouillon n'autorise ni streaming, rendu, template, agent, publication,
    licence positive, appel fournisseur ou réattribution à un autre projet.
    """
    _owner(cfg,session,confirmed)
    _same_store(cfg,store)
    _repo(cfg,repository)
    project_id=ident(project_id)
    integer(expected_revision,1,2**63-2)
    require(isinstance(sources,list) and 0<len(sources)<=500,"Sources exactes requises")
    expected={}
    for source in sources:
        fields(source,("asset_id","version","sha256"))
        aid=ident(source["asset_id"])
        require(aid not in expected and type(source["version"]) is int and source["version"]==1
                and isinstance(source["sha256"],str) and re.fullmatch(r"[a-f0-9]{64}",source["sha256"]),
                "Version ou empreinte Creative invalide")
        expected[aid]=source["sha256"]
    with _host(cfg,db) as contracts,store.access(),_transaction(cfg,db,contracts) as common:
        binding=_scope(cfg,store,db,project_id)
        with repository.operation_lock(),import_gate(store),store.transaction(True) as conn:
            _owner(cfg,session,confirmed)
            require(not store.current(conn,project_id)["document"]["archived"],"Montage archivé")

            def guard(local,doc):
                require(not doc["archived"],"Montage archivé")
                assets=store.assets(local)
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
                    require(asset_license(local,aid)==EMPTY_LICENSE and
                            len(record["versions"])==1,"Média Creative local restreint ou modifié")
                    require(_asset_matches(assets[aid],source),"Catalogue Creative divergent")
                    _exact(repository,ref)
                    path=checked(store.blobs/(ref["sha256"]+assets[aid]["suffix"]),"file")
                    require(path.is_file() and path.stat().st_size==ref["size_bytes"]
                            and digest(path)==ref["sha256"],"Média Studio divergent")
                    actual[aid]=ref["sha256"]
                require(actual==expected,"Liste des sources Creative différente du brouillon")
            return store._change(conn,project_id,expected_revision,"save",document,_creative_guard=guard)
