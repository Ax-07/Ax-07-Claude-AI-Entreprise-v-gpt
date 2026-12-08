"""Import local non destructif, sous quota, sans playlist ni URL."""
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import tempfile

from .models import StudioError, TICKS, MAX_TIME, require, label
from .repository import asset_with_license, stamp, uid
from .guard import import_gate, disk_usage
from .security import checked, digest, sync_dir

FORMATS = {".mp4": ("mov", "video"), ".mov": ("mov", "video"),
           ".webm": ("matroska", "video"), ".mkv": ("matroska", "video"),
           ".wav": ("wav", "audio"), ".mp3": ("mp3", "audio"), ".flac": ("flac", "audio"),
           ".png": ("png_pipe", "image"), ".jpg": ("jpeg_pipe", "image"), ".jpeg": ("jpeg_pipe", "image")}
MAX_BYTES = 256 * 1024 * 1024
MAX_TOTAL = 4 * 1024 * 1024 * 1024


def filename(value):
    name = label(value, 180)
    require(not any(c in name for c in '/\\:') and name not in (".", ".."), "Nom de fichier interdit")
    suffix = Path(name).suffix.lower()
    require(suffix in FORMATS, "Format non autorisé")
    return name, suffix


def probe(cfg, path, suffix):
    from ..video import _which
    binary = _which(cfg, "ffprobe")
    if not binary:
        raise StudioError("FFprobe introuvable")
    demuxer, kind = FORMATS[suffix]
    cmd = [binary, "-v", "error", "-max_alloc", "67108864", "-probesize", "5000000",
           "-analyzeduration", "5000000", "-protocol_whitelist", "file", "-format_whitelist", demuxer,
           "-f", demuxer, "-show_entries", "stream=codec_type,codec_name,width,height,duration:format=duration",
           "-of", "json", "-i", str(path)]
    if demuxer == "mov":
        cmd[cmd.index("-i"):cmd.index("-i")] = ["-enable_drefs", "0", "-use_absolute_path", "0"]
    try:
        p = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                           timeout=20, check=True)
        require(len(p.stdout) <= 128_000, "Métadonnées trop volumineuses")
        result = json.loads(p.stdout)
        streams = result["streams"]
        require(0 < len(streams) <= 16, "Nombre de flux invalide")
        media = next((s for s in streams if s.get("codec_type") == ("audio" if kind == "audio" else "video")), None)
        require(media is not None, "Flux média absent")
        codec = media.get("codec_name", "")
        require(isinstance(codec, str) and re.fullmatch(r"[a-zA-Z0-9_]{1,64}", codec), "Codec inconnu")
        w, h = media.get("width"), media.get("height")
        if kind != "audio":
            require(type(w) is int and type(h) is int and 0 < w <= 8192 and 0 < h <= 8192, "Dimensions invalides")
        if kind == "image":
            require(codec == ("png" if suffix == ".png" else "mjpeg"), "Image invalide")
            duration = 0
        else:
            seconds = float(media.get("duration") or result["format"]["duration"])
            require(math.isfinite(seconds) and 0 < seconds <= MAX_TIME / TICKS, "Durée invalide")
            duration = int(seconds * TICKS)
            require(duration > 0, "Durée invalide")
        return kind, duration, w, h, codec
    except (subprocess.SubprocessError, OSError, KeyError, ValueError, TypeError, StopIteration) as e:
        if isinstance(e, StudioError):
            raise
        raise StudioError("Média illisible ou incompatible") from None


def import_stream(cfg, store, stream, name, length, expected_sha=None):
    with import_gate(store):
        return import_locked(cfg, store, stream, name, length, expected_sha)


