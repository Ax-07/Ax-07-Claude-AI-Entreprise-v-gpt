"""Maintenance propriétaire hors ligne du témoin P2.

Restituer uniquement une copie indépendante conservée après vérification d'un
état terminal, jamais recalculer un témoin depuis une base non ancrée.
Aucune route HTTP. Le compte OS de confiance et la preuve externe sont requis.
"""
import argparse
from contextlib import closing, contextmanager
import json
import os
from pathlib import Path
import sqlite3
import tempfile

from . import module_witness as mw
from .module_maintenance import _snapshot
from .process_lock import acquire, journal_path


def _external(cfg, path):
    path = Path(path).absolute()
    resolved = path.resolve()
    data = Path(cfg.data_dir).resolve()
    if path.is_symlink() or resolved == data or data in resolved.parents:
        raise mw.WitnessError("Copie indépendante hors du dossier de données requise.")
    return path


@contextmanager
def _terminal(cfg):
    from .backup import _require_no_sqlite_sidecars
    from . import schema_migrations as schema
    path = Path(cfg.db_path)
    with acquire(path, exclusive=True):
        if journal_path(path).exists() or not path.is_file() or path.is_symlink():
            raise mw.WitnessError("Base au repos et restauration terminée requises.")
        _require_no_sqlite_sidecars(path)
        # Contrôle des décisions et des réservations terminales avant accès.
        _snapshot(path)
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as conn:
            if conn.execute("PRAGMA integrity_check").fetchone() != ("ok",) or schema.check_version(conn, schema.STUDIO_MIGRATIONS) != len(schema.STUDIO_MIGRATIONS):
                raise mw.WitnessError("Base P2 incompatible.")
            yield conn


def _publish(path, digest):
    """Publication atomique sans remplacement ; une destination existante est préservée."""
    fd, temp = tempfile.mkstemp(prefix=".witness-copy-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump({"version": 1, "sha256": digest}, fh)
            fh.flush()
            os.fsync(fh.fileno())
        os.link(temp, path)  # échec si destination existante ou FS incompatible
        if os.name != "nt":
            directory = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
    finally:
        os.unlink(temp)


def export_terminal(cfg, destination):
    destination = _external(cfg, destination)
    with _terminal(cfg) as conn:
        mw.check(cfg.db_path, conn)
        digest = mw._read(mw.location(cfg.db_path))
        if digest is None or not mw.snapshot(conn):
            raise mw.WitnessError("Aucun témoin P2 terminal à exporter.")
        _publish(destination, digest)
        return digest


def recover_missing(cfg, source, *, expected_digest, confirmed):
    if confirmed is not True:
        raise mw.WitnessError("Confirmation propriétaire explicite requise.")
    source = _external(cfg, source)
    destination = mw.location(cfg.db_path)
    with _terminal(cfg) as conn:
        if destination.exists() or destination.is_symlink():
            raise mw.WitnessError("Témoin existant : aucun écrasement ou recul autorisé.")
        digest = mw._read(source)
        rows = mw.snapshot(conn)
        if digest is None or not rows or digest != expected_digest or digest != mw._digest(rows):
            raise mw.WitnessError("Preuve indépendante ou historique P2 divergent.")
        _publish(destination, digest)
        mw.check(cfg.db_path, conn)
        return digest


def main(argv=None):
    from .config import load_config
    parser = argparse.ArgumentParser(description="Témoin P2 : copie indépendante et récupération terminale hors ligne")
    parser.add_argument("action", choices=("export", "recover"))
    parser.add_argument("copy", type=Path)
    parser.add_argument("--expected-digest")
    parser.add_argument("--confirm", action="store_true")
    args = parser.parse_args(argv)
    try:
        cfg = load_config()
        if args.action == "export":
            print(export_terminal(cfg, args.copy))
        else:
            recover_missing(cfg, args.copy, expected_digest=args.expected_digest, confirmed=args.confirm)
            print("Témoin indépendant restitué ; aucune décision réactivée.")
    except (ValueError, RuntimeError, OSError, sqlite3.Error):
        parser.exit(1, "Maintenance refusée : conserver les preuves, vérifier le témoin et arrêter les accès.\n")


if __name__ == "__main__":
    main()
