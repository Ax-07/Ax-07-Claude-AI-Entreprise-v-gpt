"""Protection des preuves documentaires aux frontières de maintenance."""
from contextlib import contextmanager, closing
from pathlib import Path
import sqlite3

from .parallel_incident import KEY
from .process_lock import scheduler_gate, task_gate, finance_gate, MaintenanceBusy


class IncidentMaintenanceRefused(ValueError):
    pass


def require_no_incident(conn):
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='kv'").fetchone():
        if conn.execute("SELECT 1 FROM kv WHERE k=?", (KEY,)).fetchone():
            raise IncidentMaintenanceRefused("Incident documentaire non résolu : maintenance destructive refusée.")


@contextmanager
def destructive_gate(cfg, db):
    """Même ordre que la résolution propriétaire, durant sauvegarde et mutation."""
    try:
        with scheduler_gate(cfg.db_path), task_gate(cfg.db_path, exclusive=True), finance_gate(cfg.db_path, exclusive=True):
            require_no_incident(db.conn)
            if (db.one("SELECT 1 FROM budget_operations WHERE state IN ('active','uncertain') LIMIT 1")
                    or db.one("SELECT 1 FROM budget_reservations LIMIT 1")):
                raise IncidentMaintenanceRefused("Dépense non résolue : maintenance destructive refusée.")
            yield
    except MaintenanceBusy as exc:
        raise IncidentMaintenanceRefused("Accès actif : maintenance destructive différée.") from exc


def _evidence(path):
    path = Path(path)
    if not path.exists():
        return ()
    # Appelé uniquement hors ligne, sous la barrière P0 et sans sidecars.
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as conn:
        require_no_incident(conn)
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='kv'").fetchone():
            return ()
        return tuple(conn.execute(
            "SELECT k,v FROM kv WHERE k GLOB 'parallel_document_batch:v1:resolution:*' "
            "OR k GLOB 'isolated_manifest:v1:*' ORDER BY k"))


def require_safe_restore(live, archived):
    """Ni effacement, ni réintroduction d'incident, ni rollback de reçus/preuves."""
    try:
        if _evidence(live) != _evidence(archived):
            raise IncidentMaintenanceRefused("Historique des preuves documentaires différent : restauration refusée.")
    except (sqlite3.Error, OSError) as exc:
        raise IncidentMaintenanceRefused("Historique documentaire illisible : restauration refusée.") from exc
