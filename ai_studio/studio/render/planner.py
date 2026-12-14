"""Plan immutable : uniquement des données validées, aucun chemin ou filtre utilisateur."""
import json

from ..models import TICKS, require, validate
from .profiles import profile

MAX_CLIPS = 24
MAX_DURATION = 600*TICKS
MAX_INPUT = 1024*1024*1024


def plan(document, assets, name):
    validate(document, assets)
    require(not document["archived"], "Projet archivé")
    clips = []
    end = 0
    for track in document["tracks"]:
        for clip in track["clips"]:
            end = max(end, clip["start"]+clip["duration"])
            if track["hidden"]:
                continue
            if track["type"] in ("text","subtitle"):
                clips.append({**clip,"kind":track["type"],"muted":True})
                continue
            asset = assets[clip["asset_id"]]
            if asset["kind"] == "audio" and track["muted"]:
                continue
            clips.append({**clip, "kind": asset["kind"], "muted": track["muted"],
                          "sha256": asset["sha256"], "suffix": asset["suffix"], "size": asset["size"]})
    require(0 < end <= MAX_DURATION, "Durée de rendu E1 : 0 à 10 minutes")
    require(0 < len(clips) <= MAX_CLIPS, "Rendu E1 : 1 à 24 clips actifs")
    unique = {c["asset_id"]: c for c in clips if c["asset_id"] is not None}
    require(sum(c["size"] for c in unique.values()) <= MAX_INPUT, "Sources du rendu hors quota")
    return {"version":document["schema_version"],"duration_ticks":end,"profile":name,"settings":profile(name, document["settings"]),
            "clips":clips}


def snapshot(store, pid, expected, name):
    with store.transaction() as conn:
        row = store.row(conn, pid)
        store._expect(row, expected)
        document = json.loads(store.revision(conn, pid, expected)["document"])
        assets=store.assets(conn)
        result=plan(document,assets,name)
        from ..automation_persistence import export_curves
        export_curves(conn,pid,expected,result["clips"],assets)
        from .visual_automation import validate_plan
        validate_plan(result)
        from .audio import automated_entries
        from .automation_audio import plan_audio
        entries=automated_entries(result)
        if entries:
            plan_audio([c for _,c in entries],result["duration_ticks"])
        from ..provenance import history
        from ..templates.models import ALLOWED_LICENSES
        versions={}
        for aid in sorted({c["asset_id"] for c in result["clips"] if c["asset_id"] is not None}):
            record=history(conn,aid)
            if record is not None:
                head=record["versions"][-1]
                require(head["license"]["status"] in ALLOWED_LICENSES,"Droits du média transféré insuffisants")
                versions[aid]=head["version"]
        if versions:
            result["license_versions"]=versions
        return result


def require_render_rights(conn,render_plan):
    """Les plans E1 existants sans provenance restent rétrocompatibles."""
    from ..provenance import history
    from ..templates.models import ALLOWED_LICENSES
    versions=render_plan.get("license_versions",{})
    require(isinstance(versions,dict),"Versions de droits E1 invalides")
    current={}
    for aid in {c["asset_id"] for c in render_plan["clips"] if c["asset_id"] is not None}:
        record=history(conn,aid)
        if record is not None:
            head=record["versions"][-1]
            require(head["license"]["status"] in ALLOWED_LICENSES,"Droits du média transféré insuffisants")
            current[aid]=head["version"]
    require(all(type(v) is int for v in versions.values()) and current==versions,
            "Version de licence E1 modifiée : nouvel export requis")
