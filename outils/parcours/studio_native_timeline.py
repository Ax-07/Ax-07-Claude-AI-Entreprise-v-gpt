"""Lot 04A : édition locale de fixtures, sans moteur ni accès aux projets."""
from __future__ import annotations

import argparse
from copy import deepcopy
import json
import math
from pathlib import Path
import sys
import time
import tempfile
import statistics
import uuid

# -I exclut le dépôt du sys.path : ajouter uniquement la racine connue.
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from ai_studio.studio.models import TICKS, new_document, validate, require, label
from ai_studio.studio.effects import DEFAULTS, validate_effects
from ai_studio.studio import automation_curves as ac
from ai_studio.studio import automation_proposals as ap
from ai_studio.studio import automation_agent_bridge as agent_bridge
from ai_studio.studio import agent_local_transport

TRANSFORM = ('scale', 'x', 'y', 'opacity')
TRANSFORM_DEFAULTS = {k: DEFAULTS[k] for k in TRANSFORM}
VISUAL_DEFAULTS = {**TRANSFORM_DEFAULTS, 'rotation': DEFAULTS['rotation']}
FADE_KEYS = {"video": ("video_in", "video_out"), "audio": ("audio_in", "audio_out")}

HISTORY_LIMIT = 40
MAX_TRACKS = 8
FRAME = TICKS // 30
HORIZON = 12 * TICKS
SNAP_DISTANCE = 3 * FRAME


def fixture():
    doc = new_document("Montage de démonstration")
    doc["schema_version"] = 2
    assets = {}
    for i, (kind, name) in enumerate((
        ("video", "Mire"), ("video", "Superposition"),
        ("audio", "Tonalité 440 Hz"), ("audio", "Tonalité 880 Hz")
    ), 1):
        aid = f"{i:032x}"
        assets[aid] = {"kind": kind, "duration_ticks": 6 * TICKS, "filename": name}
        doc["asset_ids"].append(aid)
        track = {"id": f"{10+i:032x}", "type": kind, "name": ("V" if kind == "video" else "A") + str((i-1)%2+1),
                 "locked": False, "muted": False, "hidden": False, "clips": [
                    {"id": f"{20+i:032x}", "asset_id": aid, "start": 2*TICKS if i%2 == 0 else 0,
                     "source_in": 0, "duration": (2 if i%2 == 0 else 6)*TICKS}]}
        if i == 2:
            track["clips"][0]["effects"] = {"scale": 35, "x": 28, "y": -22}
        doc["tracks"].append(track)
    doc["tracks"] = [doc["tracks"][i] for i in (1, 0, 3, 2)]
    return doc, assets


