"""Contrat candidat v3 des enveloppes de clip, isolé de l'API de production.

Ne pas remplacer models.validate par validate_preview_document : le rendu et
les consommateurs v2 ne savent pas encore traiter ces enveloppes.
"""
from copy import deepcopy
from fractions import Fraction

from .models import encode, fields, integer, require, validate, TICKS
from .effects import DEFAULTS

# Valeurs en millièmes de l'unité canonique (% ou dB), sans flottants JSON.
UNIT = 1000
HANDLE_UNIT = 3_000_000_000
DEFAULT_HANDLE = HANDLE_UNIT//3
MAX_POINTS = 64
MAX_DOCUMENT_POINTS = 512
BOUNDS = {
    "opacity": (0, 100), "scale": (25, 200),
    "x": (-100, 100), "y": (-100, 100),
    "volume": (0, 100), "gain_db": (-24, 12),
}
VISUAL = frozenset(("opacity", "scale", "x", "y"))
AUDIO = frozenset(("volume", "gain_db"))
VISUAL_TRACKS = frozenset(("video", "image", "overlay"))
AUDIO_TRACKS = frozenset(("audio", "music", "narration"))


def allowed_parameters(track_kind, asset_kind):
    if track_kind in VISUAL_TRACKS and asset_kind in ("video", "image"):
        return VISUAL
    if track_kind in AUDIO_TRACKS and asset_kind == "audio":
        return AUDIO
    return frozenset()


def validate_envelopes(envelopes, duration, allowed):
    """Temps relatif au clip, bornes inclusives, points strictement ordonnés."""
    require(isinstance(envelopes, dict) and set(envelopes) <= set(allowed),
            "Paramètre d'automation incompatible")
    count = 0
    for param, curve in envelopes.items():
        fields(curve, ("interpolation", "points"))
        require(curve["interpolation"] in ("linear", "hold", "bezier", "mixed"), "Interpolation inconnue")
        points = curve["points"]
        require(isinstance(points, list) and 1 <= len(points) <= MAX_POINTS,
                "Nombre de points invalide")
        lo, hi = BOUNDS[param]
        previous = -1
        for point in points:
            mode = curve["interpolation"]
            bezier = mode in ("bezier", "mixed")
            keys = ("offset", "value", "in_value", "out_value") if bezier else ("offset", "value")
            optional = tuple(k for k in ("in_time","out_time") if bezier and isinstance(point,dict) and k in point)
            fields(point, keys + (("segment",) if mode == "mixed" else ()) + optional)
            for key in optional:
                integer(point[key],0,HANDLE_UNIT)
            if mode == "mixed":
                require(point["segment"] in ("linear", "hold", "bezier"), "Interpolation de segment inconnue")
            offset = integer(point["offset"], 0, duration)
            integer(point["value"], lo*UNIT, hi*UNIT)
            if bezier:
                for key in ("in_value", "out_value"):
                    integer(point[key], lo*UNIT, hi*UNIT)
            require(offset > previous, "Points non ordonnés ou en double")
            previous = offset
        for left,right in zip(points,points[1:]):
            if segment_mode(curve,left) == "bezier":
                require(left.get("out_time",DEFAULT_HANDLE)+right.get("in_time",DEFAULT_HANDLE)<=HANDLE_UNIT,
                        "Les poignées temporelles ne doivent pas se croiser")
        count += len(points)
    return count


def validate_preview_document(doc, assets):
    """Valide v3 explicitement, sans l'autoriser dans l'API existante."""
    require(isinstance(doc, dict) and type(doc.get("schema_version")) is int
            and doc["schema_version"] == 3, "Document candidat v3 requis")
    raw = encode(doc)  # même limite JSON que la production, avant toute copie
    base = deepcopy(doc)
    base["schema_version"] = 2
    # Retirer exclusivement le champ nouveau avant validation de tous les champs v2.
    tracks = base.get("tracks")
    require(isinstance(tracks, list), "Pistes invalides")
    pending = []
    for track in tracks:
        require(isinstance(track, dict) and isinstance(track.get("clips"), list), "Piste invalide")
        for clip in track["clips"]:
            require(isinstance(clip, dict), "Clip invalide")
            if "automation" in clip:
                pending.append((track, clip, clip.pop("automation")))
    validate(base, assets)
    count = 0
    for track, clip, envelopes in pending:
        aid = clip["asset_id"]
        allowed = allowed_parameters(track["type"], assets[aid]["kind"]) if aid is not None else frozenset()
        require(bool(allowed), "Automation incompatible avec ce clip")
        require(isinstance(envelopes, dict) and bool(envelopes), "Automation vide")
        count += validate_envelopes(envelopes, clip["duration"], allowed)
        require(count <= MAX_DOCUMENT_POINTS, "Trop de points d'automation dans le montage")
    return raw


