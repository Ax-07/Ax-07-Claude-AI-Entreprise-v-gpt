"""Pièce jointe propriétaire d'un export E1 validé ; jamais de chemin HTTP."""
import hashlib
import os
import re
import threading
from contextlib import contextmanager

from ..models import StudioError, Conflict, Missing, ident, require
from ..security import checked
from ..file_identity import OPEN_FLAGS, descriptor_identity, verify_path
from ..integration import source_scope
from .jobs import Queue
from .planner import require_render_rights
from .ffmpeg import MAX_OUTPUT

CHUNK = 128 * 1024
SLOTS = threading.BoundedSemaphore(2)


@contextmanager
def verified_export(store, jid):
    jid = ident(jid)
    queue = Queue(store)
    with store.access():
        with queue.transaction() as conn:
            job = queue.row(conn, jid)
        result = job["result"]
        require(job["status"] == "succeeded" and isinstance(result, dict), "Export non terminé")
        require(result.get("filename") == jid + "/result.mp4", "Référence de sortie invalide")
        size, sha = result.get("size"), result.get("sha256")
        require(type(size) is int and 0 < size <= MAX_OUTPUT and isinstance(sha, str)
                and re.fullmatch(r"[0-9a-f]{64}", sha), "Métadonnées de sortie invalides")
        ids = {c["asset_id"] for c in job["plan"]["clips"] if c["asset_id"] is not None}
        root = checked(queue.root, "dir")
        folder = checked(root / jid, "dir")
        path = checked(folder / "result.mp4", "file")
        try:
            fd = os.open(path, OPEN_FLAGS)
        except OSError:
            raise Missing("Fichier export introuvable") from None
        with os.fdopen(fd, "rb") as stream:
            identity = descriptor_identity(stream.fileno())
            require(identity[2] == size, "Export altéré")
            verify_path(path, identity)
            h = hashlib.sha256()
            remaining = size
            while remaining:
                data = stream.read(min(CHUNK, remaining))
                require(bool(data), "Export tronqué")
                h.update(data)
                remaining -= len(data)
            if stream.read(1) or h.hexdigest() != sha or descriptor_identity(stream.fileno()) != identity:
                raise Conflict("Export altéré : refaire le rendu")
            # Les droits sont vérifiés après le hash, au plus près de l'ouverture du téléchargement.
            # Ne jamais retenir la transaction commune pendant le transfert au navigateur.
            with source_scope(store, ids), store.transaction() as conn:
                require_render_rights(conn, job["plan"])
            checked(root, "dir")
            checked(folder, "dir")
            verify_path(path, identity)
            stream.seek(0)
            yield stream, size, identity


def serve(handler, store, jid):
    if (handler.headers.get("Sec-Fetch-Site") or "same-origin") not in ("same-origin", "none"):
        return handler._send(403, {"error": "Origine refusée"})
    origin = handler.headers.get("Origin")
    if origin is not None and origin != "http://" + handler.headers.get("Host", ""):
        return handler._send(403, {"error": "Origine refusée"})
    if not SLOTS.acquire(blocking=False):
        return handler._send(503, {"error": "Trop de téléchargements simultanés"})
    sent = False
    try:
        with verified_export(store, jid) as (stream, size, identity):
            handler.connection.settimeout(20)
            handler.send_response(200)
            for k, v in (("Content-Type", "video/mp4"), ("Content-Length", str(size)),
                         ("Content-Disposition", 'attachment; filename="montage-' + jid + '.mp4"'),
                         ("Cache-Control", "private, no-store"), ("X-Content-Type-Options", "nosniff"),
                         ("X-Frame-Options", "DENY"), ("Cross-Origin-Resource-Policy", "same-origin"),
                         ("Referrer-Policy", "no-referrer"), ("Content-Security-Policy", "default-src 'none'; sandbox")):
                handler.send_header(k, v)
            sent = True
            handler.end_headers()
            remaining = size
            while remaining:
                if descriptor_identity(stream.fileno()) != identity:
                    handler.close_connection = True
                    return
                data = stream.read(min(CHUNK, remaining))
                if not data or descriptor_identity(stream.fileno()) != identity:
                    handler.close_connection = True
                    return
                handler.wfile.write(data)
                remaining -= len(data)
    except (OSError, StudioError):
        if sent:
            handler.close_connection = True
            return
        raise
    finally:
        SLOTS.release()
