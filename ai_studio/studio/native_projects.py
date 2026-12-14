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


def _projection(store,conn,current,*,all_assets=None):
    doc=current["document"]
    if all_assets is None:
        all_assets=store.assets(conn)
    validate(doc,all_assets)
    require_no_creative_use(conn,doc["asset_ids"])
    assets={}
    for aid in doc["asset_ids"]:
        a=all_assets[aid]
        assets[aid]={"kind":a["kind"],"duration_ticks":integer(a["duration_ticks"],0,MAX_TIME),
                     "filename":label(a["filename"],255)}
    return {"schema":1,"id":current["id"],"revision":current["revision"],"document":doc,"assets":assets}


def snapshot(store,pid):
    with store.transaction() as conn:
        return _projection(store,conn,store.current(conn,ident(pid)))


def monitor_snapshot(store,pid,previous_key=None,previous_curves=None):
    """One consistent read for the validated snapshot and automation state.

    Cache only curves for an unchanged revision and sidecar versions. Rights,
    document and media validation in the native projection remain unconditional.
    """
    from .automation_persistence import monitor_curve_token, _monitor_curves
    with store.transaction() as conn:
        current=store.current(conn,ident(pid))
        assets=store.assets(conn)
        snap=_projection(store,conn,current,all_assets=assets)
        key=(pid,snap["revision"],monitor_curve_token(conn,pid,snap["revision"]))
        if key==previous_key and previous_curves is not None:
            curves=previous_curves
        else:
            curves=_monitor_curves(conn,pid,snap["revision"],snap["document"],assets)
        return snap,key,curves


def save(store,pid,expected,document):
    """Adaptateur natif du journal existant ; projection dans la même transaction."""
    with store.transaction(True) as conn:
        row=store.row(conn,ident(pid))
        store._expect(row,expected)
        before=store.current(conn,pid)["document"]
        require(not before["archived"],"Projet archivé : lecture seule")
        require(isinstance(document,dict) and all(document.get(k)==before[k]
                for k in ("schema_version","name","archived","settings")),
                "Métadonnées du projet non éditables dans ce lot")
        # Même validateur, garde Creative et historique que le port React.
        return _projection(store,conn,store._change(conn,pid,expected,"save",document))


def history_page(store,pid,offset=""):
    require(isinstance(offset,str) and (offset=="" or re.fullmatch(r"[0-9]{1,7}",offset)),
            "Page invalide")
    start=integer(int(offset or "0"),0,MAX_OFFSET)
    with store.transaction() as conn:
        head=store.row(conn,ident(pid))["head"]
        rows=conn.execute("SELECT revision,kind,target,created FROM studio_revisions WHERE project_id=? "
                          "ORDER BY revision DESC LIMIT ? OFFSET ?",(pid,PAGE+1,start)).fetchall()
        return {"schema":1,"id":pid,"revision":head,"offset":start,
                "more":len(rows)>PAGE and start+PAGE<=MAX_OFFSET,
                "history":[dict(r) for r in rows[:PAGE]]}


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