def cubic(left, right, t):
    """Ordonnée de la cubique au paramètre t (Fraction ou float)."""
    s = 1-t
    return (s**3*left["value"] + 3*s*s*t*left["out_value"] +
            3*s*t*t*right["in_value"] + t**3*right["value"])


def cubic_slope(left, right, t):
    """Dérivée par rapport au temps normalisé."""
    s = 1-t
    a,b,c,d = left["value"],left["out_value"],right["in_value"],right["value"]
    return 3*(s*s*(b-a)+2*s*t*(c-b)+t*t*(d-c))


def handle_times(left,right):
    return left.get("out_time",DEFAULT_HANDLE),right.get("in_time",DEFAULT_HANDLE)


def time_parameter(left,right,ratio):
    """Inverse x(t), monotone ; chemin exact pour les anciennes poignées."""
    a,b = handle_times(left,right)
    if a == b == DEFAULT_HANDLE or ratio <= 0 or ratio >= 1:
        return ratio
    x1,x2 = a/HANDLE_UNIT,1-b/HANDLE_UNIT
    target = float(ratio)
    lo,hi = 0.0,1.0
    t = target
    for _ in range(52):
        s = 1-t
        x = 3*s*s*t*x1+3*s*t*t*x2+t*t*t
        error = x-target
        if error == 0 or hi-lo <= 1e-14:
            return t
        if error < 0:
            lo=t
        else:
            hi=t
        slope=3*(s*s*x1+2*s*t*(x2-x1)+t*t*(1-x2))
        candidate=t-error/slope if slope>1e-14 else (lo+hi)/2
        t=candidate if lo<candidate<hi else (lo+hi)/2
    return (lo+hi)/2


def bezier_at(left,right,ratio):
    return cubic(left,right,time_parameter(left,right,ratio))


def segment_mode(curve, left):
    """Le point gauche porte le mode du segment sortant en mode mixte."""
    return left["segment"] if curve["interpolation"] == "mixed" else curve["interpolation"]


def evaluate(curve, offset):
    """Retour en millièmes, exact pour les anciennes courbes ; inversion numérique pour Bézier libres."""
    points = curve["points"]
    if offset <= points[0]["offset"]:
        return Fraction(points[0]["value"])
    for left, right in zip(points, points[1:]):
        if offset < right["offset"]:
            mode = segment_mode(curve,left)
            if mode == "hold":
                return Fraction(left["value"])
            if mode == "bezier":
                return bezier_at(left,right,Fraction(offset-left["offset"],right["offset"]-left["offset"]))
            return Fraction(left["value"]) + Fraction(
                (right["value"]-left["value"])*(offset-left["offset"]),
                right["offset"]-left["offset"])
    return Fraction(points[-1]["value"])


def effective_value(clip, param, offset):
    """Automation absolue prioritaire sur la valeur statique, en unité canonique."""
    require(isinstance(param, str) and param in BOUNDS, "Paramètre d'automation inconnu")
    integer(offset, 0, clip["duration"])
    curve = clip.get("automation", {}).get(param)
    if curve is None:
        return Fraction(clip.get("effects", {}).get(param, DEFAULTS[param]))
    return evaluate(curve, offset)/UNIT


def slice_bezier(curve, start, end):
    """Restreindre chaque cubique par ses valeurs et dérivées aux limites.
    Équivalent à une subdivision de De Casteljau, avec arrondi final entier.
    """
    mixed = curve["interpolation"] == "mixed"
    original = curve["points"]
    offsets = sorted({start,end} | {p["offset"] for p in original if start < p["offset"] < end})
    points = []
    for offset in offsets:
        v = round(evaluate(curve,offset))
        point = {"offset":offset-start,"value":v,"in_value":v,"out_value":v}
        if mixed:
            point["segment"] = "linear"
        points.append(point)
    for i,(a,b) in enumerate(zip(offsets,offsets[1:])):
        for left,right in zip(original,original[1:]):
            if left["offset"] <= a < b <= right["offset"]:
                mode = segment_mode(curve,left)
                if mixed:
                    points[i]["segment"] = mode
                if mode != "bezier":
                    break
                span = right["offset"]-left["offset"]
                ra,rb = Fraction(a-left["offset"],span),Fraction(b-left["offset"],span)
                ta,tb = time_parameter(left,right,ra),time_parameter(left,right,rb)
                delta = (tb-ta)/3
                points[i]["out_value"] = round(cubic(left,right,ta)+delta*cubic_slope(left,right,ta))
                points[i+1]["in_value"] = round(cubic(left,right,tb)-delta*cubic_slope(left,right,tb))
                x1,x2 = handle_times(left,right)
                if (x1,x2) != (DEFAULT_HANDLE,DEFAULT_HANDLE):
                    # Dérivées de l'abscisse de la sous-cubique, normalisées
                    # par la durée restante. Le contrôle entrant est une distance au bord droit.
                    axis_left={"value":0,"out_value":x1}
                    axis_right={"value":HANDLE_UNIT,"in_value":HANDLE_UNIT-x2}
                    span_ratio=float(rb-ra)
                    outgoing=round(delta*cubic_slope(axis_left,axis_right,ta)/span_ratio)
                    incoming=round(delta*cubic_slope(axis_left,axis_right,tb)/span_ratio)
                    outgoing=max(0,min(HANDLE_UNIT,outgoing))
                    incoming=max(0,min(HANDLE_UNIT-outgoing,incoming))
                    points[i]["out_time"]=outgoing
                    points[i+1]["in_time"]=incoming
                break
    return {"interpolation":curve["interpolation"],"points":points}


