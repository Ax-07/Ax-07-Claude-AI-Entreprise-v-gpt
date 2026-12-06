"""API du tableau de bord : fichiers de l'espace de travail, bibliothèque et prévisualisations des demandes.

Déplacé de server.py le 06/12/2026 (lot 10), sans changement de comportement."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

from .common import ApiError, _preview_file, _row


def studio(cfg, db) -> dict:
    """Vue propriétaire en lecture seule : aucun chemin local ni secret n'est retourné."""
    from ..video import channels
    from ..tts import provider_of, voice_of
    channel_rows = []
    for cid, ch in channels(cfg).items():
        channel_rows.append({"id": cid, **{k: ch.get(k) for k in
                             ("name", "active", "format", "voice", "privacy", "cadence_per_week")}, "voice_provider": provider_of(ch), "voice": voice_of(ch)})
    videos = [_row(r) for r in db.q(
        "SELECT id, channel, title, format, status, duration, task_id, approval_id, created_at, updated_at, youtube_id "
        "FROM videos ORDER BY id DESC LIMIT 150")]
    medias = [_row(r) for r in db.q(
        "SELECT id, title, description, source, status, width, height, approval_id, created_at "
        "FROM medias ORDER BY id DESC LIMIT 150")]
    return {"channels": channel_rows, "videos": videos, "medias": medias}


def page_preview(cfg, db, approval_id: int) -> bytes:
    a = db.approval(approval_id)
    if not a or a["action"] != "publish_page":
        raise ApiError(404, "Aucune page à prévisualiser")
    return json.loads(a["payload"])["html"].encode("utf-8")


PREVIEW_TYPES = {".html": "text/html; charset=utf-8", ".htm": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
                 ".md": "text/plain; charset=utf-8", ".txt": "text/plain; charset=utf-8", ".svg": "image/svg+xml",
                 ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".gif": "image/gif",
                 ".ico": "image/x-icon", ".woff2": "font/woff2", ".woff": "font/woff", ".pdf": "application/pdf"}


def video_preview(cfg, db, approval_id: int) -> bytes:
    """La vidéo exacte qui partira sur YouTube si tu valides (empreinte vérifiée), pour la regarder avant."""
    import hashlib
    a = db.approval(approval_id)
    if not a or a["action"] != "youtube_upload":
        raise ApiError(404, "Aucune vidéo à regarder")
    p = json.loads(a["payload"])
    f = _preview_file(cfg, p.get("file"), "videos")
    data = f.read_bytes()
    if hashlib.sha256(data).hexdigest() != p.get("sha256"):
        raise ApiError(409, "La vidéo a été modifiée depuis sa proposition : elle ne sera pas publiée.")
    return data


def media_preview(cfg, db, approval_id: int) -> tuple[bytes, str]:
    """L'image exacte soumise à ta validation (empreinte vérifiée)."""
    import hashlib
    a = db.approval(approval_id)
    if not a or a["action"] != "media":
        raise ApiError(404, "Aucune image à regarder")
    p = json.loads(a["payload"])
    f = _preview_file(cfg, p.get("file"), "medias")
    data = f.read_bytes()
    if hashlib.sha256(data).hexdigest() != p.get("sha256"):
        raise ApiError(409, "L'image a été modifiée depuis son dépôt.")
    return data, "image/png" if f.suffix.lower() == ".png" else "image/jpeg"