def import_locked(cfg, store, stream, name, length, expected_sha=None, conn=None):
    from contextlib import nullcontext
    name, suffix = filename(name)
    require(type(length) is int and 0 < length <= MAX_BYTES, "Taille de média hors limites")
    checked(store.staging, "dir")
    checked(store.blobs, "dir")
    require(disk_usage(store) + length <= MAX_TOTAL + MAX_BYTES, "Quota physique de stockage atteint")
    # Un staging par requête, jamais le nom de l'utilisateur.
    fd, tmpname = tempfile.mkstemp(prefix="upload-", suffix=suffix, dir=store.staging)
    tmp = Path(tmpname)
    try:
        with os.fdopen(fd, "wb") as f:
            h = hashlib.sha256()
            remaining = length
            while remaining:
                chunk = stream.read(min(remaining, 1024 * 1024))
                require(isinstance(chunk, bytes) and 0 < len(chunk) <= remaining, "Import interrompu")
                f.write(chunk)
                h.update(chunk)
                remaining -= len(chunk)
            f.flush()
            os.fsync(f.fileno())
        sha = h.hexdigest()
        require(expected_sha is None or sha == expected_sha, "Le média validé a changé")
        kind, duration, w, height, codec = probe(cfg, tmp, suffix)
        with (store.transaction(True) if conn is None else nullcontext(conn)) as conn:
            existing = conn.execute("SELECT * FROM studio_assets WHERE sha256=?", (sha,)).fetchone()
            if existing:
                target = store.blobs / (sha + existing["suffix"])
                require(target.is_file() and digest(target) == sha, "Média stocké manquant ou altéré")
                return asset_with_license(conn, existing)
            used = conn.execute("SELECT COALESCE(SUM(size),0) FROM studio_assets").fetchone()[0]
            require(used + length <= MAX_TOTAL, "Quota de la médiathèque atteint")
            target = checked(store.blobs / (sha + suffix), "file")
            if target.exists():
                # Récupération après crash entre publication du fichier et commit SQLite.
                require(digest(target) == sha, "Collision de stockage")
            else:
                os.replace(tmp, target)
                sync_dir(store.blobs)
            aid = uid()
            conn.execute("INSERT INTO studio_assets VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                         (aid, sha, name, length, kind, duration, w, height, codec, suffix, stamp()))
            return asset_with_license(conn, conn.execute("SELECT * FROM studio_assets WHERE id=?", (aid,)).fetchone())
    finally:
        # Seulement le fichier temporaire créé par cette requête.
        tmp.unlink(missing_ok=True)


AGENT_VIDEO_UNUSABLE = {"rendering", "failed"}


def import_agent_video(cfg, store, db, vid):
    """Vidéo produite par l'agent Vidéo -> médiathèque du montage (08/12/2026).

    Le fichier rangé dans data/videos est relu et comparé à l'empreinte enregistrée au rendu ; l'import
    ne donne aucun droit : la licence du média reste « inconnue » jusqu'à ta déclaration.
    """
    with store.access():
        require(type(vid) is int and vid > 0, "Identifiant de vidéo invalide")
        row = db.one("SELECT file, sha256, status, slug FROM videos WHERE id=?", (vid,))
        require(row is not None, "Vidéo introuvable")
        require(row["status"] not in AGENT_VIDEO_UNUSABLE and row["file"] and row["sha256"],
                "Vidéo pas encore rendue ou en échec")
        root = checked(Path(cfg.data_dir) / "videos", "dir")
        try:
            relative = Path(row["file"]).absolute().relative_to(root.absolute())
        except ValueError:
            raise StudioError("Vidéo hors du dossier des rendus") from None
        require(".." not in relative.parts and bool(relative.parts), "Vidéo hors du dossier des rendus")
        p = root
        for part in relative.parts[:-1]:
            p = checked(p / part, "dir")
        p = checked(p / relative.name, "file")
        require(p.is_file(), "Fichier vidéo introuvable")
        name = label("agent-" + str(vid) + "-" + re.sub(r"[^A-Za-z0-9_-]+", "-", row["slug"] or "video")[:60], 120)
        with p.open("rb") as f:
            return import_stream(cfg, store, f, name + p.suffix.lower(), os.fstat(f.fileno()).st_size, row["sha256"])


def import_approved(cfg, store, db, mid):
    with store.access():
        return _import_approved(cfg,store,db,mid)


def _import_approved(cfg, store, db, mid):
    require(type(mid) is int and mid > 0, "Identifiant historique invalide")
    row = db.one("SELECT * FROM medias WHERE id=? AND status='approved'", (mid,))
    if row is None:
        raise StudioError("Capture historique non approuvée")
    root = checked(Path(cfg.data_dir) / "medias", "dir")
    path = Path(row["file"])
    # Pas de chemin utilisateur, vérification lexicale et de chaque composant.
    try:
        relative = path.absolute().relative_to(root.absolute())
    except ValueError:
        raise StudioError("Capture hors du périmètre autorisé") from None
    require(".." not in relative.parts and bool(relative.parts), "Capture hors périmètre")
    p = root
    for part in relative.parts[:-1]:
        p = checked(p / part, "dir")
    p = checked(p / relative.name, "file")
    require(p.is_file(), "Capture introuvable")
    with p.open("rb") as f:
        return import_stream(cfg, store, f, p.name, os.fstat(f.fileno()).st_size, row["sha256"])
