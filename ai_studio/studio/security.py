"""Périmètre de stockage privé. Ne jamais accepter un chemin fourni par HTTP."""
import hashlib
import os
import stat
from pathlib import Path

from .models import StudioError


def checked(path, kind=None):
    """Rejette symlinks et reparse points Windows, même cassés."""
    p = Path(path)
    try:
        st = p.lstat()
    except FileNotFoundError:
        return p
    if stat.S_ISLNK(st.st_mode) or getattr(st, "st_file_attributes", 0) & 0x400:
        raise StudioError("Lien de stockage interdit")
    if kind == "dir" and not stat.S_ISDIR(st.st_mode):
        raise StudioError("Répertoire de stockage invalide")
    if kind == "file" and (not stat.S_ISREG(st.st_mode) or st.st_nlink != 1):
        raise StudioError("Fichier de stockage invalide")
    return p


def directory(path):
    p = checked(path, "dir")
    p.mkdir(mode=0o700, exist_ok=True)
    return checked(p, "dir")


def digest(path):
    h = hashlib.sha256()
    with checked(path, "file").open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def sync_dir(path):
    # Windows ne permet pas fsync sur un répertoire via os.open.
    if os.name != "nt":
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
