"""Primitives d'écriture dans l'espace de travail (verrou, écriture atomique, refus des alias).

Ce n'est pas un bac à sable OS : les processus externes ou modifications manuelles
ne participent pas aux verrous coopératifs.
"""
from __future__ import annotations

import os
import stat
import tempfile
from contextlib import contextmanager
from pathlib import Path

from .process_lock import acquire

def no_alias(base, path):
    """Refuse liens symboliques, jonctions/reparse points et fichiers multiliés.

    La vérification est coopérative : un tiers qui change les chemins entre
    cette vérification et l'ouverture n'est pas couvert.
    """
    parts = path.relative_to(base).parts
    p = base
    for part in parts:
        p = p / part
        try:
            s = p.lstat()
        except FileNotFoundError:
            continue
        if (stat.S_ISLNK(s.st_mode)
                or getattr(s, "st_file_attributes", 0) & 0x400
                or (stat.S_ISREG(s.st_mode) and s.st_nlink > 1)):
            raise ValueError("Refusé : alias de fichier ou dossier non autorisé.")
        if not (stat.S_ISDIR(s.st_mode) or stat.S_ISREG(s.st_mode)):
            raise ValueError("Refusé : type de fichier non ordinaire.")


def walk_files(base, folder):
    """Parcours sans suivre d'alias, y compris les jonctions Windows."""
    no_alias(base, folder)
    for root, dirs, files in os.walk(folder, followlinks=False):
        root = Path(root)
        for name in sorted(dirs):
            no_alias(base, root / name)
        for name in sorted(files):
            p = root / name
            no_alias(base, p)
            if p.is_file():
                yield p


@contextmanager
def write_gate(cfg):
    """Verrou global des écritures dans l'espace de travail."""
    with acquire(cfg.db_path, exclusive=True, lock_name="studio.workspace-write.lock"):
        yield


@contextmanager
def atomic_output(dest):
    """Prépare dans le même dossier ; conserve l'ancienne version si erreur."""
    dest = Path(dest)
    fd, name = tempfile.mkstemp(prefix=".ecriture-", suffix=".tmp", dir=dest.parent)
    os.close(fd)
    tmp = Path(name)
    try:
        yield tmp
        os.replace(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)


def write_text(cfg, dest, content, append=False, limit=200_000):
    data = content.encode("utf-8")
    with write_gate(cfg):
        old_size = dest.stat().st_size if append and dest.is_file() else 0
        if limit is not None and old_size + len(data) > limit:
            raise ValueError("Refusé : fichier trop gros (200 Ko max).")
        dest.parent.mkdir(parents=True, exist_ok=True)
        with atomic_output(dest) as tmp:
            with tmp.open("wb") as out:
                if old_size:
                    import shutil
                    with dest.open("rb") as original:
                        shutil.copyfileobj(original, out)
                out.write(data)
        return old_size + len(data)