def quantize(value, frame=FRAME):
    require(type(value) is int, "Temps entier requis")
    return max(0, ((value + frame//2)//frame)*frame)


def gesture_report(samples):
    if not samples:
        return None
    ordered = sorted(samples)
    return {"count": len(ordered), "median_ms": round(statistics.median(ordered), 3),
            "max_ms": round(ordered[-1], 3)}


def fit_fades(clip, *, keep_in=True, keep_out=True):
    """Conserver les fondus des bords originaux ; borner aux images restantes."""
    effects = dict(clip.get("effects", {}))
    for a,b in FADE_KEYS.values():
        incoming = effects.get(a, 0)//FRAME if keep_in else 0
        outgoing = effects.get(b, 0)//FRAME if keep_out else 0
        count = max(0, clip["duration"]//FRAME)
        if incoming+outgoing > count:
            incoming = incoming*count//(incoming+outgoing)
            outgoing = count-incoming
        for key, value in ((a,incoming),(b,outgoing)):
            if value:
                effects[key] = value*FRAME
            else:
                effects.pop(key,None)
    if effects:
        clip["effects"] = effects
    else:
        clip.pop("effects", None)
    return clip


class Timeline:
    """Snapshots validés, commandes atomiques et révision locale monotone."""

    def __init__(self, doc, assets, *, automation_enabled=False):
        self.automation_enabled = automation_enabled
        self._doc = deepcopy(doc)
        self._assets = deepcopy(assets)
        self._past, self._future = [], []
        self.revision = 0
        self._validate(self._doc)
        # Ce POC refuse explicitement les documents hors de son périmètre.
        require(doc["settings"]["fps_num"] == 30 and doc["settings"]["fps_den"] == 1,
                "POC : 30 i/s uniquement")
        require(all(t["type"] in ("video", "audio") for t in doc["tracks"]),
                "POC : pistes vidéo/audio uniquement")
        require(all(a["kind"] in ("video", "audio") for a in assets.values()), "POC : médias vidéo/audio")

    @property
    def document(self):
        return deepcopy(self._doc)

    @property
    def can_undo(self):
        return bool(self._past)

    @property
    def can_redo(self):
        return bool(self._future)

    @property
    def cache_identity(self):
        return self.revision

    def _validate(self, doc):
        if self.automation_enabled and doc.get("schema_version") == 3:
            ac.validate_preview_document(doc, self._assets)
        else:
            validate(doc, self._assets)
        require(len(doc["tracks"]) <= MAX_TRACKS, "POC : huit pistes maximum")
        require(sum(len(t["clips"]) for t in doc["tracks"] if t["type"] == "video" and not t["hidden"]) <= 24,
                "POC : 24 clips vidéo visibles maximum")
        for t in doc["tracks"]:
            require(t["type"] in FADE_KEYS, "POC : pistes vidéo/audio uniquement")
            end = 0
            for c in sorted(t["clips"], key=lambda c: c["start"]):
                require(set(c.get("effects", {})) <= ((set(VISUAL_DEFAULTS) if t["type"] == "video" else set())
                        | set(FADE_KEYS[t["type"]])), "POC : transformations statiques et fondus uniquement")
                require(all(c.get("effects", {}).get(k,0)%FRAME == 0 for k in FADE_KEYS[t["type"]]),
                        "Fondu non aligné sur une image")
                require(all(point["offset"]%FRAME == 0 for curve in c.get("automation", {}).values()
                            for point in curve["points"]), "Point non aligné sur une image")
                require(c["start"] >= end, "Chevauchement sur cette piste")
                require(all(c[k] % FRAME == 0 for k in ("start", "source_in", "duration")),
                        "Clip non aligné sur une image")
                end = c["start"] + c["duration"]
                require(end <= HORIZON, "Limite du prototype : 12 secondes")

    def _find_track(self, doc, tid):
        t = next((t for t in doc["tracks"] if t["id"] == tid), None)
        require(t is not None, "Piste introuvable")
        return t

    def _track(self, doc, tid):
        t = self._find_track(doc, tid)
        require(not t["locked"], "Piste verrouillée")
        return t

    def add_track(self, kind):
        require(kind in ("video", "audio"), "Type de piste non pris en charge")
        doc = self.document
        prefix = "V" if kind == "video" else "A"
        names = {t["name"] for t in doc["tracks"]}
        number = 1
        while prefix+str(number) in names:
            number += 1
        tid = uuid.uuid4().hex
        t = {"id": tid, "type": kind, "name": prefix+str(number),
             "locked": False, "muted": False, "hidden": False, "clips": []}
        # Ajouter en haut de la famille de pistes, sans modifier l'ordre des autres.
        index = next((i for i, old in enumerate(doc["tracks"]) if old["type"] == kind),
                     0 if kind == "video" else len(doc["tracks"]))
        doc["tracks"].insert(index, t)
        self._commit(doc)
        return tid

    def rename_track(self, tid, name):
        doc = self.document
        self._track(doc, tid)["name"] = label(name)
        return self._commit(doc)

    def toggle_track(self, tid, field):
        doc = self.document
        t = self._find_track(doc, tid)
        require(field == "locked" or
                (field == "hidden" and t["type"] == "video") or
                (field == "muted" and t["type"] == "audio"), "Commande de piste incompatible")
        t[field] = not t[field]
        return self._commit(doc)

    def reorder_track(self, tid, direction):
        require(type(direction) is int and direction in (-1, 1), "Direction invalide")
        doc = self.document
        t = self._track(doc, tid)
        i = doc["tracks"].index(t)
        j = i+direction
        require(0 <= j < len(doc["tracks"]) and doc["tracks"][j]["type"] == t["type"],
                "Déplacement limité aux pistes de même type")
        require(not doc["tracks"][j]["locked"], "Piste voisine verrouillée")
        doc["tracks"][i], doc["tracks"][j] = doc["tracks"][j], doc["tracks"][i]
        return self._commit(doc)

    def remove_track(self, tid):
        doc = self.document
        t = self._track(doc, tid)
        require(not t["clips"], "Vider la piste avant de la supprimer")
        doc["tracks"].remove(t)
        return self._commit(doc)

    def _locate(self, doc, cid):
        for t in doc["tracks"]:
            for c in t["clips"]:
                if c["id"] == cid:
                    require(not t["locked"], "Piste verrouillée")
                    return t, c
        raise ValueError("Clip introuvable")

    def _commit(self, doc):
        require(not self._doc["archived"], "Projet archivé")
        self._validate(doc)
        if doc == self._doc:
            return False
        self._past.append(self._doc)
        self._past = self._past[-HISTORY_LIMIT:]
        self._doc = doc
        self._future.clear()
        self.revision += 1
        return True

    def snap(self, value, excluded=(), playhead=None, enabled=True):
        target = quantize(value)
        if not enabled:
            return target
        points = {0}
        if playhead is not None:
            points.add(quantize(playhead))
        for t in self._doc["tracks"]:
            for c in t["clips"]:
                if c["id"] not in excluded:
                    points.update((c["start"], c["start"]+c["duration"]))
        nearest = min(points, key=lambda x: (abs(x-target), x))
        return nearest if abs(nearest-target) <= SNAP_DISTANCE else target

    def move(self, ids, delta, destination=None, *, magnet=True, playhead=None, overwrite=False):
        require(ids and len(ids) == len(set(ids)), "Sélection invalide")
        require(type(delta) is int, "Déplacement entier requis")
        doc = self.document
        found = [self._locate(doc, cid) for cid in ids]
        require(destination is None or len(found) == 1, "Changement de piste : un clip à la fois")
        require(not overwrite or len(found) == 1, "Écrasement : un clip à la fois")
        anchor = min(c["start"] for _, c in found)
        shift = self.snap(anchor+delta, ids, playhead, magnet)-anchor
        if shift == 0 and (destination is None or all(t["id"] == destination for t, _ in found)):
            require(not doc["archived"], "Projet archivé")
            return False
        for t, c in found:
            t["clips"].remove(c)
        for t, c in found:
            c["start"] += shift
            dest = t if destination is None else self._track(doc, destination)
            if overwrite:
                require(t["type"] == dest["type"], "Piste incompatible")
                start, end = c["start"], c["start"]+c["duration"]
                require(0 <= start < end <= HORIZON, "Montage hors limites")
                dest["clips"] = self.overwrite_interval(dest["clips"], start, end)
            dest["clips"].append(c)
            if overwrite:
                dest["clips"].sort(key=lambda clip: clip["start"])
        return self._commit(doc)

    @staticmethod
    def overwrite_interval(clips, start, end):
        """Soustraire [start,end) aux clips existants, sans ripple ni perte de source."""
        result = []
        for clip in clips:
            a = clip["start"]
            b = a+clip["duration"]
            if b <= start or a >= end:
                result.append(clip)
                continue
            left = a < start
            if left:
                result.append(ac.reframe_clip_automation(clip, fit_fades(
                    {**clip, "duration": start-a}, keep_out=False)))
            if b > end:
                result.append(ac.reframe_clip_automation(clip, fit_fades(
                    {**clip, "id": uuid.uuid4().hex if left else clip["id"],
                     "start": end, "source_in": clip["source_in"]+end-a,
                     "duration": b-end}, keep_in=False)))
        return result

    def copy_clips(self, ids):
        require(ids and len(ids) == len(set(ids)), "Sélection invalide")
        found = [(t, c) for t in self._doc["tracks"] for c in t["clips"] if c["id"] in ids]
        require(len(found) == len(ids), "Clip introuvable")
        return [(t["id"], t["type"], deepcopy(c)) for t, c in found]

    def paste_clips(self, copied, position, destination=None, *, overwrite=False, protect_ids=()):
        """Snapshot local ; collage atomique à partir de la première position."""
        require(copied, "Presse-papiers vide")
        doc = self.document
        require(destination is None or len({tid for tid, _, _ in copied}) == 1,
                "Collage sur une autre piste : sélection d'une seule piste")
        anchor = min(c["start"] for _, _, c in copied)
        shift = quantize(position)-anchor
        incoming = {}
        ids = []
        for tid, kind, source in copied:
            dest = self._track(doc, destination or tid)
            require(dest["type"] == kind, "Piste incompatible")
            clip = deepcopy(source)
            clip["id"] = uuid.uuid4().hex
            clip["start"] += shift
            require(0 <= clip["start"] and clip["start"]+clip["duration"] <= HORIZON,
                    "Montage hors limites")
            incoming.setdefault(dest["id"], []).append(clip)
            ids.append(clip["id"])
        for tid, clips in incoming.items():
            dest = self._track(doc, tid)
            clips.sort(key=lambda c: c["start"])
            for left, right in zip(clips, clips[1:]):
                require(left["start"]+left["duration"] <= right["start"],
                        "Chevauchement entre les copies")
            for c in clips:
                a, b = c["start"], c["start"]+c["duration"]
                require(not any(o["id"] in protect_ids and a < o["start"]+o["duration"]
                                and o["start"] < b for o in dest["clips"]),
                        "La copie recouvrirait son original")
                if overwrite:
                    dest["clips"] = self.overwrite_interval(dest["clips"], a, b)
                dest["clips"].append(c)
            dest["clips"].sort(key=lambda c: c["start"])
        if any(c.get("automation") for _, _, c in copied):
            require(self.automation_enabled, "Automation non disponible dans ce mode")
            doc["schema_version"] = 3
        elif any(c.get("effects") for _, _, c in copied):
            doc["schema_version"] = max(doc["schema_version"], 2)
        self._commit(doc)
        return ids

    def duplicate_clips(self, ids, *, overwrite=False):
        copied = self.copy_clips(ids)
        end = max(c["start"]+c["duration"] for _, _, c in copied)
        return self.paste_clips(copied, end, overwrite=overwrite, protect_ids=ids)

    def paste_properties(self, copied, ids):
        require(len(copied) == 1, "Copier un seul clip pour coller ses propriétés")
        require(ids and len(ids) == len(set(ids)), "Sélection invalide")
        _, kind, source = copied[0]
        require(kind == "video", "Propriétés vidéo uniquement")
        doc = self.document
        for cid in ids:
            track, clip = self._locate(doc, cid)
            require(track["type"] == kind, "Piste incompatible")
            if source.get("effects"):
                clip["effects"] = deepcopy(source["effects"])
                fit_fades(clip)
                doc["schema_version"] = max(doc["schema_version"], 2)
            else:
                clip.pop("effects", None)
            if source.get("automation"):
                require(self.automation_enabled, "Automation non disponible dans ce mode")
                clip["automation"] = ac.slice_envelopes(source["automation"], source["duration"],
                                                        0, clip["duration"])
                doc["schema_version"] = 3
            else:
                clip.pop("automation", None)
        return self._commit(doc)

    def set_envelope(self, cid, parameter, curve):
        require(self.automation_enabled, "Automation non disponible dans ce mode")
        doc = self.document
        # Supprimer une courbe absente ne doit pas migrer le document.
        _, clip = self._locate(doc, cid)
        require(not doc["archived"], "Projet archivé")
        require(isinstance(parameter,str) and parameter in ac.BOUNDS, "Paramètre inconnu")
        if curve is None and parameter not in clip.get("automation", {}):
            return False
        doc["schema_version"] = 3
        return self._commit(ac.replace_envelope(doc, self._assets, cid, parameter, curve))

    def automation_proposal_context(self, selected):
        require(self.automation_enabled,"Automation non disponible dans ce mode")
        return ap.provider_context(self.document,self._assets,selected,frame_ticks=FRAME)

    def prepare_automation_proposal(self, selected, plan):
        require(self.automation_enabled,"Automation non disponible dans ce mode")
        proposal = ap.prepare(self.document,self._assets,selected,self.revision,plan,frame_ticks=FRAME)
        self._validate(ap.candidate_document(proposal))
        return proposal

    def apply_automation_proposal(self, selected, proposal, *, approved=False):
        require(self.automation_enabled,"Automation non disponible dans ce mode")
        candidate = ap.accept(self.document,self._assets,selected,self.revision,proposal,
                              frame_ticks=FRAME,approved=approved)
        return self._commit(candidate)

    def monitor_transform(self, cid, head, changes):
        """Modifier uniquement les axes manipulés, dans une seule révision."""
        doc = self.document
        track, clip = self._locate(doc, cid)
        require(track["type"] == "video" and not track["hidden"], "Clip vidéo visible requis")
        require(not doc["archived"], "Projet archivé")
        require(type(head) is int and head%FRAME == 0 and
                clip["start"] <= head < clip["start"]+clip["duration"], "Tête hors du clip")
        require(isinstance(changes,dict) and set(changes) <= {"x","y","scale"},
                "Transformation du moniteur invalide")
        offset = head-clip["start"]
        for param,value in changes.items():
            lo,hi = ac.BOUNDS[param]
            require(type(value) is int and lo <= value <= hi, "Valeur de transformation invalide")
            if ac.effective_value(clip,param,offset) == value:
                continue
            curve = clip.get("automation",{}).get(param)
            if curve is None:
                fx = clip.setdefault("effects",{})
                if value == VISUAL_DEFAULTS[param]:
                    fx.pop(param,None)
                else:
                    fx[param] = value
                if not fx:
                    clip.pop("effects",None)
                doc["schema_version"] = max(doc["schema_version"],2)
                continue
            # Même politique que l'éditeur de points : mode hérité à l'insertion,
            # poignées de valeur déplacées avec un point existant.
            points = curve["points"]
            mode = curve["interpolation"]
            index = next((i for i,p in enumerate(points) if p["offset"]>=offset),len(points))
            v = value*ac.UNIT
            if index < len(points) and points[index]["offset"] == offset:
                point = points[index]
                delta = v-point["value"]
                point["value"] = v
                if mode in ("mixed","bezier"):
                    for k in ("in_value","out_value"):
                        point[k] = max(lo*ac.UNIT,min(hi*ac.UNIT,point[k]+delta))
            else:
                point = {"offset":offset,"value":v}
                if mode in ("mixed","bezier"):
                    point.update(in_value=v,out_value=v)
                if mode == "mixed":
                    point["segment"] = points[index-1]["segment"] if 0 < index < len(points) else "linear"
                points.insert(index,point)
                # Borner les seules nouvelles poignées ; ne pas déplacer les
                # contrôles des points voisins.
                if index and ac.segment_mode(curve,points[index-1]) == "bezier":
                    limit=ac.HANDLE_UNIT-points[index-1].get("out_time",ac.DEFAULT_HANDLE)
                    if limit < ac.DEFAULT_HANDLE:
                        point["in_time"]=limit
                if index+1<len(points) and ac.segment_mode(curve,point) == "bezier":
                    limit=ac.HANDLE_UNIT-points[index+1].get("in_time",ac.DEFAULT_HANDLE)
                    if limit < ac.DEFAULT_HANDLE:
                        point["out_time"]=limit
        return self._commit(doc)

    def transform(self, cid, effects):
        doc = self.document
        track, clip = self._locate(doc, cid)
        require(track["type"] == "video", "Sélectionner un clip vidéo")
        require(isinstance(effects, dict) and set(effects) in (set(TRANSFORM), set(VISUAL_DEFAULTS)),
                "Propriétés de transformation invalides")
        effects = {"rotation": clip.get("effects", {}).get("rotation", 0), **effects}
        validate_effects(effects, clip["duration"], "video")
        doc["schema_version"] = max(doc["schema_version"], 2)
        preserved = {k: v for k,v in clip.get("effects", {}).items() if k in FADE_KEYS["video"]}
        clip["effects"] = {**preserved, **{k: v for k, v in effects.items() if v != VISUAL_DEFAULTS[k]}}
        if not clip["effects"]:
            del clip["effects"]
        return self._commit(doc)

    def set_fades(self, cid, incoming, outgoing):
        doc = self.document
        track, clip = self._locate(doc, cid)
        require(type(incoming) is int and type(outgoing) is int and
                incoming >= 0 and outgoing >= 0 and incoming%FRAME == 0 and outgoing%FRAME == 0,
                "Fondus : durée entière en images requise")
        a,b = FADE_KEYS[track["type"]]
        effects = {**clip.get("effects", {}), a:incoming, b:outgoing}
        validate_effects(effects, clip["duration"], track["type"])
        doc["schema_version"] = max(doc["schema_version"], 2)
        clip["effects"] = {k:v for k,v in effects.items() if v != DEFAULTS[k]}
        if not clip["effects"]:
            del clip["effects"]
        return self._commit(doc)

    def trim(self, cid, edge, position, *, magnet=True, playhead=None):
        doc = self.document
        track, c = self._locate(doc, cid)
        original = deepcopy(c)
        pos = self.snap(position, (cid,), playhead, magnet)
        if edge == "left":
            delta = pos-c["start"]
            c["start"] = pos
            c["source_in"] += delta
            c["duration"] -= delta
        elif edge == "right":
            c["duration"] = pos-c["start"]
        else:
            raise ValueError("Bord inconnu")
        fit_fades(c)
        if original.get("automation"):
            track["clips"][track["clips"].index(c)] = ac.reframe_clip_automation(original, c)
        return self._commit(doc)

    def split(self, cid, position):
        doc = self.document
        t, c = self._locate(doc, cid)
        pos = quantize(position)
        delta = pos-c["start"]
        require(0 < delta < c["duration"], "Place la tête à l'intérieur du clip")
        right = {**c, "id": uuid.uuid4().hex, "start": pos,
                 "source_in": c["source_in"]+delta, "duration": c["duration"]-delta}
        original = deepcopy(c)
        c["duration"] = delta
        fit_fades(c, keep_out=False)
        fit_fades(right, keep_in=False)
        t["clips"][t["clips"].index(c)] = ac.reframe_clip_automation(original, c)
        t["clips"].append(ac.reframe_clip_automation(original, right))
        self._commit(doc)
        return right["id"]

    def delete(self, ids):
        require(ids and len(ids) == len(set(ids)), "Sélection invalide")
        doc = self.document
        for cid in ids:
            t, c = self._locate(doc, cid)
            t["clips"].remove(c)
        return self._commit(doc)

    def undo(self):
        if not self._past:
            return False
        self._future.append(self._doc)
        self._doc = self._past.pop()
        self.revision += 1
        return True

    def redo(self):
        if not self._future:
            return False
        self._past.append(self._doc)
        self._doc = self._future.pop()
        self.revision += 1
        return True


class AutomationReview:
    """Cycle de vie local : simulation ou réponse texte importée."""
    def __init__(self):
        self.pending = None
        self.reset("idle","")

    @property
    def view(self):
        return deepcopy(self._view)

    def reset(self,state,message):
        self.pending = None
        self._view = {"state":state,"message":message,"revision":-1,"rows":[],"skipped":0,
                      "source":"","replaced":0}

    def present(self,model,selection,assets,proposal,source):
        self.reset("idle","")
        model._validate(ap.candidate_document(proposal))
        doc = model.document
        index = {c["id"]:(track,c) for track in doc["tracks"] for c in track["clips"]}
        rows = []
        for change in ap.review(proposal):
            track,clip = index[change["clip_id"]]
            param = change["parameter"]
            curve = change["after"]
            lo,hi = ac.BOUNDS[param]
            rows.append({"clip_id":clip["id"],"clip_name":assets[clip["asset_id"]]["filename"],
                         "track_name":track["name"],"parameter":param,
                         "duration":clip["duration"],"min":lo,"max":hi,
                         "before":float(ac.effective_value(clip,param,0)),
                         "before_curve":deepcopy(change["before"]),
                         "curve":deepcopy(curve),"points":deepcopy(curve["points"]),
                         "operation":change["operation"]})
        self.pending = proposal
        self._view = {"state":"ready","message":"Vérifie les courbes avant de les appliquer.",
                      "revision":proposal.revision,"rows":rows,"source":source,
                      "replaced":sum(row["operation"]=="replace_envelope" for row in rows),
                      "skipped":len(selection)-len({row["clip_id"] for row in rows})}
        return True

    def prepare(self,model,selection,assets):
        self.reset("idle","")
        try:
            context = model.automation_proposal_context(selection)
            plan = ap.simulate_plan(context)
            if not plan["operations"]:
                self.reset("empty","Aucune nouvelle courbe possible sur cette sélection : courbe existante, limite ou clip trop court.")
                return False
            proposal = model.prepare_automation_proposal(selection,plan)
            return self.present(model,selection,assets,proposal,"demo")
        except ValueError as exc:
            self.reset("error",str(exc))
            return False

    def invalidate(self,model,selection):
        if self.pending is not None and (model.revision != self.pending.revision
                or tuple(sorted(selection)) != self.pending.selection):
            self.reset("stale","Montage ou sélection modifié : génère une nouvelle proposition.")
            return True
        return False

    def reject(self):
        if self.pending is None:
            return False
        self.reset("rejected","Proposition refusée · montage inchangé.")
        return True

    def accept(self,model,selection):
        require(self.pending is not None,"Aucune proposition à accepter")
        proposal = self.pending
        # Une décision consomme la proposition, même si sa validation échoue.
        self.reset("idle","")
        try:
            changed = model.apply_automation_proposal(selection,proposal,approved=True)
            require(changed,"Proposition sans modification")
        except ValueError as exc:
            self.reset("error",str(exc))
            raise
        self.reset("accepted","Automations appliquées · Ctrl+Z pour annuler.")
        return True


class AgentHandoff:
    """Une demande à la fois, sans transport : le propriétaire transporte le texte."""
    def __init__(self):
        self.clear()

    def clear(self,message=""):
        self.request=None
        self.message=message

    def prepare(self,model,selection,assets,instruction):
        self.clear()
        try:
            require(model.automation_enabled,"Automation non disponible")
            self.request=agent_bridge.build_request(model.document,assets,selection,
                                                      model.revision,instruction,frame_ticks=FRAME)
            self.message="Demande prête à copier dans une tâche texte bornée."
            return True
        except ValueError as exc:
            self.message=str(exc)
            return False

    def invalidate(self,model,selection):
        if self.request is not None and (model.revision!=self.request.revision or
                tuple(sorted(selection))!=self.request.selection):
            self.clear("Montage ou sélection modifié : générer une nouvelle demande.")
            return True
        return False

    def receive(self,model,selection,assets,text,review,*,source="imported"):
        try:
            require(self.request is not None,"Générer d'abord la demande")
            normalizations=[]
            proposal=agent_bridge.prepare_reply(model.document,assets,selection,model.revision,
                                                self.request,text,frame_ticks=FRAME,normalizations=normalizations)
            if proposal is None:
                self.clear("La réponse ne contient aucune automation applicable.")
                return False
            review.present(model,selection,assets,proposal,source)
            if normalizations and normalizations[0]:
                review._view["message"] += (" · %d poignée(s) d'extrémité inutilisée(s) complétée(s) "
                                            "sans modifier la courbe." % normalizations[0])
            self.clear("Réponse validée")
            return True
        except ValueError as exc:
            self.message=str(exc)
            return False


def gui(smoke=False, av_factory=None, automation_edit=False, export_factory=None):
    # v3 réservé aux fixtures ; le lanceur audiovisuel 07D sait rendre les enveloppes.
    from PySide6.QtCore import QObject, Property, Signal, Slot, QUrl, QTimer, QPoint, QPointF, Qt
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtQuick import QQuickItem
    from PySide6.QtTest import QTest
    from PySide6.QtQuickControls2 import QQuickStyle
    from shiboken6 import delete
    from concurrent.futures import ThreadPoolExecutor

    class Bridge(QObject):
        changed = Signal()
        rowsChanged = Signal()
        headChanged = Signal()
        selectionChanged = Signal()
        inspectorChanged = Signal()
        monitorChanged = Signal()
        clipboardChanged = Signal()
        proposalChanged = Signal()
        handoffChanged = Signal()
        transportChanged = Signal()
        taskChanged = Signal()
        def __init__(self):
            super().__init__()
            doc, self.assets = fixture()
            self.model = Timeline(doc, self.assets, automation_enabled=automation_edit)
            self.selection = []
            self.clipboard = []
            self.head = 0
            self.message = "Sélectionne un clip, puis déplace-le ou rogne ses bords."
            self.magnet = True
            self._rows = self.build_rows()
            self.row_updates = 0
            self.commit_times = []
            self.drag_reports = []
            self.av = None
            self.monitor_gesture = None
            self.automation_review = AutomationReview()
            self.agent_handoff = AgentHandoff()
            self._agent_session = None
            self._transport_future = None
            self._transport_message = "Non connecté · aucun appel IA."
            self._transport_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="studio-local-session")
            self._transport_timer = QTimer(self)
            self._transport_timer.setInterval(50)
            self._transport_timer.timeout.connect(self._finish_transport)
            self._task_future = None
            self._task_action = ""
            self._task_request = None
            self._task_record = None
            self._task_created = False
            self._task_executed = False
            self._task_preview_verified = False
            self._task_message = ""
            self._task_timer = QTimer(self)
            self._task_timer.setInterval(50)
            self._task_timer.timeout.connect(self._finish_task)
            self.changed.connect(self.invalidate_proposal)
            self.selectionChanged.connect(self.invalidate_proposal)
            self.inspectorChanged.connect(self.monitorChanged.emit)
            self.headChanged.connect(self.monitorChanged.emit)

        def build_rows(self):
            rows = self.model.document["tracks"]
            for t in rows:
                for c in t["clips"]:
                    c["label"] = self.assets[c["asset_id"]]["filename"]
            return rows

        @Property(bool, constant=True)
        def automationAvailable(self):
            return automation_edit

        @Property("QVariantMap", notify=proposalChanged)
        def proposalReview(self):
            return self.automation_review.view

        def invalidate_proposal(self):
            if self.automation_review.invalidate(self.model,self.selection):
                self.proposalChanged.emit()
            if self.agent_handoff.invalidate(self.model,self.selection):
                self._reset_task()
                self.handoffChanged.emit()

        @Property(bool,notify=transportChanged)
        def transportBusy(self):
            return self._transport_future is not None

        @Property(bool,notify=transportChanged)
        def transportConnected(self):
            return self._agent_session is not None

        @Property(str,notify=transportChanged)
        def transportMessage(self):
            return self._transport_message

        @Property("QVariantList",notify=transportChanged)
        def transportAgents(self):
            return ([{"id": aid, "title": title} for aid,title in self._agent_session.agents]
                    if self._agent_session is not None else [])

        def _start_transport(self, action, *args):
            if self.transportBusy or self.taskBusy or not automation_edit:
                return
            self._agent_session = None
            self._transport_message = "Vérification du serveur local…"
            self._transport_future = self._transport_executor.submit(action,*args)
            self._transport_timer.start()
            self.transportChanged.emit()

        def _finish_transport(self):
            future = self._transport_future
            if future is None or not future.done():
                return
            self._transport_timer.stop()
            self._transport_future = None
            try:
                self._agent_session = future.result()
                self._transport_message = ("Session vérifiée · %d agents."
                                           % len(self._agent_session.agents))
            except agent_local_transport.TransportError as exc:
                self._transport_message = str(exc)
            except Exception:
                self._transport_message = "Connexion locale impossible."
            self.transportChanged.emit()

        @Slot(str)
        def connectAgentTransport(self, link):
            if self.transportBusy or self.transportConnected or not automation_edit:
                return
            try:
                agent_local_transport.parse_link(link)
            except agent_local_transport.TransportError as exc:
                self._transport_message = str(exc)
                self.transportChanged.emit()
                return
            self._start_transport(agent_local_transport.connect,link)

        @Slot()
        def checkAgentTransport(self):
            if self._agent_session is not None and not self.transportBusy:
                self._start_transport(self._agent_session.check)

        @Slot()
        def forgetAgentTransport(self):
            if not self.transportBusy and not self.taskBusy:
                self._agent_session = None
                self._transport_message = "Session oubliée dans le Studio."
                self.transportChanged.emit()

        def closeAgentTransport(self):
            self._transport_timer.stop()
            self._task_timer.stop()
            self._transport_executor.shutdown(wait=True,cancel_futures=True)
            self._transport_future = None
            self._task_future = None
            self._agent_session = None

        def _reset_task(self):
            # Une réponse tardive ne peut pas être rattachée à une autre demande.
            self._task_request = None
            self._task_record = None
            self._task_created = False
            self._task_executed = False
            self._task_preview_verified = False
            self._task_message = ""
            self.taskChanged.emit()

        def _current_task_request(self):
            req = self.agent_handoff.request
            if (req is None or self.model.revision != req.revision
                    or tuple(sorted(self.selection)) != req.selection):
                return None
            return req

        @Property(bool,notify=taskChanged)
        def taskBusy(self):
            return self._task_future is not None

        @Property("QVariantMap",notify=taskChanged)
        def taskView(self):
            rec = self._task_record
            req = self._current_task_request()
            bound = req is not None and req is self._task_request
            return {"created":self._task_created, "executed":self._task_executed,
                    "message":self._task_message,
                    "title":("Studio automation "+req.request_id) if req else "",
                    "prompt":req.prompt if req else "",
                    "id":str(rec.id) if rec and bound else "",
                    "status":rec.status if rec and bound else "",
                    "outcome":rec.outcome if rec and bound else "",
                    "agent":rec.intent.agent if rec and bound else "",
                    "provider":rec.provider if rec and bound else "",
                    "model":rec.model if rec and bound else "",
                    "estimate":str(rec.estimated_usd) if rec and bound and rec.estimated_usd is not None else "indisponible",
                    "cap":str(rec.task_cap_usd) if rec and bound and rec.task_cap_usd is not None else "indisponible",
                    "cost":str(rec.cost_usd) if rec and bound else "",
                    "credential":bool(rec and bound and rec.credential_present),
                    "canExecute":bool(rec and bound and rec.can_execute and self._task_preview_verified and not self._task_executed),
                    "canCopy":bool(rec and bound and rec.result_ready),
                    "canReview":bool(rec and bound and rec.result_ready and self._task_preview_verified)}

        def _start_task(self, action, fn, *args, **kwargs):
            self._task_action = action
            self._task_preview_verified = False
            self._task_future = self._transport_executor.submit(fn,*args,**kwargs)
            self._task_timer.start()
            self.taskChanged.emit()

        def _finish_task(self):
            future = self._task_future
            if future is None or not future.done():
                return
            self._task_timer.stop()
            self._task_future = None
            if self._task_request is None or self._current_task_request() is not self._task_request:
                self._task_message = "Demande obsolète. Vérifie les tâches et dépenses sur le serveur."
                self.taskChanged.emit()
                return
            try:
                self._task_record = future.result()
                self._task_preview_verified = True
                rec = self._task_record
                self._task_message = ("Tâche #%s · %s. Aucun rejeu automatique." % (rec.id,rec.status)
                                      if self._task_action != "create" else
                                      "Tâche #%s enregistrée localement. Aucun appel IA." % rec.id)
            except agent_local_transport.TransportError as exc:
                self._task_message = str(exc)
                if self._task_action in ("create","execute"):
                    self._task_message += " Vérifie la tâche et les dépenses avant toute nouvelle demande. Aucun rejeu."
            except Exception:
                self._task_message = "État non confirmé. Vérifie les tâches et dépenses. Aucun rejeu."
            self.taskChanged.emit()

        @Slot(str)
        def createAgentTask(self, agent):
            req = self._current_task_request()
            if (req is None or self._agent_session is None or self.transportBusy or self.taskBusy
                    or self._task_created):
                return
            try:
                intent = agent_local_transport.TaskIntent.from_request(req,agent)
                require(agent in {a[0] for a in self._agent_session.agents},"Agent inconnu")
            except ValueError as exc:
                self._task_message = str(exc)
                self.taskChanged.emit()
                return
            self._task_request = req
            self._task_created = True
            self._task_message = "Enregistrement local de la demande…"
            self._start_task("create",self._agent_session.create_task,intent)

        @Slot(str,bool)
        def executeAgentTask(self, budget, confirmed):
            rec = self._task_record
            if (self._current_task_request() is None or self._current_task_request() is not self._task_request
                    or rec is None or self._agent_session is None or self.transportBusy or self.taskBusy
                    or self._task_executed or not rec.can_execute or not self._task_preview_verified or confirmed is not True):
                return
            try:
                micros = agent_local_transport.budget_micros(budget)
            except ValueError as exc:
                self._task_message = str(exc)
                self.taskChanged.emit()
                return
            self._task_executed = True
            self._task_message = "Exécution demandée au serveur. Ne pas relancer."
            self._start_task("execute",self._agent_session.execute_task,rec,micros,confirmed=True)

        @Slot()
        def refreshAgentTask(self):
            if (self._current_task_request() is None or self._current_task_request() is not self._task_request
                    or self._task_record is None or self._agent_session is None or self.transportBusy or self.taskBusy):
                return
            self._task_message = "Lecture de la tâche enregistrée…"
            self._start_task("read",self._agent_session.read_task,self._task_record)

        @Slot()
        def copyAgentTaskResult(self):
            rec = self._task_record
            if (not self.taskBusy and rec is not None and self._current_task_request() is not None
                    and self._current_task_request() is self._task_request and rec.result_ready):
                QGuiApplication.clipboard().setText(rec.result)
                self._task_message = "Résultat copié. Colle-le dans Réponse JSON et vérifie-le."
                self.taskChanged.emit()

        @Slot(result=bool)
        def reviewAgentTaskResult(self):
            rec = self._task_record
            req = self._current_task_request()
            if (self.taskBusy or self.transportBusy or not self._task_preview_verified
                    or rec is None or req is None or req is not self._task_request
                    or not rec.result_ready or rec.intent.request_id != req.request_id
                    or rec.intent.prompt != req.prompt):
                return False
            ok = self.agent_handoff.receive(self.model,self.selection,self.assets,rec.result,
                                            self.automation_review,source="server")
            if self.agent_handoff.request is None:
                message = self.agent_handoff.message
                self._reset_task()
                self._task_message = message
            elif not ok:
                self._task_message = self.agent_handoff.message
            self.taskChanged.emit()
            self.handoffChanged.emit()
            self.proposalChanged.emit()
            return ok

        @Property(bool,notify=handoffChanged)
        def handoffReady(self):
            return self.agent_handoff.request is not None

        @Property(str,notify=handoffChanged)
        def handoffMessage(self):
            return self.agent_handoff.message

        @Slot(str)
        def prepareAgentRequest(self,instruction):
            if self.taskBusy:
                return
            self.pausePreview()
            self._reset_task()
            self.automation_review.reset("idle","")
            self.proposalChanged.emit()
            self.agent_handoff.prepare(self.model,self.selection,self.assets,instruction)
            self.handoffChanged.emit()
            self.taskChanged.emit()

        @Slot()
        def copyAgentRequest(self):
            if self.agent_handoff.request is not None:
                QGuiApplication.clipboard().setText(self.agent_handoff.request.prompt)
                self.agent_handoff.message="Demande copiée. Aucun envoi automatique."
                self.handoffChanged.emit()

        @Slot(str,result=bool)
        def receiveAgentReply(self,text):
            if self.taskBusy:
                return False
            ok=self.agent_handoff.receive(self.model,self.selection,self.assets,text,self.automation_review)
            if self.agent_handoff.request is None:
                self._reset_task()
            self.handoffChanged.emit()
            self.proposalChanged.emit()
            return ok

        @Slot()
        def clearAgentRequest(self):
            if self.taskBusy:
                return
            self.agent_handoff.clear()
            self._reset_task()
            self.handoffChanged.emit()

        @Slot()
        def prepareAutomationProposal(self):
            if self.av is not None:
                self.av.pause()
            self.automation_review.prepare(self.model,self.selection,self.assets)
            self.proposalChanged.emit()

        @Slot(result=bool)
        def acceptAutomationProposal(self):
            if self.automation_review.pending is None:
                return False
            def action():
                self.automation_review.accept(self.model,self.selection)
            self.apply(action)
            self.proposalChanged.emit()
            if self.automation_review.view["state"] == "accepted":
                self.message = self.automation_review.view["message"]
                self.changed.emit()
                return True
            return False

        @Slot()
        def rejectAutomationProposal(self):
            if self.automation_review.reject():
                self.message = self.automation_review.view["message"]
                self.proposalChanged.emit()
                self.changed.emit()

        @Slot(str, str, str, int)
        def setEnvelope(self, cid, parameter, payload, expected_revision):
            def action():
                require(self.model.revision == expected_revision, "Courbe obsolète")
                require(len(payload) <= 12000, "Courbe trop volumineuse")
                self.model.set_envelope(cid, parameter, json.loads(payload))
            self.apply(action)

        @Slot(str, str, result=bool)
        def beginEnvelopePreview(self, cid, parameter):
            if self.av is None or parameter not in ac.VISUAL:
                return False
            self.av.pause()
            for track in self._rows:
                for clip in track["clips"]:
                    if clip["id"] == cid and track["type"] == "video" and not track["hidden"] and not track["locked"]:
                        offset = self.head-clip["start"]
                        if 0 <= offset < clip["duration"]:
                            values = [float(ac.effective_value(clip,k,offset)) for k in TRANSFORM]
                            return self.av.begin_transform(cid,*values)
            return False

        @Slot(str, str, str)
        def previewEnvelope(self,cid,parameter,payload):
            if self.av is None or self.av.transform_target is None or self.av.transform_target[2] != cid:
                return
            try:
                require(parameter in ac.VISUAL and len(payload)<=12000,"Courbe invalide")
                curve = json.loads(payload)
                for track in self._rows:
                    for clip in track["clips"]:
                        if clip["id"] == cid:
                            offset=self.head-clip["start"]
                            ac.validate_envelopes({parameter:curve},clip["duration"],ac.VISUAL)
                            values={k:float(ac.effective_value(clip,k,offset)) for k in TRANSFORM}
                            values[parameter]=float(ac.evaluate(curve,offset)/ac.UNIT)
                            self.av.update_transform(*(values[k] for k in TRANSFORM))
                            return
            except ValueError:
                self.av.end_transform()

        @Slot()
        def endEnvelopePreview(self):
            if self.av is not None:
                self.av.end_transform()

        @Property("QVariantList", notify=rowsChanged)
        def rows(self):
            return self._rows

        @Property("QVariantList", notify=selectionChanged)
        def selectedIds(self):
            return list(self.selection)

        @Property(int, notify=changed)
        def revision(self):
            return self.model.revision

        @Property(int, constant=True)
        def horizonTicks(self):
            return HORIZON

        @Property(int, notify=headChanged)
        def playhead(self):
            return self.head

        @Property(str, notify=changed)
        def status(self):
            return self.message

        @Property(int, notify=selectionChanged)
        def selectionCount(self):
            return len(self.selection)

        @Property(bool, notify=changed)
        def canUndo(self):
            return self.model.can_undo

        @Property(bool, notify=changed)
        def canRedo(self):
            return self.model.can_redo

        def apply(self, command):
            start = time.perf_counter()
            revision = self.model.revision
            old_selection = list(self.selection)
            try:
                command()
                if self.model.revision != revision:
                    self._rows = self.build_rows()
                    ids = {c["id"] for t in self._rows for c in t["clips"]}
                    self.selection = [cid for cid in self.selection if cid in ids]
                    self.row_updates += 1
                    self.rowsChanged.emit()
                    if self.av is not None:
                        self.av.load(self.model.revision, self.model.document, self.head)
                self.message = "Document valide · révision locale " + str(self.model.revision)
            except ValueError as exc:
                self.message = str(exc)
            if self.selection != old_selection:
                self.selectionChanged.emit()
            self.inspectorChanged.emit()
            self.changed.emit()
            self.commit_times.append((time.perf_counter() - start) * 1000)

        @Slot(int, float, float)
        def reportDrag(self, events, elapsed, max_gap):
            self.drag_reports.append({"events": events, "elapsed_ms": round(elapsed, 2),
                                      "max_event_gap_ms": round(max_gap, 2)})

        @Slot(str, bool)
        def select(self, cid, additive):
            old = list(self.selection)
            if additive:
                if cid in self.selection:
                    self.selection.remove(cid)
                else:
                    self.selection.append(cid)
            elif cid not in self.selection or len(self.selection) != 1:
                self.selection = [cid]
            if self.selection != old:
                self.selectionChanged.emit()
                self.inspectorChanged.emit()

        @Slot(int)
        def seek(self, pos):
            next_head = min(HORIZON, quantize(pos))
            if next_head != self.head:
                self.head = next_head
                self.headChanged.emit()
            if self.av is not None:
                self.av.seek(next_head)

        def from_transport(self, pos):
            if pos != self.head:
                self.head = pos
                self.headChanged.emit()

        @Slot(int)
        def beginScrub(self, pos):
            if self.av is not None:
                self.av.begin_scrub(min(HORIZON, quantize(pos)))

        @Slot(int)
        def previewScrub(self, pos):
            if self.av is not None:
                self.av.update_scrub(min(HORIZON, quantize(pos)))

        @Slot()
        def cancelScrub(self):
            if self.av is not None:
                self.av.seek(self.head)

        @Slot()
        def pausePreview(self):
            if self.av is not None:
                self.av.pause()

        @Slot(bool)
        def snapping(self, enabled):
            self.magnet = enabled

        @Slot(str, int)
        def moveClip(self, cid, delta):
            ids = self.selection if cid in self.selection else [cid]
            self.apply(lambda: self.model.move(ids, delta, magnet=self.magnet, playhead=self.head))

        @Slot(str, int, str, bool)
        def dropClip(self, cid, delta, destination, overwrite):
            ids = self.selection if cid in self.selection else [cid]
            def action():
                self.model.move(ids, delta, destination or None,
                                magnet=self.magnet and delta != 0,
                                playhead=self.head, overwrite=overwrite)
                self.selection = list(ids)
            self.apply(action)

        @Property(bool, notify=clipboardChanged)
        def canPaste(self):
            return bool(self.clipboard)

        @Property(bool, notify=clipboardChanged)
        def canPasteProperties(self):
            return len(self.clipboard) == 1 and self.clipboard[0][1] == "video"

        @Slot()
        def copySelection(self):
            try:
                self.clipboard = self.model.copy_clips(self.selection)
                self.clipboardChanged.emit()
                self.message = f"{len(self.clipboard)} clip(s) copié(s)"
            except ValueError as exc:
                self.message = str(exc)
            self.changed.emit()

        @Slot()
        def cutSelection(self):
            def action():
                copied = self.model.copy_clips(self.selection)
                self.model.delete(self.selection)
                self.clipboard = copied
                self.clipboardChanged.emit()
            self.apply(action)

        @Slot(str, bool)
        def pasteSelection(self, destination, overwrite):
            def action():
                self.selection = self.model.paste_clips(self.clipboard, self.head,
                                                        destination or None, overwrite=overwrite)
            self.apply(action)

        @Slot(bool)
        def duplicateSelection(self, overwrite):
            def action():
                self.selection = self.model.duplicate_clips(self.selection, overwrite=overwrite)
            self.apply(action)

        @Slot()
        def pasteProperties(self):
            self.apply(lambda: self.model.paste_properties(self.clipboard, self.selection))

        @Slot(str, int, str, bool)
        def copyDrop(self, cid, delta, destination, overwrite):
            ids = self.selection if cid in self.selection else [cid]
            def action():
                copied = self.model.copy_clips(ids)
                anchor = min(c["start"] for _, _, c in copied)
                pos = anchor if delta == 0 else self.model.snap(anchor+delta, (), self.head, self.magnet)
                self.selection = self.model.paste_clips(copied, pos, destination or None,
                                                        overwrite=overwrite, protect_ids=ids)
            self.apply(action)

        @Slot(str)
        def rejectDrop(self, message):
            self.message = message
            self.changed.emit()

        @Slot(str, str, int)
        def trimClip(self, cid, edge, pos):
            self.apply(lambda: self.model.trim(cid, edge, pos, magnet=self.magnet, playhead=self.head))

        @Slot(str)
        def moveToTrack(self, tid):
            if len(self.selection) == 1:
                self.apply(lambda: self.model.move(self.selection, 0, tid, magnet=False))

        @Property("QVariantMap", notify=inspectorChanged)
        def inspector(self):
            if len(self.selection) != 1:
                return {}
            for track in self._rows:
                for clip in track["clips"]:
                    if clip["id"] == self.selection[0]:
                        kind = track["type"]
                        a,b = FADE_KEYS[kind]
                        fx = clip.get("effects", {})
                        return {"id": clip["id"], "name": clip["label"], "locked": track["locked"],
                                "kind": kind, "hidden": track["hidden"], "start": clip["start"], "duration": clip["duration"],
                                "fadeInFrames": fx.get(a,0)//FRAME, "fadeOutFrames": fx.get(b,0)//FRAME,
                                "hasAutomation": bool(clip.get("automation")),
                                **VISUAL_DEFAULTS, **fx}
            return {}

        @Property("QVariantMap", notify=monitorChanged)
        def monitorState(self):
            item = self.inspector
            if item.get("kind") != "video" or not item["start"] <= self.head < item["start"]+item["duration"]:
                return item
            for track in self._rows:
                for clip in track["clips"]:
                    if clip["id"] == item["id"]:
                        offset = self.head-clip["start"]
                        return {**item, **{k:float(ac.effective_value(clip,k,offset)) for k in TRANSFORM}}
            return item

        @Slot(str, result=bool)
        def beginMonitorTransform(self, cid):
            item = self.monitorState
            self.monitor_gesture = None
            if (self.av is None or item.get("id") != cid or item.get("kind") != "video" or item["locked"] or item["hidden"]
                    or not item["start"] <= self.head < item["start"]+item["duration"]):
                return False
            if not self.av.begin_transform(cid, *(item[k] for k in TRANSFORM)):
                return False
            self.monitor_gesture = (cid,self.model.revision,self.head,item)
            return True

        @Slot(float, float, float, float)
        def previewMonitorTransform(self, scale, x, y, opacity):
            if self.av is not None and self.monitor_gesture is not None:
                self.av.update_transform(scale, x, y, opacity)

        @Slot()
        def cancelMonitorTransform(self):
            self.monitor_gesture = None
            if self.av is not None:
                self.av.end_transform()

        @Slot(str, bool, float, float, float)
        def finishMonitorTransform(self, cid, resizing, scale, x, y):
            gesture = self.monitor_gesture
            self.cancelMonitorTransform()
            def action():
                require(gesture is not None and gesture[:3] == (cid,self.model.revision,self.head)
                        and self.selection == [cid], "Transformation obsolète")
                initial = gesture[3]
                values = {"scale":scale} if resizing else {"x":x,"y":y}
                require(all(math.isfinite(v) for v in values.values()),"Valeur non finie")
                changes = {k:round(v) for k,v in values.items() if v != initial[k]}
                self.model.monitor_transform(cid,self.head,changes)
            self.apply(action)

        @Slot(str, int, int, int, int, int)
        def setVisualTransform(self, cid, scale, x, y, opacity, rotation):
            if self.av is not None:
                self.av.end_transform()
            self.apply(lambda: self.model.transform(cid, dict(scale=scale, x=x, y=y,
                                                              opacity=opacity, rotation=rotation)))

        @Slot(str, int, int)
        def setFades(self, cid, incoming_frames, outgoing_frames):
            self.apply(lambda: self.model.set_fades(cid, incoming_frames*FRAME, outgoing_frames*FRAME))

        @Slot(str)
        def resetTransform(self, cid):
            self.apply(lambda: self.model.transform(cid, VISUAL_DEFAULTS))

        @Slot(str)
        def addTrack(self, kind):
            self.apply(lambda: self.model.add_track(kind))

        @Slot(str, str)
        def renameTrack(self, tid, name):
            self.apply(lambda: self.model.rename_track(tid, name))

        @Slot(str, str)
        def toggleTrack(self, tid, field):
            self.apply(lambda: self.model.toggle_track(tid, field))

        @Slot(str, int)
        def reorderTrack(self, tid, direction):
            self.apply(lambda: self.model.reorder_track(tid, direction))

        @Slot(str)
        def removeTrack(self, tid):
            self.apply(lambda: self.model.remove_track(tid))

        @Slot()
        def split(self):
            if len(self.selection) == 1:
                def action():
                    self.selection = [self.model.split(self.selection[0], self.head)]
                self.apply(action)

        @Slot()
        def remove(self):
            if self.selection:
                self.apply(lambda: self.model.delete(self.selection))

        @Slot()
        def undo(self):
            self.apply(self.model.undo)

        @Slot()
        def redo(self):
            self.apply(self.model.redo)

    app = QGuiApplication([sys.argv[0]])
    QQuickStyle.setStyle("Basic")
    engine = QQmlApplicationEngine()
    bridge = Bridge()
    warnings = []
    engine.warnings.connect(lambda errors: warnings.extend(e.toString() for e in errors))
    engine.rootContext().setContextProperty("editor", bridge)
    if av_factory is not None:
        bridge.av = av_factory(bridge, engine, smoke)
    engine.rootContext().setContextProperty("av", bridge.av)
    exporter = export_factory(bridge) if export_factory is not None else None
    engine.rootContext().setContextProperty("exporter",exporter)
    passed = False
    head_checks = {}
    layout_checks = {}
    av_checks = {}
    automation_checks = {}
    export_checks = {}
    smoke_export_dir = tempfile.TemporaryDirectory(prefix="studio-export-smoke-") if smoke and exporter is not None else None
    try:
        engine.load(QUrl.fromLocalFile(str(Path(__file__).with_name("StudioTimelineEdit.qml"))))
        if not engine.rootObjects():
            raise RuntimeError("Chargement QML impossible")
        if smoke:
            def check():
                nonlocal passed
                before = bridge.model.document
                cid = before["tracks"][0]["clips"][0]["id"]
                bridge.select(cid, False)
                bridge.seek(2*TICKS)
                window = engine.rootObjects()[0]
                if automation_edit and bridge.av is None:
                    try:
                        window.setProperty("automationMode", True)
                        bridge.seek(0)
                        QTest.qWait(80)
                        area = window.findChild(QQuickItem, "automationArea_"+cid)
                        require(area is not None and area.isVisible(), "Zone d'automation introuvable")
                        pos = area.mapToScene(QPointF(area.width()/2, area.height()/2)).toPoint()
                        QTest.mouseDClick(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pos)
                        QTest.qWait(50)
                        clip = bridge.model.document["tracks"][0]["clips"][0]
                        points = clip.get("automation", {}).get("opacity", {}).get("points", [])
                        automation_checks["point_created"] = len(points) == 1 and bridge.revision == 1
                        require(bool(points), "Point non créé")
                        area = window.findChild(QQuickItem, "automationArea_"+cid)
                        # Rechercher le point réel après quantification sur la grille.
                        point = points[0]
                        x = 5+(area.width()-10)*point["offset"]/clip["duration"]
                        y = 5+(area.height()-10)*(1-point["value"]/100000)
                        start = area.mapToScene(QPointF(x,y)).toPoint()
                        end = start+QPoint(12,-10)
                        QTest.mousePress(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start)
                        QTest.mouseMove(window, end)
                        QTest.qWait(40)
                        automation_checks["draft_no_edit"] = bridge.revision == 1
                        QTest.mouseRelease(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, end)
                        QTest.qWait(50)
                        new = bridge.model.document["tracks"][0]["clips"][0]["automation"]["opacity"]["points"][0]
                        automation_checks["drag_commit"] = bridge.revision == 2 and new != point
                        bridge.undo()
                        automation_checks["undo_drag"] = bridge.model.document["tracks"][0]["clips"][0] == clip
                        bridge.undo()
                        automation_checks["undo_create"] = bridge.model.document == before
                        bridge.redo()
                        automation_checks["redo_create"] = bridge.model.document["tracks"][0]["clips"][0] == clip
                        window.setProperty("pencilMode",True)
                        QTest.qWait(30)
                        area = window.findChild(QQuickItem,"automationArea_"+cid)
                        baseline = bridge.model.document
                        rev = bridge.revision
                        start = area.mapToScene(QPointF(8,area.height()-10)).toPoint()
                        finish = area.mapToScene(QPointF(area.width()-8,10)).toPoint()
                        QTest.mousePress(window,Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier,start)
                        QTest.mouseMove(window,finish)
                        QTest.qWait(30)
                        automation_checks["pencil_draft_no_edit"] = bridge.revision == rev
                        QTest.mouseRelease(window,Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier,finish)
                        QTest.qWait(50)
                        curve = bridge.model.document["tracks"][0]["clips"][0]["automation"]["opacity"]
                        automation_checks["pencil_single_commit"] = bridge.revision == rev+1 and 2 <= len(curve["points"]) <= 64
                        bridge.undo()
                        automation_checks["pencil_undo"] = bridge.model.document == baseline
                        window.setProperty("pencilMode",False)
                        QTest.qWait(30)
                        area = window.findChild(QQuickItem,"automationArea_"+cid)
                        pos = area.mapToScene(QPointF(area.width()/2,area.height()/2)).toPoint()
                        rev = bridge.revision
                        QTest.mouseClick(window,Qt.MouseButton.RightButton,Qt.KeyboardModifier.NoModifier,pos)
                        QTest.qWait(100)
                        item = window.findChild(QQuickItem,"envelopeHold")
                        require(item is not None and item.isVisible(),"Menu d'interpolation introuvable")
                        automation_checks["interpolation_menu_no_edit"] = bridge.revision == rev
                        pos = item.mapToScene(QPointF(item.width()/2,item.height()/2)).toPoint()
                        QTest.mouseClick(window,Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier,pos)
                        QTest.qWait(50)
                        curve = bridge.model.document["tracks"][0]["clips"][0]["automation"]["opacity"]
                        automation_checks["hold_commit"] = bridge.revision == rev+1 and curve["interpolation"] == "hold"
                        bridge.undo()
                        automation_checks["hold_undo"] = bridge.model.document == baseline
                        bridge.setEnvelope(cid,"opacity",json.dumps({"interpolation":"linear","points":[
                            {"offset":0,"value":0},{"offset":2*TICKS,"value":100000}]}),bridge.revision)
                        QTest.qWait(50)
                        area = window.findChild(QQuickItem,"automationArea_"+cid)
                        baseline = bridge.model.document
                        rev = bridge.revision
                        pos = area.mapToScene(QPointF(area.width()/2,area.height()/2)).toPoint()
                        QTest.mouseClick(window,Qt.MouseButton.RightButton,Qt.KeyboardModifier.NoModifier,pos)
                        QTest.qWait(100)
                        item = window.findChild(QQuickItem,"envelopeBezier")
                        require(item is not None and item.isVisible(),"Menu Bézier introuvable")
                        pos = item.mapToScene(QPointF(item.width()/2,item.height()/2)).toPoint()
                        QTest.mouseClick(window,Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier,pos)
                        QTest.qWait(50)
                        clip = bridge.model.document["tracks"][0]["clips"][0]
                        curve = clip["automation"]["opacity"]
                        automation_checks["bezier_commit"] = bridge.revision == rev+1 and curve["interpolation"] == "bezier"
                        area = window.findChild(QQuickItem,"automationArea_"+cid)
                        start = area.mapToScene(QPointF(5+(area.width()-10)/3,area.height()-5)).toPoint()
                        finish = start+QPoint(round((area.width()-10)/6),-18)
                        rev = bridge.revision
                        QTest.mousePress(window,Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier,start)
                        QTest.mouseMove(window,finish)
                        QTest.qWait(30)
                        automation_checks["bezier_draft_no_edit"] = bridge.revision == rev
                        QTest.mouseRelease(window,Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier,finish)
                        QTest.qWait(50)
                        new = bridge.model.document["tracks"][0]["clips"][0]["automation"]["opacity"]["points"]
                        automation_checks["bezier_handle_commit"] = (bridge.revision == rev+1 and
                            new[0]["out_value"]>0 and new[0].get("out_time",ac.DEFAULT_HANDLE)>ac.DEFAULT_HANDLE
                            and new[0]["offset"]==0 and new[0]["value"]==0 and new[1]==curve["points"][1])
                        bridge.undo()
                        automation_checks["bezier_handle_undo"] = bridge.model.document["tracks"][0]["clips"][0] == clip
                        bridge.undo()
                        automation_checks["bezier_conversion_undo"] = bridge.model.document == baseline
                        bridge.setEnvelope(cid,"opacity",json.dumps({"interpolation":"linear","points":[
                            {"offset":0,"value":0},{"offset":TICKS,"value":70000},
                            {"offset":2*TICKS,"value":100000}]}),bridge.revision)
                        QTest.qWait(50)
                        area = window.findChild(QQuickItem,"automationArea_"+cid)
                        baseline = bridge.model.document
                        rev = bridge.revision
                        pos = area.mapToScene(QPointF(5+(area.width()-10)*.75,area.height()/2)).toPoint()
                        QTest.mouseClick(window,Qt.MouseButton.RightButton,Qt.KeyboardModifier.NoModifier,pos)
                        QTest.qWait(100)
                        item = window.findChild(QQuickItem,"segmentBezier")
                        require(item is not None and item.isVisible(),"Menu segment Bézier introuvable")
                        pos = item.mapToScene(QPointF(item.width()/2,item.height()/2)).toPoint()
                        QTest.mouseClick(window,Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier,pos)
                        QTest.qWait(50)
                        fx = bridge.model.document["tracks"][0]["clips"][0]["automation"]["opacity"]
                        automation_checks["mixed_local_commit"] = (bridge.revision == rev+1 and
                            fx["interpolation"] == "mixed" and
                            [p["segment"] for p in fx["points"][:2]] == ["linear","bezier"])
                        bridge.undo()
                        automation_checks["mixed_undo"] = bridge.model.document == baseline
                        # Vérifier le menu avant/après le dernier point : aucun élément
                        # de segment masqué ne doit subsister dans le modèle du menu.
                        bridge.setEnvelope(cid,"opacity",json.dumps({"interpolation":"linear","points":[
                            {"offset":0,"value":0},{"offset":TICKS,"value":70000}]}),bridge.revision)
                        QTest.qWait(50)
                        area = window.findChild(QQuickItem,"automationArea_"+cid)
                        rev = bridge.revision
                        menu = window.findChild(QObject,"automationContextMenu")
                        require(menu is not None,"Menu d'automation introuvable")
                        pos = area.mapToScene(QPointF(5+(area.width()-10)*.75,area.height()/2)).toPoint()
                        QTest.mouseClick(window,Qt.MouseButton.RightButton,Qt.KeyboardModifier.NoModifier,pos)
                        QTest.qWait(100)
                        automation_checks["menu_outside_segment"] = (menu.property("visible") and
                            menu.property("currentSegment") == "" and menu.property("count") == 7)
                        QTest.keyClick(window,Qt.Key.Key_Escape)
                        QTest.qWait(100)
                        pos = area.mapToScene(QPointF(5+(area.width()-10)*.25,area.height()/2)).toPoint()
                        QTest.mouseClick(window,Qt.MouseButton.RightButton,Qt.KeyboardModifier.NoModifier,pos)
                        QTest.qWait(100)
                        automation_checks["menu_inside_segment"] = (menu.property("visible") and
                            menu.property("currentSegment") == "linear" and menu.property("count") == 10)
                        QTest.keyClick(window,Qt.Key.Key_Escape)
                        QTest.qWait(100)
                        automation_checks["menu_no_edit"] = bridge.revision == rev
                        # Revue réelle par clics : refus puis acceptation de la même sélection.
                        bridge.select(cid,False)
                        audio_id=bridge.model.document["tracks"][2]["clips"][0]["id"]
                        bridge.select(audio_id,True)
                        baseline=bridge.model.document
                        rev=bridge.revision
                        button=window.findChild(QQuickItem,"automationProposalButton")
                        dialog=window.findChild(QObject,"automationProposalDialog")
                        require(button is not None and dialog is not None,"Revue d'automation introuvable")
                        def click_item(item):
                            require(item is not None and item.isVisible(),"Commande de revue invisible")
                            pos=item.mapToScene(QPointF(item.width()/2,item.height()/2)).toPoint()
                            QTest.mouseClick(window,Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier,pos)
                            QTest.qWait(100)
                        click_item(button)
                        automation_checks["proposal_review_no_edit"] = (
                            dialog.property("visible") and bridge.proposalReview["state"]=="ready"
                            and len(bridge.proposalReview["rows"])==2 and bridge.revision==rev
                            and bridge.model.document==baseline)
                        click_item(window.findChild(QQuickItem,"rejectAutomationProposal"))
                        automation_checks["proposal_rejected"] = (
                            not dialog.property("visible") and bridge.proposalReview["state"]=="rejected"
                            and bridge.revision==rev and bridge.model.document==baseline)
                        click_item(button)
                        click_item(window.findChild(QQuickItem,"acceptAutomationProposal"))
                        automation_checks["proposal_accepted"] = (
                            not dialog.property("visible") and bridge.revision==rev+1
                            and bridge.proposalReview["state"]=="accepted"
                            and "scale" in bridge.model.document["tracks"][0]["clips"][0]["automation"]
                            and "volume" in bridge.model.document["tracks"][2]["clips"][0]["automation"])
                        bridge.undo()
                        automation_checks["proposal_undo"] = bridge.model.document==baseline
                        # Passerelle sans réseau : une réponse de fixture reproduit
                        # le contrat texte attendu, puis le dialogue réel la valide.
                        bridge.select(cid,False)
                        baseline=bridge.model.document
                        rev=bridge.revision
                        agent_button=window.findChild(QQuickItem,"agentInstructionButton")
                        agent_dialog=window.findChild(QObject,"agentInstructionDialog")
                        require(agent_dialog is not None,"Dialogue instruction introuvable")
                        click_item(agent_button)
                        instruction=window.findChild(QQuickItem,"agentInstruction")
                        reply_field=window.findChild(QQuickItem,"agentReply")
                        require(instruction is not None and reply_field is not None,"Champs instruction introuvables")
                        instruction.setProperty("text","Zoom progressif avec Bézier libre")
                        click_item(window.findChild(QQuickItem,"prepareAgentRequestButton"))
                        req=bridge.agent_handoff.request
                        require(req is not None,"Demande texte non préparée")
                        automation_checks["handoff_prepared"] = (agent_dialog.property("visible")
                            and bridge.handoffReady and bridge.revision==rev and bridge.model.document==baseline)
                        reply_field.setProperty("text","non JSON")
                        click_item(window.findChild(QQuickItem,"verifyAgentReply"))
                        automation_checks["handoff_invalid"] = (agent_dialog.property("visible")
                            and bridge.handoffReady and bridge.model.document==baseline)
                        curve={"interpolation":"bezier","points":[
                            {"offset":0,"value":35000,"in_value":35000,"out_value":35000,"out_time":0},
                            {"offset":2*TICKS,"value":60000,"in_value":60000,"out_value":60000,"in_time":2000000000}]}
                        reply_field.setProperty("text",json.dumps({"schema":1,"request_id":req.request_id,
                            "operations":[{"op":"set_envelope","clip_id":cid,"parameter":"scale","curve":curve}]}))
                        click_item(window.findChild(QQuickItem,"verifyAgentReply"))
                        automation_checks["handoff_review"] = (not agent_dialog.property("visible")
                            and dialog.property("visible") and bridge.proposalReview["source"]=="imported"
                            and bridge.model.document==baseline and bridge.revision==rev)
                        click_item(window.findChild(QQuickItem,"acceptAutomationProposal"))
                        automation_checks["handoff_apply"] = (bridge.revision==rev+1
                            and bridge.model.document["tracks"][0]["clips"][0]["automation"]["scale"]==curve)
                        bridge.undo()
                        automation_checks["handoff_undo"] = bridge.model.document==baseline
                        passed = all(automation_checks.values())
                    except Exception as exc:
                        automation_checks["error"] = str(exc)
                        passed = False
                    app.exit(0 if passed else 1)
                    return
                viewport = window.findChild(QQuickItem, "timelineViewport")
                upper = window.findChild(QQuickItem, "upperWorkspace")
                divider = window.findChild(QQuickItem, "workspaceDividerDrag")
                def timeline_visible():
                    if viewport is None or viewport.height() < 219:
                        return False
                    bottom = viewport.mapToScene(QPointF(0, viewport.height())).y()
                    return viewport.isVisible() and bottom <= window.height()+1
                layout_checks["default_timeline_visible"] = timeline_visible()
                if bridge.av is not None:
                    old_height = window.height()
                    window.setHeight(window.minimumHeight())
                    QTest.qWait(80)
                    layout_checks["minimum_window_timeline_visible"] = timeline_visible()
                    window.setHeight(old_height)
                    QTest.qWait(80)
                    if upper is not None and divider is not None:
                        initial = upper.height()
                        start = divider.mapToScene(QPointF(divider.width()/2, divider.height()/2)).toPoint()
                        QTest.mousePress(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start)
                        QTest.mouseMove(window, start+QPoint(0, 60))
                        QTest.mouseRelease(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start+QPoint(0, 60))
                        QTest.qWait(80)
                        layout_checks["divider_preserves_timeline"] = timeline_visible() and upper.height() >= initial
                        window.setProperty("preferredMonitorHeight", 286.0)
                        QTest.qWait(80)
                    else:
                        layout_checks["divider_preserves_timeline"] = False
                fit_button = window.findChild(QQuickItem, "timelineFit")
                zoom_button = window.findChild(QQuickItem, "timelineZoomIn")
                def click_item(item):
                    pos = item.mapToScene(QPointF(item.width()/2, item.height()/2)).toPoint()
                    QTest.mouseClick(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pos)
                    QTest.qWait(30)
                if viewport is not None and fit_button is not None and zoom_button is not None:
                    click_item(fit_button)
                    fit_scale = float(window.property("scalePx"))
                    layout_checks["zoom_fit_width"] = abs(viewport.property("contentWidth")-viewport.width()) <= 1
                    fit_major = window.property("rulerMajorFrames")
                    head_local = 2*fit_scale - viewport.property("contentX")
                    for _ in range(4):
                        click_item(zoom_button)
                    zoom_scale = float(window.property("scalePx"))
                    layout_checks["zoom_finer_ruler"] = (zoom_scale > fit_scale and
                        window.property("rulerMajorFrames") < fit_major and
                        viewport.property("contentWidth") > viewport.width())
                    layout_checks["zoom_head_anchor"] = abs(2*zoom_scale-viewport.property("contentX")-head_local) <= 2
                    click_item(fit_button)
                    layout_checks["zoom_no_edit"] = bridge.head == 2*TICKS and bridge.revision == 0
                else:
                    layout_checks["zoom_controls_found"] = False
                pixels_per_second = float(window.property("scalePx"))
                handle = window.findChild(QQuickItem, "playheadHandle")
                line = window.findChild(QQuickItem, "playheadLine")
                ruler = window.findChild(QQuickItem, "timelineRuler")

                def drag(item, x, y, dx):
                    start = item.mapToScene(QPointF(x, y)).toPoint()
                    end = start + QPoint(dx, 0)
                    QTest.mousePress(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start)
                    QTest.mouseMove(window, end)
                    QTest.mouseRelease(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, end)

                try:
                    if handle is not None and line is not None and ruler is not None:
                        # Echelle ajustée à la fenêtre. Saisir hors centre
                        # vérifie également la conservation du décalage.
                        drag(handle, 19, 14, round(pixels_per_second))
                        head_checks["handle_drag"] = bridge.head == 3*TICKS
                        drag(line, 6, 90, round(pixels_per_second))
                        head_checks["line_drag"] = bridge.head == 4*TICKS
                        pos = ruler.mapToScene(QPointF(pixels_per_second, 15)).toPoint()
                        QTest.mouseClick(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pos)
                        head_checks["ruler_click"] = bridge.head == TICKS
                    else:
                        head_checks["items_found"] = False
                except Exception as exc:
                    head_checks["error"] = str(exc)
                isolated = bridge.row_updates == 0 and bridge.revision == 0
                bridge.seek(2*FRAME)
                bridge.moveClip(cid, TICKS)
                bridge.undo()
                restored = bridge.model.document == before
                bridge.redo()
                passed = (isolated and restored and bridge.revision == 3 and bridge.model.document != before
                          and bridge.row_updates == 3 and len(head_checks) == 3
                          and all(value is True for value in head_checks.values())
                          and all(value is True for value in layout_checks.values()))
                if bridge.av is None or not passed:
                    app.exit(0 if passed else 1)
                    return
                # Attendre la dernière révision, puis exercer le transport.
                proposal_state = {}
                deadline = time.monotonic() + 180
                draft_revision = -1
                previous_preview_count = 0
                auto_before = None
                key_before = None
                phase = "ready"
                held = False
                monitor_end = None
                baseline = None
                expected_x = None
                points = [ruler.mapToScene(QPointF(x*pixels_per_second, 15)).toPoint() for x in (1, 3, 1, 2)]
                def check_av():
                    nonlocal phase, passed, held, monitor_end, baseline, expected_x
                    nonlocal draft_revision, previous_preview_count, auto_before, key_before
                    av = bridge.av
                    if av.failure or time.monotonic() > deadline:
                        if held:
                            QTest.mouseRelease(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                                               monitor_end if monitor_end is not None else points[3])
                        av_checks["error"] = av.failure or "Délai aperçu : " + phase
                        passed = False
                        app.exit(1)
                        return
                    if phase == "ready" and av.ready:
                        av_checks["revision"] = av.active_revision == bridge.revision
                        av_checks["image"] = av.shown == bridge.head // FRAME
                        QTest.mousePress(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, points[0])
                        held = True
                        QTest.mouseMove(window, points[1])
                        phase = "forward"
                    elif phase == "forward" and av.scrubbing and av.shown == 90:
                        av_checks["scrub_forward_held"] = bridge.head == 2*FRAME
                        QTest.mouseMove(window, points[2])
                        phase = "backward"
                    elif phase == "backward" and av.scrubbing and av.shown == 30:
                        av_checks["scrub_backward_held"] = bridge.head == 2*FRAME
                        QTest.mouseMove(window, points[3])
                        QTest.mouseRelease(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, points[3])
                        held = False
                        phase = "released"
                    elif phase == "released" and av.ready and av.shown == 60:
                        av_checks["scrub_exact_release"] = bridge.head == 2*TICKS and not av.scrubbing
                        av_checks["scrub_no_edit"] = bridge.revision == 3 and bridge.row_updates == 3
                        bridge.seek(105*FRAME)
                        phase = "monitor_ready"
                    elif phase == "monitor_ready" and av.ready and av.shown == 105:
                        body = window.findChild(QQuickItem, "monitorMove")
                        canvas = window.findChild(QQuickItem, "monitorCanvas")
                        if body is None or canvas is None or not body.isVisible() or canvas.width() <= 0:
                            av_checks["error"] = "Cadre de transformation introuvable"
                            passed = False
                            app.exit(1)
                            return
                        canvas.setProperty("snapEnabled", False)
                        baseline = bridge.model.document
                        start = body.mapToScene(QPointF(body.width()/2, body.height()/2)).toPoint()
                        dx = max(8, round(canvas.width()/10))
                        monitor_end = start - QPoint(dx, 0)
                        expected_x = round(bridge.inspector["x"]-100*dx/canvas.width())
                        QTest.mousePress(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start)
                        held = True
                        QTest.mouseMove(window, monitor_end)
                        phase = "monitor_held"
                    elif phase == "monitor_held" and av.transform_delivered > 0:
                        av_checks["transform_live_no_edit"] = bridge.model.document == baseline and bridge.revision == 3
                        QTest.mouseRelease(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, monitor_end)
                        held = False
                        av_checks["transform_commit"] = (bridge.revision == 4 and
                                                          abs(bridge.inspector["x"]-expected_x) <= 1)
                        bridge.undo()
                        av_checks["transform_undo"] = bridge.model.document == baseline and bridge.revision == 5
                        canvas = window.findChild(QQuickItem, "monitorCanvas")
                        canvas.setProperty("snapEnabled", True)
                        phase = "monitor_restored"
                    elif phase == "monitor_restored" and av.ready and av.active_revision == 5:
                        av.toggle()
                        phase = "playing"
                    elif phase == "playing" and av.playing and av.elapsed_us >= 200000 and av.shown > 105:
                        av_checks["playback"] = True
                        av.pause()
                        bridge.select(cid, False)
                        before_copy = bridge.model.document
                        copy_revision = bridge.revision
                        bridge.copySelection()
                        av_checks["copy_no_edit"] = bridge.canPaste and bridge.revision == copy_revision
                        bridge.duplicateSelection(False)
                        av_checks["duplicate_commit"] = (bridge.revision == copy_revision+1 and
                                                         len(bridge.selection) == 1 and bridge.selection[0] != cid)
                        bridge.undo()
                        av_checks["duplicate_undo"] = bridge.model.document == before_copy
                        bridge.select(cid, False)
                        bridge.cutSelection()
                        av_checks["cut_commit"] = (bridge.revision == copy_revision+3 and
                                                   not bridge.selection and bridge.canPaste)
                        bridge.seek(3*TICKS)
                        bridge.pasteSelection("", False)
                        pasted = next((c for track in bridge.model.document["tracks"]
                                       for c in track["clips"] if c["id"] in bridge.selection), None)
                        source = bridge.clipboard[0][2]
                        av_checks["paste_commit"] = (pasted is not None and bridge.revision == copy_revision+4
                                                    and pasted["start"] == 3*TICKS and
                                                    pasted["asset_id"] == source["asset_id"] and
                                                    pasted.get("effects") == source.get("effects"))
                        bridge.undo()
                        bridge.undo()
                        av_checks["clipboard_undo"] = bridge.model.document == before_copy
                        bridge.seek(105*FRAME)
                        phase = "clipboard_restored"
                    elif phase == "clipboard_restored" and av.ready and av.active_revision == bridge.revision:
                        av_checks["clipboard_preview_restored"] = av.shown == 105
                        bridge.select(cid, False)
                        panel = window.findChild(QQuickItem, "inspectorPanel")
                        field = window.findChild(QQuickItem, "inspectorScale")
                        rotation = window.findChild(QQuickItem, "inspectorRotation")
                        apply_button = window.findChild(QQuickItem, "inspectorApply")
                        if any(item is None for item in (panel, field, rotation, apply_button)):
                            av_checks["error"] = "Inspecteur latéral introuvable"
                            passed = False
                            app.exit(1)
                            return
                        av_checks["inspector_initial"] = (panel.isVisible() and
                            field.property("value") == bridge.inspector["scale"] and
                            rotation.property("currentIndex") == bridge.inspector["rotation"]//90)
                        baseline = bridge.model.document
                        copy_revision = bridge.revision
                        field.setProperty("value", 55)
                        av_checks["inspector_draft"] = bridge.model.document == baseline
                        pos = apply_button.mapToScene(QPointF(apply_button.width()/2, apply_button.height()/2)).toPoint()
                        QTest.mouseClick(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pos)
                        av_checks["inspector_apply"] = bridge.revision == copy_revision+1 and bridge.inspector["scale"] == 55
                        bridge.undo()
                        av_checks["inspector_undo"] = bridge.model.document == baseline
                        phase = "inspector_restored"
                    elif phase == "inspector_restored" and av.ready and av.active_revision == bridge.revision:
                        av_checks["inspector_preview_restored"] = av.shown == 105
                        body = window.findChild(QQuickItem, "monitorMove")
                        canvas = window.findChild(QQuickItem, "monitorCanvas")
                        if body is None or canvas is None or not body.isVisible():
                            av_checks["error"] = "Cadre magnétique introuvable"
                            passed = False
                            app.exit(1)
                            return
                        baseline = bridge.model.document
                        start = body.mapToScene(QPointF(body.width()/2, body.height()/2)).toPoint()
                        # Viser légèrement à côté du centre (4 px) pour prouver l'accrochage.
                        target = canvas.mapToScene(QPointF(canvas.width()/2+4, canvas.height()/2-4)).toPoint()
                        monitor_end = target
                        QTest.mousePress(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start)
                        held = True
                        QTest.mouseMove(window, target)
                        phase = "snap_held"
                    elif phase == "snap_held":
                        canvas = window.findChild(QQuickItem, "monitorCanvas")
                        av_checks["snap_center_guides"] = (canvas.property("guideX") == 1 and
                                                          canvas.property("guideY") == 1)
                        av_checks["snap_draft_no_edit"] = bridge.model.document == baseline
                        QTest.mouseRelease(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, monitor_end)
                        held = False
                        av_checks["snap_center_commit"] = bridge.inspector["x"] == 0 and bridge.inspector["y"] == 0
                        bridge.undo()
                        av_checks["snap_undo"] = bridge.model.document == baseline
                        phase = "snap_restored"
                    elif phase == "snap_restored" and av.ready and av.active_revision == bridge.revision:
                        av_checks["snap_preview_restored"] = av.shown == 105
                        baseline = bridge.model.document
                        copy_revision = bridge.revision
                        window.setProperty("automationMode",True)
                        QTest.qWait(50)
                        area = window.findChild(QQuickItem,"automationArea_"+cid)
                        av_checks["automation_and_monitor"] = (area is not None and area.isVisible() and
                                                               av.validImage)
                        if not av_checks["automation_and_monitor"]:
                            app.exit(1)
                            return
                        bridge.setEnvelope(cid,"opacity",json.dumps({"interpolation":"linear",
                            "points":[{"offset":0,"value":25000}]}),bridge.revision)
                        av_checks["automation_commit"] = (bridge.revision == copy_revision+1 and
                                                          bridge.model.document["schema_version"] == 3)
                        phase = "automation_ready"
                    elif phase == "automation_ready" and av.ready and av.active_revision == bridge.revision:
                        av_checks["automation_preview"] = av.shown == 105
                        body = window.findChild(QQuickItem,"monitorMove")
                        canvas = window.findChild(QQuickItem,"monitorCanvas")
                        if body is None or canvas is None or not body.isVisible():
                            av_checks["error"] = "Cadre du clip automatisé absent"
                            app.exit(1)
                            return
                        av_checks["monitor_effective_opacity"] = bridge.monitorState["opacity"] == 25
                        canvas.setProperty("snapEnabled",False)
                        auto_before = bridge.model.document
                        draft_revision = bridge.revision
                        previous_preview_count = av.transform_delivered
                        start = body.mapToScene(QPointF(body.width()/2,body.height()/2)).toPoint()
                        monitor_end = start-QPoint(max(8,round(canvas.width()/10)),0)
                        QTest.mousePress(window,Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier,start)
                        held = True
                        QTest.mouseMove(window,monitor_end)
                        phase = "automated_monitor_held"
                    elif phase == "automated_monitor_held" and av.transform_delivered > previous_preview_count:
                        av_checks["automated_monitor_draft"] = bridge.model.document == auto_before
                        QTest.mouseRelease(window,Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier,monitor_end)
                        held = False
                        current = bridge.model.document["tracks"][0]["clips"][0]
                        original = auto_before["tracks"][0]["clips"][0]
                        av_checks["automated_monitor_move"] = (bridge.revision == draft_revision+1
                            and current["automation"] == original["automation"]
                            and current.get("effects",{}).get("x",0) != original.get("effects",{}).get("x",0))
                        bridge.undo()
                        av_checks["automated_monitor_undo"] = bridge.model.document == auto_before
                        canvas = window.findChild(QQuickItem,"monitorCanvas")
                        canvas.setProperty("snapEnabled",True)
                        bridge.setEnvelope(cid,"x",json.dumps({"interpolation":"linear","points":[
                            {"offset":0,"value":-20000},{"offset":2*TICKS,"value":20000}]}),bridge.revision)
                        phase = "monitor_key_ready"
                    elif phase == "monitor_key_ready" and av.ready and av.active_revision == bridge.revision:
                        key_before = bridge.model.document
                        state = bridge.monitorState
                        av_checks["monitor_effective_x"] = abs(state["x"]-10)<0.001
                        rev = bridge.revision
                        av_checks["monitor_key_begin"] = bridge.beginMonitorTransform(cid)
                        bridge.finishMonitorTransform(cid,False,state["scale"],17,state["y"])
                        current = bridge.model.document["tracks"][0]["clips"][0]
                        offset = bridge.head-current["start"]
                        av_checks["monitor_key_commit"] = (bridge.revision == rev+1
                            and {"offset":offset,"value":17000} in current["automation"]["x"]["points"]
                            and current["automation"]["opacity"] == key_before["tracks"][0]["clips"][0]["automation"]["opacity"])
                        phase = "monitor_key_rendered"
                    elif phase == "monitor_key_rendered" and av.ready and av.active_revision == bridge.revision:
                        av_checks["monitor_key_rendered"] = av.shown == 105 and bridge.monitorState["x"] == 17
                        bridge.undo()
                        av_checks["monitor_key_undo"] = bridge.model.document == key_before
                        bridge.undo()
                        av_checks["monitor_curve_undo"] = bridge.model.document == auto_before
                        phase = "monitor_automation_restored"
                    elif phase == "monitor_automation_restored" and av.ready and av.active_revision == bridge.revision:
                        require_curve = bridge.beginEnvelopePreview(cid,"opacity")
                        av_checks["automation_draft_started"] = require_curve
                        if not require_curve:
                            app.exit(1)
                            return
                        draft_revision = bridge.revision
                        previous_preview_count = av.transform_delivered
                        bridge.previewEnvelope(cid,"opacity",json.dumps({"interpolation":"linear",
                            "points":[{"offset":0,"value":90000}]}))
                        phase = "automation_draft"
                    elif phase == "automation_draft" and av.transform_delivered > previous_preview_count:
                        av_checks["automation_draft_no_edit"] = bridge.revision == draft_revision
                        bridge.endEnvelopePreview()
                        if exporter is not None:
                            target = Path(smoke_export_dir.name)/"snapshot.mp4"
                            exporter.start(QUrl.fromLocalFile(str(target)))
                            export_checks["started"] = exporter.busy and exporter.revision == bridge.revision
                        bridge.undo()
                        av_checks["automation_undo"] = bridge.model.document == baseline
                        window.setProperty("automationMode",False)
                        phase = "automation_restored"
                    elif phase == "automation_restored" and av.ready and av.active_revision == bridge.revision:
                        av_checks["automation_restored"] = av.shown == 105
                        if exporter is not None:
                            phase = "export_finished"
                        else:
                            passed = all(av_checks.values())
                            app.exit(0 if passed else 1)
                            return
                    elif phase == "export_finished" and not exporter.busy:
                        target = Path(smoke_export_dir.name)/"snapshot.mp4"
                        export_checks["snapshot_verified"] = (target.is_file() and target.stat().st_size>0
                            and exporter.progress==100 and not exporter.error
                            and exporter.revision < bridge.revision)
                        cancelled_target = Path(smoke_export_dir.name)/"cancelled.mp4"
                        exporter.start(QUrl.fromLocalFile(str(cancelled_target)))
                        export_checks["second_started"] = exporter.busy
                        exporter.cancel()
                        phase = "export_cancelled"
                    elif phase == "export_cancelled" and not exporter.busy:
                        export_checks["cancelled_without_file"] = (exporter.phase=="Export annulé"
                            and not (Path(smoke_export_dir.name)/"cancelled.mp4").exists())
                        bridge.select(cid,False)
                        bridge.select(bridge.model.document["tracks"][2]["clips"][0]["id"],True)
                        proposal_baseline=bridge.model.document
                        proposal_revision=bridge.revision
                        bridge.prepareAutomationProposal()
                        av_checks["proposal_review_no_edit"] = (
                            bridge.proposalReview["state"]=="ready" and len(bridge.proposalReview["rows"])==2
                            and bridge.model.document==proposal_baseline and bridge.revision==proposal_revision)
                        av_checks["proposal_applied"] = bridge.acceptAutomationProposal() and bridge.revision==proposal_revision+1
                        # Conserver le snapshot dans la fermeture de check_av.
                        proposal_state["baseline"]=proposal_baseline
                        phase="proposal_rendered"
                    elif phase == "proposal_rendered" and av.ready and av.active_revision==bridge.revision:
                        av_checks["proposal_rendered"] = (av.shown==105 and
                            "scale" in bridge.model.document["tracks"][0]["clips"][0]["automation"] and
                            "volume" in bridge.model.document["tracks"][2]["clips"][0]["automation"])
                        bridge.undo()
                        av_checks["proposal_undo"] = bridge.model.document==proposal_state["baseline"]
                        phase="proposal_restored"
                    elif phase == "proposal_restored" and av.ready and av.active_revision==bridge.revision:
                        av_checks["proposal_restored"] = av.shown==105
                        passed = all(av_checks.values()) and all(export_checks.values())
                        app.exit(0 if passed else 1)
                        return
                    QTimer.singleShot(30, check_av)
                QTimer.singleShot(30, check_av)
            QTimer.singleShot(200, check)
        code = app.exec()
    finally:
        bridge.closeAgentTransport()
        if exporter is not None:
            exporter.close()
        if smoke_export_dir is not None:
            smoke_export_dir.cleanup()
        if bridge.av is not None:
            bridge.av.close()
        delete(engine)
    if smoke:
        ok = passed and code == 0 and not warnings
        print(json.dumps({"qml_smoke": "ok" if ok else "failed", "qml_warning_count": len(warnings),
                          "revision": bridge.revision, "row_updates": bridge.row_updates,
                          "playhead_checks": head_checks, "layout_checks": layout_checks,
                          "av_checks": av_checks, "automation_checks": automation_checks,
                          "export_checks": export_checks, "warnings": warnings}, ensure_ascii=False))
        return 0 if ok else 1
    print(json.dumps({"revision": bridge.revision, "row_updates": bridge.row_updates,
                      "commit_timing": gesture_report(bridge.commit_times),
                      "drag_count": len(bridge.drag_reports),
                      "last_drag": bridge.drag_reports[-1] if bridge.drag_reports else None,
                      "qml_warning_count": len(warnings),
                      "av": bridge.av.report() if bridge.av is not None else None,
                      "scope": "Qt event intervals and synchronous commit; not display FPS"},
                     ensure_ascii=False))
    return code


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--automation-edit", action="store_true", help="Lot 07C : édition des enveloppes sans rendu")
    args = parser.parse_args()
    sys.exit(gui(args.smoke, automation_edit=args.automation_edit))
