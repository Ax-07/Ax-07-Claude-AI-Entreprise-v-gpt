"""Contrat de sauvegarde P2 v1 : adaptateur FIXTURE exclusivement.

Pas de découverte dynamique, pas de chemin externe, pas de droit sur un vrai
store métier. La capture hors ligne et l'échange utilisent les mécanismes P0.
"""
import hashlib
import sqlite3
import tempfile
import zipfile
import stat
from contextlib import closing
from pathlib import Path

STORE = "p2-fixture-store"
ARCHIVE = STORE + ".zip"
LIMIT = 2 * 1024 * 1024
NAMES = {"fixture.sqlite", "document.txt"}


class SnapshotError(ValueError):
    pass


def present(cfg):
    path = Path(cfg.data_dir) / STORE
    return path.exists() or path.is_symlink()


def validate_tree(path):
    from .backup import _file_inventory
    if not path.is_dir() or path.is_symlink():
        raise SnapshotError("Store fictif non ordinaire.")
    inventory = _file_inventory(path)
    if set(inventory) != NAMES or {p.name for p in path.iterdir()} != NAMES:
        raise SnapshotError("Périmètre du store fictif inconnu ou fichiers auxiliaires présents.")
    if any((path / name).stat().st_size > LIMIT for name in NAMES):
        raise SnapshotError("Store fictif hors limites.")
    with closing(sqlite3.connect((path / "fixture.sqlite").resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as conn:
        if conn.execute("PRAGMA user_version").fetchone()[0] != 1 or conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise SnapshotError("Schéma fictif incompatible.")
        if conn.execute("SELECT type,name FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY name").fetchall() != [("table", "fixture")]:
            raise SnapshotError("Tables fictives incompatibles.")
        rows = conn.execute("SELECT id, revision, digest FROM fixture").fetchall()
        if len(rows) != 1 or rows[0][0] != "demo" or type(rows[0][1]) is not int or rows[0][1] < 1 or rows[0][2] != inventory["document.txt"]:
            raise SnapshotError("Référence du document fictif incohérente.")
    return inventory


def validate_archive(path):
    # Aucun extractall ici : liste exacte, tailles bornées, aucun lien.
    with zipfile.ZipFile(path) as archive, tempfile.TemporaryDirectory() as tmp:
        entries = archive.infolist()
        if len(entries) != len(NAMES) or {e.filename for e in entries} != NAMES:
            raise SnapshotError("Archive fictive incompatible.")
        for entry in entries:
            mode = (entry.external_attr >> 16) & 0xFFFF
            if entry.is_dir() or stat.S_ISLNK(mode) or entry.file_size > LIMIT:
                raise SnapshotError("Entrée fictive refusée.")
            data = archive.read(entry)
            if len(data) != entry.file_size:
                raise SnapshotError("Taille fictive incohérente.")
            (Path(tmp) / entry.filename).write_bytes(data)
        return validate_tree(Path(tmp))


def fixture_write(cfg, revision, data):
    """Recette de module coopératif : pas de création automatique en production."""
    from .module_maintenance import module_access
    if type(revision) is not int or revision < 1 or type(data) is not bytes or not 0 < len(data) <= LIMIT:
        raise SnapshotError("Fixture invalide.")
    # Exclusion entre écritures de fixture ; le verrou P0 partagé protège
    # aussi contre toute capture/restauration hors ligne simultanée.
    from .process_lock import acquire
    with module_access(cfg), acquire(cfg.db_path, exclusive=True, lock_name="p2.fixture.lock"):
        path = Path(cfg.data_dir) / STORE
        if present(cfg):
            validate_tree(path)
        path.mkdir(exist_ok=True)
        with closing(sqlite3.connect(path / "fixture.sqlite")) as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS fixture(id TEXT PRIMARY KEY, revision INTEGER, digest TEXT)")
            conn.execute("PRAGMA user_version=1")
            conn.execute("INSERT OR REPLACE INTO fixture VALUES ('demo',?,?)", (revision, hashlib.sha256(data).hexdigest()))
            (path / "document.txt").write_bytes(data)
            conn.commit()
        validate_tree(path)
