"""B1: port hôte explicite; aucune route, activation, licence ou exécution IA.

Ordre commun P0/BEGIN IMMEDIATE -> mutex Cloud -> import_gate Studio ->
transaction locale. Le consentement commun est une lecture pendant le
transfert; aucune seconde transaction commune, aucun nouveau registre.
"""
import io
import json
from pathlib import Path
import sqlite3
import subprocess

from .models import require, Conflict, StudioError, ident
from .integration import _same_store
from .guard import import_gate
from .media import import_locked
from .repository import asset_license
from .provenance import creative_source, history, attach, is_creative, REVOKED_REFERENCE
from ..multimedia.source_authorization import authorized_source, _host, _transaction, _owner, _read
from ..multimedia.studio_source import _read_source
from ..multimedia.contracts import Conflict as CloudConflict, InvalidRequest
from ..multimedia.media import MediaError
from ..module_maintenance import CoordinationError


def transfer_creative(cfg,store,db,repository,project_id,ref,*,expected_version,session):
    """Import natif exact en médiathèque, sans association éditoriale ni droits."""
    _same_store(cfg,store)
    with authorized_source(cfg,store,db,repository,project_id,ref,
                           expected_version=expected_version,session=session) as (record,data):
        source=creative_source(record)
        ref=record["reference"]
        from .provenance import CREATIVE_FORMATS
        kind,suffix=CREATIVE_FORMATS[ref["mime"]]
        with import_gate(store),store.transaction(True) as conn:
            _owner(cfg,session,True)
            require(not store.current(conn,project_id)["document"]["archived"],"Montage archivé")
            previous=conn.execute("SELECT id FROM studio_assets WHERE sha256=?",(ref["sha256"],)).fetchone()
            if previous is not None:
                saved=history(conn,previous["id"])
                if saved is None or saved["source"]!=source:
                    raise Conflict("Collision Creative : aucune réattribution d'un média")
            asset=import_locked(cfg,store,io.BytesIO(data),"creative-"+ref["id"]+suffix,
                                ref["size_bytes"],ref["sha256"],conn)
            require(asset["kind"]==kind,"Type Creative divergent")
            return {"asset":asset,"provenance":attach(conn,asset["id"],source),
                    "rights_granted":False,"editorial_use":False}


def reconcile_creative(cfg,store,db,aid,*,expected_version,session,confirmed):
    """Projection restrictive explicite du consentement commun révoqué.

    Ne demande ni fichier source présent ni mission active; ne réactive jamais.
    Le reçu commun reste l'autorité. Un échec local ne rétablit pas le consentement.
    """
    _owner(cfg,session,confirmed)
    _same_store(cfg,store)
    aid=ident(aid)
    with _host(cfg,db) as contracts,store.access(),_transaction(cfg,db,contracts) as common:
        _owner(cfg,session,confirmed)
        with store.transaction() as conn:
            saved=history(conn,aid)
            require(saved is not None and is_creative(saved["source"]),"Provenance Creative absente")
            old=asset_license(conn,aid)
            require(type(expected_version) is int and expected_version==saved["versions"][-1]["version"],
                    "Version de licence obsolète")
        source=saved["source"]
        current=_read(common,source["id"])
        require(current==dict(source["authorization"],version=2,state="revoked"),
                "Révocation commune exacte requise")
        restricted={"status":"restricted","holder":"","reference":REVOKED_REFERENCE,
                    "notes":"Consentement Creative révoqué ; aucune réactivation."}
        store.set_license(aid,restricted,old,expected_version=expected_version)
        return {"status":"restricted","version":expected_version+(old!=restricted),"rights_granted":False}


def verify_archived_source(common,cloud_root,manifest,record):
    """Validation passive sous P0: vrai store Cloud ARCHIVÉ du même bundle."""
    try:
        source=record["source"]
        from .provenance import validate_source
        source=validate_source(source)
        require(is_creative(source),"Source Creative attendue")
        consent=source["authorization"]
        latest=_read(common,source["id"])
        require(latest in (consent,dict(consent,version=2,state="revoked")),
                "Consentement Creative archivé divergent")
        pid=consent["project_id"]
        binding=common.execute("SELECT v FROM kv WHERE k=?",("studio:mission:v1:"+pid,)).fetchone()
        # Périmètre libre (v3) : le projet ne doit pas avoir été rattaché depuis.
        require((binding is None) if consent["binding"]=={"version":3} else
                (binding is not None and binding[0]==json.dumps(consent["binding"],sort_keys=True,separators=(",",":"))),
                "Liaison de mission archivée divergente")
        require(any(p["id"]==pid for p in manifest["projects"]),"Projet source archivé absent")
        require(_read_source(Path(cloud_root)/"jobs.sqlite3",source["id"],immutable=True)==consent["reference"],
                "Octets ou référence Creative archivés divergents")
        versions=[v["license"] for v in record["versions"]]
        require(all(v["status"] in ("unknown","restricted") for v in versions),"Droits Creative invalides")
        if latest["state"]=="revoked":
            require(any(v["status"]=="restricted" and v["reference"]==REVOKED_REFERENCE for v in versions),
                    "Réconciliation restrictive Creative requise")
        # Un brouillon peut conserver une preuve historique, même révoquée.
        # Aucun autre projet ne peut recevoir cette source ; aucune reprise de
        # droit actif n'est déduite de l'archive.
        require(not any(project["id"]!=pid and
                        record["asset_id"] in json.loads(r["document"])["asset_ids"]
                        for project in manifest["projects"] for r in project["revisions"]),
                "Provenance Creative hors projet autorisé")
    except (StudioError,CloudConflict,InvalidRequest,MediaError,sqlite3.Error,OSError,
            subprocess.SubprocessError,ValueError,TypeError,KeyError,OverflowError) as exc:
        raise CoordinationError("Preuve Studio/Creative du même bundle refusée.") from exc