def slice_envelopes(envelopes, old_duration, start, duration):
    """Rebase un intervalle local. Extension : prolongement de la valeur du bord.

    Les nouveaux points aux limites sont arrondis au millième de l'unité.
    Les points internes et le type d'interpolation restent inchangés.
    Si une découpe dépasse les limites de points, le commit devra être refusé.
    """
    integer(old_duration, 1, 6*3600*TICKS)
    integer(start, -6*3600*TICKS, 6*3600*TICKS)
    integer(duration, 1, 6*3600*TICKS)
    validate_envelopes(envelopes, old_duration, BOUNDS)
    result = {}
    end = start+duration
    for param, curve in envelopes.items():
        if curve["interpolation"] in ("bezier","mixed"):
            result[param] = slice_bezier(curve,start,end)
            continue
        offsets = {start, end}
        offsets.update(p["offset"] for p in curve["points"] if start < p["offset"] < end)
        points = [{"offset": offset-start, "value": round(evaluate(curve, offset))}
                  for offset in sorted(offsets)]
        # Supprimer les points strictement redondants, sans changer l'enveloppe.
        reduced = []
        for point in points:
            reduced.append(point)
            while len(reduced) >= 3:
                a,b,c = reduced[-3:]
                redundant = (a["value"] == b["value"]) if curve["interpolation"] == "hold" else (
                    (b["value"]-a["value"])*(c["offset"]-a["offset"]) ==
                    (c["value"]-a["value"])*(b["offset"]-a["offset"]))
                if not redundant:
                    break
                reduced.pop(-2)
        result[param] = {"interpolation":curve["interpolation"], "points":reduced}
    validate_envelopes(result, duration, BOUNDS)
    return result


def reframe_clip_automation(source, target):
    """A appeler sur un fragment après trim/split/overwrite, pas lors d'un move.

    Ne modifie ni source ni target. Le temps local de la nouvelle portion est
    calculé à partir du décalage de source. Pour une image fixe, utiliser
    slice_envelopes avec le delta local fourni par la commande d'édition.
    """
    result = deepcopy(target)
    curves = source.get("automation", {})
    if not curves:
        result.pop("automation", None)
        return result
    delta = target["source_in"]-source["source_in"]
    if (delta == 0 and target["duration"] == source["duration"]):
        result["automation"] = deepcopy(curves)
    else:
        result["automation"] = slice_envelopes(curves, source["duration"], delta, target["duration"])
    return result


def replace_envelope(doc, assets, clip_id, parameter, curve):
    """Commande pure atomique : ajoute/remplace/supprime une enveloppe.

    Aucun accès à la DB, aux médias ou à l'export. Retourne un nouveau snapshot.
    """
    validate_preview_document(doc, assets)
    result = deepcopy(doc)
    for track in result["tracks"]:
        for clip in track["clips"]:
            if clip["id"] != clip_id:
                continue
            require(not result["archived"] and not track["locked"], "Projet ou piste verrouillé")
            aid = clip["asset_id"]
            allowed = allowed_parameters(track["type"], assets[aid]["kind"]) if aid is not None else frozenset()
            require(isinstance(parameter, str) and parameter in allowed, "Paramètre d'automation incompatible")
            envelopes = clip.setdefault("automation", {})
            if curve is None:
                envelopes.pop(parameter, None)
            else:
                envelopes[parameter] = deepcopy(curve)
            if not envelopes:
                clip.pop("automation", None)
            validate_preview_document(result, assets)
            return result
    require(False, "Clip introuvable")
