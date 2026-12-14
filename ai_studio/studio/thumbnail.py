"""Vignettes locales bornées, sans chemin HTTP ni cache persistant."""
from collections import OrderedDict
import hashlib
from pathlib import Path
import subprocess
import tempfile
import threading

from .file_identity import descriptor_identity
from .media import FORMATS
from .models import StudioError, TICKS, require, integer
from .render.ffmpeg import tool
from .stream import verified_blob, CHUNK

SLOTS = threading.BoundedSemaphore(4)
CACHE = OrderedDict()
LOCK = threading.Lock()
MAX_ENTRIES = 128
MAX_JPEG = 128 * 1024


def thumbnail_tick(asset,tick):
    if tick is None:
        return asset["duration_ticks"]//10 if asset["kind"]=="video" else 0
    require(asset["kind"]=="video","Instant réservé aux vidéos")
    return integer(tick,0,asset["duration_ticks"]-1)


def thumbnail(cfg, store, aid, *, tick=None):
    # Toujours revérifier les droits et l'intégrité, même en cas de cache.
    with verified_blob(store, aid) as (source, asset, identity):
        require(asset["kind"] in ("video", "image"), "Aucune vignette visuelle")
        instant=thumbnail_tick(asset,tick)
        key = (asset["sha256"],instant)
        with LOCK:
            cached = CACHE.get(key)
            if cached is not None:
                CACHE.move_to_end(key)
                return cached
        # Décoder une copie privée vérifiée, jamais un chemin remplaçable du catalogue.
        with tempfile.TemporaryDirectory(prefix="studio-thumb-") as directory:
            path = Path(directory) / ("source" + asset["suffix"])
            output = Path(directory) / "thumbnail.jpg"
            digest = hashlib.sha256()
            with path.open("xb") as target:
                remaining = asset["size"]
                while remaining:
                    data = source.read(min(CHUNK, remaining))
                    require(bool(data), "Média tronqué")
                    target.write(data)
                    digest.update(data)
                    remaining -= len(data)
            require(digest.hexdigest() == asset["sha256"] and descriptor_identity(source.fileno()) == identity,
                    "Média altéré")
            demuxer = FORMATS[asset["suffix"]][0]
            args = [tool(cfg, "ffmpeg"), "-v", "error", "-nostdin", "-max_alloc", "67108864",
                    "-protocol_whitelist", "file", "-format_whitelist", demuxer,
                    "-threads", "1", "-f", demuxer]
            if demuxer == "mov":
                args += ["-enable_drefs", "0", "-use_absolute_path", "0"]
            if asset["kind"] == "video":
                args += ["-ss", f"{instant/TICKS:.9f}"]
            args += ["-i", str(path), "-map", "0:v:0", "-an", "-sn", "-dn", "-frames:v", "1",
                     "-filter_threads", "1", "-vf",
                     "scale=240:136:force_original_aspect_ratio=decrease:force_divisible_by=2,pad=240:136:(ow-iw)/2:(oh-ih)/2,setsar=1",
                     "-c:v", "mjpeg", "-threads", "1", "-q:v", "5", "-f", "image2", str(output)]
            try:
                subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, timeout=15, check=True)
                require(0 < output.stat().st_size <= MAX_JPEG, "Vignette hors limites")
                data = output.read_bytes()
                require(data.startswith(b"\xff\xd8") and data.endswith(b"\xff\xd9"), "Vignette invalide")
            except (OSError, subprocess.SubprocessError):
                raise StudioError("Vignette indisponible") from None
        with LOCK:
            CACHE[key] = data
            CACHE.move_to_end(key)
            while len(CACHE) > MAX_ENTRIES:
                CACHE.popitem(last=False)
        return data


def serve(handler, cfg, store, aid, *, tick=None):
    if (handler.headers.get("Sec-Fetch-Site") or "same-origin") not in ("same-origin", "none"):
        return handler._send(403, {"error": "Origine refusée"})
    origin = handler.headers.get("Origin")
    if origin is not None and origin != "http://" + handler.headers.get("Host", ""):
        return handler._send(403, {"error": "Origine refusée"})
    if not SLOTS.acquire(blocking=False):
        return handler._send(503, {"error": "Trop de vignettes simultanées"})
    try:
        data = thumbnail(cfg, store, aid) if tick is None else thumbnail(cfg, store, aid, tick=tick)
        handler.connection.settimeout(20)
        handler.send_response(200)
        for k, v in (("Content-Type", "image/jpeg"), ("Content-Length", str(len(data))),
                     ("Cache-Control", "private, no-store"), ("X-Content-Type-Options", "nosniff"),
                     ("Cross-Origin-Resource-Policy", "same-origin"), ("X-Frame-Options", "DENY"),
                     ("Content-Security-Policy", "default-src 'none'; sandbox")):
            handler.send_header(k, v)
        handler.end_headers()
        try:
            handler.wfile.write(data)
        except OSError:
            handler.close_connection = True
    finally:
        SLOTS.release()
