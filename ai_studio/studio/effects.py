"""Propriétés F1 : valeurs entières bornées, aucun fragment de filtre FFmpeg."""
from .models import integer, require

DEFAULTS = {
    "volume":100, "gain_db":0, "audio_in":0, "audio_out":0,
    "scale":100, "x":0, "y":0, "rotation":0, "opacity":100,
    "video_in":0, "video_out":0,
}
AUDIO = {"volume","gain_db","audio_in","audio_out"}
VISUAL = set(DEFAULTS)-AUDIO


def validate_effects(effects, duration, kind):
    require(isinstance(effects,dict) and set(effects) <= set(DEFAULTS), "Propriété de clip inconnue")
    allowed = AUDIO if kind=="audio" else VISUAL if kind=="image" else set(DEFAULTS)
    require(set(effects) <= allowed, "Effet incompatible avec le média")
    e = {**DEFAULTS,**effects}
    integer(e["volume"],0,100)
    integer(e["gain_db"],-24,12)
    integer(e["scale"],25,200)
    integer(e["x"],-100,100)
    integer(e["y"],-100,100)
    integer(e["opacity"],0,100)
    require(type(e["rotation"]) is int and e["rotation"] in (0,90,180,270),"Rotation invalide")
    for a,b in (("audio_in","audio_out"),("video_in","video_out")):
        require(integer(e[a],0,duration)+integer(e[b],0,duration)<=duration,"Fondus plus longs que le clip")
    return e


def validate_caption(value):
    require(isinstance(value,str) and 0<len(value.strip())<=160 and len(value)<=160
            and all(c.isprintable() for c in value), "Texte de clip invalide (160 caractères maximum)")
    return value
