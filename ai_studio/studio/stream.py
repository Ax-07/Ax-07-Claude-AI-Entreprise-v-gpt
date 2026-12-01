"""Lecture propriétaire de blobs immuables, sans chemins fournis par HTTP."""
from contextlib import contextmanager
import hashlib
import os
import re
import threading

from .models import Missing, StudioError, ident, require
from .security import checked
from .file_identity import OPEN_FLAGS, descriptor_identity, verify_path

MIME = {".mp4":"video/mp4", ".mov":"video/quicktime", ".webm":"video/webm",
        ".mkv":"video/x-matroska", ".wav":"audio/wav", ".mp3":"audio/mpeg",
        ".flac":"audio/flac", ".png":"image/png", ".jpg":"image/jpeg", ".jpeg":"image/jpeg"}
CHUNK = 128 * 1024
MAX_BYTES = 256 * 1024 * 1024
SLOTS = threading.BoundedSemaphore(12)


def byte_range(value, size):
    """Plage unique inclusive; None = réponse complète, ValueError = 416."""
    if value is None:
        return None
    match = re.fullmatch(r"bytes=([0-9]{0,20})-([0-9]{0,20})", value, re.ASCII)
    if not match or size <= 0:
        raise ValueError("Range invalide")
    a, b = match.groups()
    if not a:
        if not b or int(b) == 0:
            raise ValueError("Suffixe invalide")
        return max(0, size-int(b)), size-1
    start, end = int(a), min(int(b), size-1) if b else size-1
    if start >= size or end < start:
        raise ValueError("Range hors limites")
    return start, end


@contextmanager
def verified_blob(store, aid):
    with store.access():
        with store.transaction() as conn:
            row = conn.execute("SELECT * FROM studio_assets WHERE id=?", (ident(aid),)).fetchone()
            if row is None:
                raise Missing("Média introuvable")
            from .provenance import require_no_creative_use
            require_no_creative_use(conn,[aid])
            asset = dict(row)
        sha, suffix, size = asset["sha256"], asset["suffix"], asset["size"]
        require(isinstance(sha, str) and re.fullmatch(r"[a-f0-9]{64}",sha)
                and suffix in MIME and type(size) is int and 0 < size <= MAX_BYTES, "Catalogue invalide")
        checked(store.root,"dir")
        checked(store.blobs,"dir")
        path = checked(store.blobs / (sha+suffix),"file")
        try:
            fd = os.open(path, OPEN_FLAGS)
        except OSError:
            raise Missing("Média indisponible") from None
        with os.fdopen(fd,"rb") as stream:
            identity = descriptor_identity(stream.fileno())
            require(identity[2] == size, "Média altéré")
            verify_path(path, identity)
            h = hashlib.sha256()
            remaining = size
            while remaining:
                data = stream.read(min(CHUNK,remaining))
                require(bool(data), "Média tronqué")
                h.update(data)
                remaining -= len(data)
            require(not stream.read(1), "Média agrandi")
            require(h.hexdigest() == sha and identity == descriptor_identity(stream.fileno()),
                    "Média altéré")
            verify_path(path, identity)
            stream.seek(0)
            yield stream, asset, identity

def serve(handler, store, aid):
    if (handler.headers.get("Sec-Fetch-Site") or "same-origin") not in ("same-origin","none"):
        return handler._send(403,{"error":"Origine refusée"})
    origin = handler.headers.get("Origin")
    if origin is not None and origin != "http://"+handler.headers.get("Host",""):
        return handler._send(403,{"error":"Origine refusée"})
    if not SLOTS.acquire(blocking=False):
        return handler._send(503,{"error":"Trop de lectures simultanées"})
    sent = False
    try:
        with verified_blob(store,aid) as (stream,asset,identity):
            size = asset["size"]
            etag = '"'+asset["sha256"]+'"'
            ranges = handler.headers.get_all("Range") or []
            if_range = handler.headers.get("If-Range")
            try:
                if len(ranges)>1:
                    raise ValueError("Ranges multiples")
                partial = byte_range(ranges[0],size) if ranges and (not if_range or if_range==etag) else None
            except ValueError:
                handler.send_response(416)
                handler.send_header("Content-Range",f"bytes */{size}")
                handler.send_header("Accept-Ranges","bytes")
                handler.send_header("Content-Length","0")
                handler.send_header("Cache-Control","no-store")
                handler.send_header("Cross-Origin-Resource-Policy","same-origin")
                handler.send_header("X-Content-Type-Options","nosniff")
                sent = True
                handler.end_headers()
                return
            start,end = partial if partial else (0,size-1)
            handler.connection.settimeout(20)
            handler.send_response(206 if partial else 200)
            for k,v in (("Content-Type",MIME[asset["suffix"]]),("Content-Length",str(end-start+1)),
                        ("Accept-Ranges","bytes"),("ETag",etag),("Cache-Control","private, no-store"),
                        ("Content-Disposition","inline"),("X-Content-Type-Options","nosniff"),
                        ("X-Frame-Options","DENY"),("Referrer-Policy","no-referrer"),
                        ("Cross-Origin-Resource-Policy","same-origin"),("Content-Security-Policy","default-src 'none'; sandbox")):
                handler.send_header(k,v)
            if partial:
                handler.send_header("Content-Range",f"bytes {start}-{end}/{size}")
            sent = True
            handler.end_headers()
            stream.seek(start)
            remaining = end-start+1
            while remaining:
                if descriptor_identity(stream.fileno()) != identity:
                    handler.close_connection = True
                    return
                data = stream.read(min(CHUNK,remaining))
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
