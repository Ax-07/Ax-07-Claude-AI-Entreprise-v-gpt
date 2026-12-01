"""Profils CPU explicites, sans agrandissement du projet."""
from ..models import require

PROFILES = {
    "draft": (854, 480, 28, "veryfast", "128k"),
    "standard": (1280, 720, 23, "fast", "160k"),
    "high": (1920, 1080, 18, "medium", "192k"),
    "uhd": (3840, 2160, 16, "medium", "256k"),
}


def profile(name, settings):
    require(isinstance(name, str) and name in PROFILES, "Profil de rendu inconnu")
    long, short, crf, preset, bitrate = PROFILES[name]
    w, h = settings["width"], settings["height"]
    scale = min(1, long / max(w, h), short / min(w, h))
    return {"width": max(2, int(w*scale)//2*2), "height": max(2, int(h*scale)//2*2),
            "fps_num": settings["fps_num"], "fps_den": settings["fps_den"],
            "crf": crf, "preset": preset, "audio_bitrate": bitrate}
