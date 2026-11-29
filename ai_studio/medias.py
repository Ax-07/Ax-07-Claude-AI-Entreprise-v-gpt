"""Médiathèque du Studio vidéo : les images (captures de l'app) que les agents peuvent mettre dans les vidéos.

Deux sources, une seule règle : l'agent n'utilise QUE des images au statut « approved ».
- Captures automatiques (`captures-app`) : l'app est lancée sur une base de DÉMONSTRATION aux données fictives, puis
  photographiée par Edge ou Chrome sans fenêtre. Aucune donnée réelle (prospects, clients, emails) ne peut y figurer :
  elles sont approuvées d'office.
- Captures du propriétaire : déposées dans data/medias/a-valider/. Le moteur les range et les place dans la file de
  validation (action « media »), où le propriétaire les regarde et confirme qu'aucune donnée personnelle n'y figure.

Chaque image est figée par son empreinte SHA-256 : ce qui a été validé est exactement ce qui est monté.
"""
from __future__ import annotations

import hashlib
import shutil
import struct
from pathlib import Path

IMAGE_EXT = {".png", ".jpg", ".jpeg"}


def medias_dir(cfg) -> Path:
    return Path(cfg.data_dir) / "medias"


def inbox(cfg) -> Path:
    return medias_dir(cfg) / "a-valider"


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def image_size(path: Path) -> tuple[int, int] | None:
    """Largeur et hauteur d'un PNG ou d'un JPEG (bibliothèque standard uniquement)."""
    with open(path, "rb") as f:
        head = f.read(26)
        if head[:8] == b"\x89PNG\r\n\x1a\n" and head[12:16] == b"IHDR":
            return struct.unpack(">II", head[16:24])
        if head[:2] != b"\xff\xd8":
            return None
        f.seek(2)
        while True:
            b = f.read(1)
            while b and b != b"\xff":
                b = f.read(1)
            while b == b"\xff":
                b = f.read(1)
            if not b:
                return None
            marker = b[0]
            if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
                continue
            seg = f.read(2)
            if len(seg) < 2:
                return None
            length = struct.unpack(">H", seg)[0]
            if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                data = f.read(5)
                h, w = struct.unpack(">HH", data[1:5])
                return w, h
            f.seek(length - 2, 1)


def register(cfg, db, path: Path, title: str, description: str, source: str, key: str | None = None,
             status: str = "pending") -> int:
    """Enregistre (ou met à jour, même clé) une image déjà rangée dans data/medias."""
    from .db import iso
    size = image_size(path) or (0, 0)
    digest = _sha(path)
    row = db.one("SELECT id FROM medias WHERE key=?", (key,)) if key else None
    if row:
        db.run("UPDATE medias SET file=?, title=?, description=?, sha256=?, width=?, height=?, status=?, updated_at=? "
               "WHERE id=?", (str(path), title, description, digest, size[0], size[1], status, iso(), row["id"]))
        return row["id"]
    return db.run("INSERT INTO medias(key, file, title, description, source, status, sha256, width, height, created_at, "
                  "updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                  (key, str(path), title, description, source, status, digest, size[0], size[1], iso(), iso()))


def scan_inbox(cfg, db) -> list[int]:
    """Images déposées par le propriétaire : rangées, enregistrées « en attente » et soumises à sa validation."""
    box = inbox(cfg)
    if not box.is_dir():
        box.mkdir(parents=True, exist_ok=True)
        return []
    created = []
    dest = medias_dir(cfg) / "proprietaire"
    for f in sorted(box.iterdir()):
        if not f.is_file() or f.suffix.lower() not in IMAGE_EXT:
            continue
        if not image_size(f):
            continue                                    # fichier illisible ou en cours de copie : retenté au cycle suivant
        digest = _sha(f)
        if db.one("SELECT 1 FROM medias WHERE sha256=?", (digest,)):
            f.unlink(missing_ok=True)                   # déjà connue
            continue
        dest.mkdir(parents=True, exist_ok=True)
        target = dest / f"{digest[:12]}{f.suffix.lower()}"
        shutil.copyfile(f, target)
        title = f.stem.replace("_", " ").replace("-", " ").strip()[:80] or "Capture"
        mid = register(cfg, db, target, title, "", "proprietaire", key=f"owner-{digest[:12]}")
        aid = db.add_approval("systeme", None, "media", {"media_id": mid, "title": title, "file": str(target),
                                                          "sha256": digest, "name": f.name},
                              "Image déposée dans data/medias/a-valider : à vérifier avant que les agents puissent "
                              "l'utiliser dans une vidéo publique (aucune donnée personnelle, aucun secret).")
        db.run("UPDATE medias SET approval_id=? WHERE id=?", (aid, mid))
        f.unlink(missing_ok=True)
        created.append(mid)
    return created


def decide(db, payload: dict, approve: bool, note: str = "") -> str:
    from .db import iso
    mid = payload.get("media_id")
    row = db.one("SELECT * FROM medias WHERE id=?", (mid,))
    if not row:
        return "image introuvable"
    if approve:
        if not Path(row["file"]).is_file() or _sha(Path(row["file"])) != row["sha256"]:
            db.run("UPDATE medias SET status='rejected', updated_at=? WHERE id=?", (iso(), mid))
            return "l'image a été modifiée depuis son dépôt : refusée, dépose-la de nouveau"
        title = (note or "").strip()[:80] or row["title"]
        db.run("UPDATE medias SET status='approved', title=?, updated_at=? WHERE id=?", (title, iso(), mid))
        return f"image n°{mid} « {title} » utilisable dans les vidéos"
    db.run("UPDATE medias SET status='rejected', updated_at=? WHERE id=?", (iso(), mid))
    return f"image n°{mid} écartée"


def approved(db) -> list:
    return db.q("SELECT * FROM medias WHERE status='approved' ORDER BY source, id")


def get_approved(db, mid) -> dict | None:
    """Image utilisable : approuvée ET identique à la version validée."""
    try:
        row = db.one("SELECT * FROM medias WHERE id=? AND status='approved'", (int(mid),))
    except (TypeError, ValueError):
        return None
    if not row or not Path(row["file"]).is_file() or _sha(Path(row["file"])) != row["sha256"]:
        return None
    return dict(row)
