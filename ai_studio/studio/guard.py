"""Verrou interprocessus SQLite, sans fichier PID périmé ni suppression des données."""
from contextlib import contextmanager
import re
import sqlite3
from .models import Conflict, StudioError
from .security import checked, directory, sync_dir
from .repository import uid

STAGING = re.compile(r"upload-[a-zA-Z0-9_]+\.(mp4|mov|mkv|webm|wav|mp3|flac|png|jpe?g)\Z")


@contextmanager
def import_gate(store):
    with store.access():
        checked(store.root, "dir")
        lock = checked(store.root / "imports.sqlite3", "file")
        checked(lock.with_name(lock.name + "-journal"), "file")
        conn = sqlite3.connect(lock, timeout=0, isolation_level=None)
        try:
            try:
                conn.execute("BEGIN EXCLUSIVE")
            except sqlite3.OperationalError:
                raise Conflict("Import ou sauvegarde déjà en cours") from None
            recover_staging(store)
            yield
        finally:
            conn.close()

def recover_staging(store):
    # Sous verrou : seuls les temporaires connus d'un processus interrompu sont déplacés.
    # Pas de suppression ; quarantaine privée, également comptée dans le quota.
    stage = checked(store.staging, "dir")
    quarantine = directory(store.root / "quarantine")
    for p in stage.iterdir():
        if STAGING.fullmatch(p.name):
            checked(p, "file")
            dest = quarantine / (uid() + "-" + p.name)
            p.rename(dest)
    sync_dir(stage)
    sync_dir(quarantine)


def disk_usage(store):
    total = 0
    for folder in (store.blobs, store.staging, store.root / "quarantine"):
        checked(folder, "dir")
        if not folder.exists():
            continue
        for p in folder.iterdir():
            total += checked(p, "file").stat().st_size
    return total
