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
        return plan(document, store.assets(conn), name)
