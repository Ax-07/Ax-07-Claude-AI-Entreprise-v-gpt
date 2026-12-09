"""Lot 07G.1 : propositions d'automation candidates, pures et révisionnées.

Le fournisseur ne reçoit que le contexte autorisé et renvoie un plan fermé.
Le présent module ne confère aucun droit, ne contacte aucun fournisseur et
ne rend ni ne publie de média. L'hôte doit garder la proposition validée et
recueillir lui-même l'approbation humaine.
"""
from copy import deepcopy
from dataclasses import dataclass
import hashlib
import json

from . import automation_curves as ac
from .effects import DEFAULTS
from .models import encode, fields, ident, integer, require, validate, MAX_TIME

MAX_SELECTION = 8
MAX_OPERATIONS = 12
MAX_PLAN_BYTES = 48_000
MAX_REVISION = 2**53-1


@dataclass(frozen=True)
class Proposal:
    revision: int
    base_digest: str
    selection: tuple
    frame_ticks: int
    plan_json: str
    candidate_json: str
    review_json: str


def _validate(doc, assets):
    if isinstance(doc, dict) and doc.get("schema_version") == 3:
        ac.validate_preview_document(doc, assets)
    else:
        validate(doc, assets)
    require(not doc["archived"], "Projet archivé")


def _selection(selected):
    require(isinstance(selected,(list,tuple)) and 1 <= len(selected) <= MAX_SELECTION,
            "Sélectionner de 1 à 8 clips")
    ids = tuple(sorted(ident(cid) for cid in selected))
    require(len(set(ids)) == len(ids), "Clips sélectionnés en double")
    return ids


def _eligible(doc, assets, selected):
    index = {c["id"]:(t,c) for t in doc["tracks"] for c in t["clips"]}
    result = {}
    for cid in selected:
        require(cid in index, "Clip sélectionné introuvable")
        track,clip = index[cid]
        aid = clip["asset_id"]
        allowed = ac.allowed_parameters(track["type"],assets[aid]["kind"]) if aid is not None else frozenset()
        require(bool(allowed) and not track["locked"], "Clip incompatible ou verrouillé")
        require(not (track["hidden"] if allowed == ac.VISUAL else track["muted"]),
                "Clip sélectionné masqué ou muet")
        result[cid] = (clip,allowed)
    return result


def provider_context(doc,assets,selected,*,frame_ticks):
    """Données minimales : pas de nom, chemin, fichier, ID média ou texte libre."""
    _validate(doc,assets)
    frame_ticks = integer(frame_ticks,1,MAX_TIME)
    ids = _selection(selected)
    eligible = _eligible(doc,assets,ids)
    clips = []
    for cid,(clip,allowed) in eligible.items():
        clips.append({
            "clip_id":cid,
            "duration":clip["duration"],
            "parameters":{
                key:{"min":ac.BOUNDS[key][0]*ac.UNIT,"max":ac.BOUNDS[key][1]*ac.UNIT,
                     "static_value":clip.get("effects",{}).get(key,DEFAULTS[key])*ac.UNIT,
                     "existing_curve":deepcopy(clip.get("automation",{}).get(key))}
                for key in sorted(allowed)
            }
        })
    return {"schema":1,"frame_ticks":frame_ticks,"value_unit":ac.UNIT,
            "ticks_per_second":ac.TICKS,"max_points":ac.MAX_POINTS,
            "max_operations":MAX_OPERATIONS,"clips":clips}


def _digest(doc):
    return hashlib.sha256(encode(doc).encode("ascii")).hexdigest()


