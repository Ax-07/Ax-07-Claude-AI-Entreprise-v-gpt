"""Contrats JSON v1/v2 : temps entier, pas de chemins ni de commandes."""
import json
import re

TICKS = 240_000
MAX_TIME = 6 * 3600 * TICKS
MAX_JSON = 80_000
ID = re.compile(r"[0-9a-f]{32}\Z")
FPS = {(24, 1), (25, 1), (30, 1), (50, 1), (60, 1),
       (24000, 1001), (30000, 1001), (60000, 1001)}
TRACKS = {"video", "image", "overlay", "text", "subtitle", "narration", "music", "audio"}


class StudioError(ValueError):
    status = 400


class Missing(StudioError):
    status = 404


class Conflict(StudioError):
    status = 409


def require(ok, message):
    if not ok:
        raise StudioError(message)


def ident(value):
    require(isinstance(value, str) and ID.fullmatch(value), "Identifiant invalide")
    return value


def integer(value, low, high):
    require(type(value) is int and low <= value <= high, "Valeur entière hors limites")
    return value


def fields(obj, keys):
    require(isinstance(obj, dict) and set(obj) == set(keys), "Champs du projet invalides")


def label(value, limit=120):
    require(isinstance(value, str) and 0 < len(value.strip()) <= limit
            and len(value) <= limit and all(ord(c) >= 32 and ord(c) != 127 for c in value),
            "Texte invalide")
    return value.strip()


def encode(value):
    try:
        raw = json.dumps(value, ensure_ascii=True, allow_nan=False, separators=(",", ":"), sort_keys=True)
    except (TypeError, ValueError, RecursionError):
        raise StudioError("JSON invalide") from None
    require(len(raw) <= MAX_JSON, "Projet trop volumineux")
    return raw


def new_document(name, preset="16:9"):
    require(isinstance(preset, str) and preset in {"16:9", "9:16", "1:1"}, "Format inconnu")
    w, h = {"16:9": (1920, 1080), "9:16": (1080, 1920), "1:1": (1080, 1080)}[preset]
    return {"schema_version": 1, "name": label(name), "archived": False,
            "settings": {"width": w, "height": h, "fps_num": 30, "fps_den": 1},
            "asset_ids": [], "tracks": []}


def validate(doc, assets):
    fields(doc, ("schema_version", "name", "archived", "settings", "asset_ids", "tracks"))
    require(type(doc["schema_version"]) is int and doc["schema_version"] in (1, 2), "Version non prise en charge")
    label(doc["name"])
    require(type(doc["archived"]) is bool, "Archivage invalide")
    s = doc["settings"]
    fields(s, ("width", "height", "fps_num", "fps_den"))
    for k in ("width", "height"):
        require(integer(s[k], 16, 4096) % 2 == 0, "Dimensions paires requises")
    require((integer(s["fps_num"], 1, 60000), integer(s["fps_den"], 1, 1001)) in FPS, "Cadence non prise en charge")
    ids = doc["asset_ids"]
    require(isinstance(ids, list) and len(ids) <= 500, "Liste de médias invalide")
    for aid in ids:
        ident(aid)
        require(aid in assets, "Média inconnu")
    require(len(set(ids)) == len(ids), "Média en double")
    tracks = doc["tracks"]
    require(isinstance(tracks, list) and len(tracks) <= 32, "Pistes invalides")
    seen = set()
    for t in tracks:
        fields(t, ("id", "type", "name", "locked", "muted", "hidden", "clips"))
        tid = ident(t["id"])
        require(tid not in seen, "Identifiant en double")
        seen.add(tid)
        require(isinstance(t["type"], str) and t["type"] in TRACKS, "Type de piste invalide")
        label(t["name"])
        require(all(type(t[k]) is bool for k in ("locked", "muted", "hidden")), "État de piste invalide")
        clips = t["clips"]
        require(isinstance(clips, list) and len(clips) <= 500, "Clips invalides")
        for c in clips:
            from .effects import validate_effects, validate_caption
            base = {"id", "asset_id", "start", "source_in", "duration"}
            textual = t["type"] in ("text", "subtitle")
            if doc["schema_version"] == 2:
                require(isinstance(c, dict) and base <= set(c) <= base | ({"text"} if textual else {"effects"}), "Champs du clip invalides")
            else:
                fields(c, base)
            cid = ident(c["id"])
            aid = c["asset_id"]
            require(cid not in seen, "Clip ou référence invalide")
            seen.add(cid)
            start = integer(c["start"], 0, MAX_TIME)
            source = integer(c["source_in"], 0, MAX_TIME)
            duration = integer(c["duration"], 1, MAX_TIME)
            require(start + duration <= MAX_TIME, "Montage trop long")
            if textual:
                require(doc["schema_version"] == 2 and aid is None and source == 0, "Clip texte invalide")
                validate_caption(c.get("text"))
                continue
            ident(aid)
            require(aid in ids, "Clip ou référence invalide")
            a = assets[aid]
            if "effects" in c:
                validate_effects(c["effects"], duration, a["kind"])
            types = {"video": {"video", "image"}, "image": {"image"}, "overlay": {"video", "image"},
                     "narration": {"audio"}, "music": {"audio"}, "audio": {"audio"}}
            require(a["kind"] in types.get(t["type"], set()), "Média incompatible avec la piste")
            if a["kind"] == "image":
                require(source == 0, "Une image fixe ne peut être rognée à la source")
            else:
                require(source + duration <= a["duration_ticks"], "Clip au-delà du média")
    return encode(doc)