def deliverable_preview(cfg, db, approval_id: int, sub: str = "") -> tuple[bytes, str]:
    """Aperçu du livrable joint à un email en attente : page HTML, document, ou fichier d'une archive de site."""
    import zipfile
    from pathlib import PurePosixPath
    a = db.approval(approval_id)
    att = json.loads(a["payload"]).get("attachment") if a and a["action"] == "send_email" else None
    if not att:
        raise ApiError(404, "Aucun livrable à prévisualiser")
    payload = json.loads(a["payload"])
    if payload.get("attachment_sha256"):
        from ..outgoing import OutgoingError, frozen_path
        try:
            p = frozen_path(cfg, payload)                 # exactement le fichier qui partira si tu valides
        except OutgoingError as e:
            raise ApiError(409, str(e))
    else:
        base = cfg.workspace.resolve()
        p = (base / att).resolve()
        if base not in p.parents or not p.is_file():
            raise ApiError(404, "Livrable introuvable")
    if p.suffix.lower() == ".zip":
        sub = str(PurePosixPath("/" + (sub or "index.html"))).lstrip("/") or "index.html"
        if sub.endswith("/"):
            sub += "index.html"
        ctype = PREVIEW_TYPES.get(PurePosixPath(sub).suffix.lower())
        if not ctype:
            raise ApiError(404, "Type de fichier non prévisualisable")
        with zipfile.ZipFile(p) as z:
            names = [n for n in z.namelist() if not n.endswith("/")]
            top = names[0].split("/")[0] + "/" if names and all(n.startswith(names[0].split("/")[0] + "/") for n in names) else ""
            for cand in (top + sub, top + sub + "/index.html"):
                if cand in names:
                    return z.read(cand), PREVIEW_TYPES.get(PurePosixPath(cand).suffix.lower(), ctype)
        raise ApiError(404, f"{sub} absent de l'archive")
    ctype = PREVIEW_TYPES.get(p.suffix.lower())
    if not ctype:
        raise ApiError(404, "Type de fichier non prévisualisable")
    return p.read_bytes(), ctype


def _workspace_path(cfg, rel: str) -> Path:
    base = cfg.workspace.resolve()
    p = (base / (rel or ".").strip().lstrip("/\\")).resolve()
    if base != p and base not in p.parents:
        raise ApiError(400, "Chemin hors de l'espace de travail")
    return p


def files(cfg, db, limit: int = 300) -> list[dict]:
    """Les 300 fichiers les plus récents de l'espace de travail. Un seul stat par fichier (os.scandir, gratuit
    sous Windows) et sélection par tas plutôt qu'un tri complet (audit, constat 9 : centaines de vidéos)."""
    import heapq
    base = cfg.workspace.resolve()
    found = []
    stack = [str(base)]
    while stack:
        try:
            with os.scandir(stack.pop()) as it:
                for entry in it:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(entry.path)
                        elif entry.is_file():
                            st = entry.stat()
                            found.append((st.st_mtime, entry.path, st.st_size))
                    except OSError:
                        continue
        except OSError:
            continue
    out = []
    for mtime, path, size in heapq.nlargest(limit, found):
        out.append({"path": os.path.relpath(path, base).replace("\\", "/"), "size": size,
                    "modified": datetime.fromtimestamp(mtime, timezone.utc).isoformat(timespec="seconds")})
    return out


def file_download(cfg, rel: str) -> tuple[bytes, str]:
    p = _workspace_path(cfg, rel)
    if not p.is_file():
        raise ApiError(404, "Fichier introuvable")
    limit = 50 * 1024 * 1024
    if p.stat().st_size > limit:
        raise ApiError(413, "Fichier trop volumineux (50 Mo maximum)")
    with p.open("rb") as f:
        data = f.read(limit + 1)
    if len(data) > limit:
        raise ApiError(413, "Fichier trop volumineux")
    return data, p.name


def file_content(cfg, db, rel: str) -> dict:
    p = _workspace_path(cfg, rel)
    if not p.is_file():
        raise ApiError(404, "Fichier introuvable")
    with p.open("r", encoding="utf-8", errors="replace") as f:
        content = f.read(300_001)
    return {"path": rel, "content": content[:300_000], "truncated": len(content) > 300_000}


def library(db, query: str = "", item: int = 0):
    """Bibliothèque de recherches : liste (filtrée par mots-clés) ou contenu complet d'une entrée."""
    if item:
        r = db.one("SELECT * FROM web_cache WHERE id=?", (item,))
        if not r:
            raise ApiError(404, "Entrée introuvable")
        return dict(r)
    rows = db.cache_search(query, 60) if query.strip() else db.q("SELECT * FROM web_cache ORDER BY id DESC LIMIT 60")
    stats = db.one("SELECT COUNT(*) AS n, COALESCE(SUM(kind='search'),0) AS s FROM web_cache")
    return {"total": stats["n"], "searches": stats["s"],
            "items": [{"id": r["id"], "kind": r["kind"], "key": r["key"].split("|", 1)[-1] if r["kind"] == "search" else r["key"],
                       "agent": r["agent"], "task_id": r["task_id"], "created_at": r["created_at"], "size": len(r["content"])} for r in rows]}