def prepare(doc,assets,selected,revision,plan,*,frame_ticks):
    """Valider le plan fournisseur et construire un candidat sans mutation."""
    _validate(doc,assets)
    revision = integer(revision,0,MAX_REVISION)
    frame_ticks = integer(frame_ticks,1,MAX_TIME)
    ids = _selection(selected)
    eligible = _eligible(doc,assets,ids)
    fields(plan,("schema","operations"))
    require(type(plan["schema"]) is int and plan["schema"] == 1,"Contrat fournisseur inconnu")
    raw = encode(plan)
    require(len(raw)<=MAX_PLAN_BYTES,"Plan d'automation trop volumineux")
    operations = plan["operations"]
    require(isinstance(operations,list) and 1 <= len(operations) <= MAX_OPERATIONS,
            "Nombre d'opérations invalide")
    candidate = deepcopy(doc)
    candidate["schema_version"] = 3
    target = {c["id"]:c for t in candidate["tracks"] for c in t["clips"]}
    seen = set()
    review = []
    for op in operations:
        fields(op,("op","clip_id","parameter","curve"))
        require(op["op"] in ("set_envelope","replace_envelope"),"Opération interdite")
        cid = ident(op["clip_id"])
        require(cid in eligible,"Clip hors sélection")
        clip,allowed = eligible[cid]
        parameter = op["parameter"]
        require(isinstance(parameter,str) and parameter in allowed,"Paramètre incompatible")
        key = (cid,parameter)
        require(key not in seen,"Paramètre proposé en double")
        seen.add(key)
        before = clip.get("automation",{}).get(parameter)
        require((before is None) == (op["op"] == "set_envelope"),
                "Remplacement d'une courbe existante à déclarer explicitement")
        curve = op["curve"]
        ac.validate_envelopes({parameter:curve},clip["duration"],allowed)
        require(all(p["offset"]%frame_ticks == 0 for p in curve["points"]),
                "Point proposé hors grille")
        require(curve != before,"Proposition sans changement")
        target[cid].setdefault("automation",{})[parameter] = deepcopy(curve)
        review.append({"clip_id":cid,"parameter":parameter,"operation":op["op"],
                       "before":before,"after":curve})
    ac.validate_preview_document(candidate,assets)
    # La revue est une projection calculée, jamais un texte déclaré par le fournisseur.
    return Proposal(revision,_digest(doc),ids,frame_ticks,raw,encode(candidate),encode(review))


def review(proposal):
    require(isinstance(proposal,Proposal),"Proposition inconnue")
    return json.loads(proposal.review_json)


def candidate_document(proposal):
    require(isinstance(proposal,Proposal),"Proposition inconnue")
    return json.loads(proposal.candidate_json)


def accept(doc,assets,selected,revision,proposal,*,frame_ticks,approved=False):
    """Revalider sur le snapshot courant après décision explicite de l'hôte.

    approved n'est jamais un champ du plan fournisseur. Ce contrôle local
    ne remplace ni les droits serveur ni le CAS de production.
    """
    require(approved is True,"Approbation explicite requise")
    require(isinstance(proposal,Proposal),"Proposition inconnue")
    require(type(revision) is int and revision == proposal.revision
            and _digest(doc) == proposal.base_digest,"Proposition obsolète")
    require(_selection(selected) == proposal.selection,"Sélection modifiée")
    require(frame_ticks == proposal.frame_ticks,"Grille temporelle modifiée")
    rebuilt = prepare(doc,assets,selected,revision,json.loads(proposal.plan_json),frame_ticks=frame_ticks)
    require(rebuilt == proposal,"Proposition modifiée")
    return candidate_document(rebuilt)


def simulate_plan(context):
    """Fournisseur déterministe de recette : zoom +10 points, volume -30 points.

    Ne remplace jamais une courbe existante. Pas de modèle IA ni d'appel réseau.
    """
    operations = []
    for clip in context["clips"]:
        parameters = clip["parameters"]
        param = "scale" if "scale" in parameters else "volume"
        info = parameters[param]
        end = clip["duration"]//context["frame_ticks"]*context["frame_ticks"]
        if info["existing_curve"] is not None or not end:
            continue
        start = info["static_value"]
        delta = 10*ac.UNIT if param == "scale" else -30*ac.UNIT
        target = max(info["min"],min(info["max"],start+delta))
        if target == start:
            continue
        operations.append({"op":"set_envelope","clip_id":clip["clip_id"],"parameter":param,
                           "curve":{"interpolation":"linear","points":[
                               {"offset":0,"value":start},{"offset":end,"value":target}]}})
    return {"schema":1,"operations":operations}
