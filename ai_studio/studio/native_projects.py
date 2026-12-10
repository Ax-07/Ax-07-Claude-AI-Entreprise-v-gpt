"""08A.1 : projections propriétaires du store Studio, sans média ni mutation métier."""
import json
import re

from .models import ident, integer, label, require, validate, encode, MAX_TIME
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
