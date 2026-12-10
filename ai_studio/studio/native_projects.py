"""08A.1 : projections propriétaires du store Studio, sans média ni mutation métier."""
import json
import re

from .models import ident, integer, label, require, validate, MAX_TIME, Conflict
from .provenance import require_no_creative_use

PAGE = 50
MAX_OFFSET = 1_000_000


def catalog(store, offset=""):
    require(isinstance(offset,str) and (offset == "" or re.fullmatch(r"[0-9]{1,7}",offset)),
            "Page invalide")
    start = integer(int(offset or "0"),0,MAX_OFFSET)
    with store.transaction() as conn:
        rows = conn.execute(
            "SELECT p.id,p.head,r.document FROM studio_projects p "
            "JOIN studio_revisions r ON r.project_id=p.id AND r.revision=p.head "
            "ORDER BY p.updated DESC,p.id LIMIT ? OFFSET ?", (PAGE+1,start)).fetchall()
        result = []
        for row in rows[:PAGE]:
            doc = json.loads(row["document"])
            require(type(doc["archived"]) is bool,"Archivage invalide")
            result.append({"id":ident(row["id"]),"revision":integer(row["head"],1,2**63-1),
                           "name":label(doc["name"]),"archived":doc["archived"]})
        return {"schema":1,"offset":start,"more":len(rows)>PAGE and start+PAGE<=MAX_OFFSET,
                "projects":result}


def snapshot(store, pid):
    with store.transaction() as conn:
        current = store.current(conn,ident(pid))
        doc = current["document"]
        all_assets = store.assets(conn)
        validate(doc,all_assets)
        require_no_creative_use(conn,doc["asset_ids"])
        # Uniquement les métadonnées nécessaires au document courant.
        assets = {}
        for aid in doc["asset_ids"]:
            a = all_assets[aid]
            assets[aid] = {"kind":a["kind"],"duration_ticks":integer(a["duration_ticks"],0,MAX_TIME),
                           "filename":label(a["filename"],255)}
        return {"schema":1,"id":pid,"revision":current["revision"],"document":doc,"assets":assets}


def media_manifest(store, pid, revision):
    """Médias effectivement placés, liés à la révision courante (lecture seule)."""
    from .stream import MIME, MAX_BYTES
    ident(pid)
    require(isinstance(revision,str) and re.fullmatch(r"[1-9][0-9]{0,18}",revision),
            "Révision de média invalide")
    expected = integer(int(revision),1,2**63-1)
    with store.transaction() as conn:
        current = store.current(conn,pid)
        if current["revision"] != expected:
            raise Conflict("Projet modifié : recharge la révision")
        doc = current["document"]
        assets = store.assets(conn)
        validate(doc,assets)
        require_no_creative_use(conn,doc["asset_ids"])
        used = sorted({c["asset_id"] for t in doc["tracks"] for c in t["clips"]
                       if c["asset_id"] is not None})
        result = {}
        for aid in used:
            row = assets[aid]
            sha, suffix = row["sha256"], row["suffix"]
            require(isinstance(sha,str) and re.fullmatch(r"[a-f0-9]{64}",sha)
                    and suffix in MIME,"Catalogue de médias invalide")
            result[aid] = {"sha256":sha,"suffix":suffix,
                           "size":integer(row["size"],1,MAX_BYTES)}
        return {"schema":1,"id":pid,"revision":expected,"media":result}


def serve_project_media(handler,store,pid,revision,aid):
    from .stream import serve
    from .models import Missing
    manifest = media_manifest(store,pid,revision)
    if ident(aid) not in manifest["media"]:
        raise Missing("Média absent de cette révision")
    # Même port propriétaire et même vérification de l'identité du blob.
    # Le client recontrôle aussi la révision après le transfert.
    return serve(handler,store,aid)
