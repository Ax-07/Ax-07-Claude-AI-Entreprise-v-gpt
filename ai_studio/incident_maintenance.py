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


def verify_archived_documents(folder):
    """Diagnostic en lecture seule : comparer les octets ZIP aux preuves SQLite.

    Ne restaure aucun fichier, ne modifie aucun état, accepte un incident
    encore ouvert pour pouvoir examiner sa copie de conservation.
    """
    import hashlib
    import json
    import re
    import stat
    import zipfile
    from .isolated_evidence import _paths, MAX_FILES, MAX_FILE_BYTES, MAX_TOTAL_BYTES, EXTENSIONS
    folder = Path(folder)
    db_path = folder / "studio.db"
    try:
        if any(Path(str(db_path) + suffix).exists() or Path(str(db_path) + suffix).is_symlink()
               for suffix in ("-wal", "-shm", "-journal")):
            raise ValueError("Sidecar interdit")
        with closing(sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as conn:
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "kv" not in tables:
                return {"manifests": 0, "files": 0}
            rows = conn.execute("SELECT k,v FROM kv WHERE k GLOB 'isolated_manifest:v1:*' ORDER BY k").fetchall()
            count = 0
            if not rows:
                return {"manifests": 0, "files": 0}
            with zipfile.ZipFile(folder / "livrables.zip") as z:
                index = {}
                for entry in z.infolist():
                    index.setdefault(entry.filename.casefold(), []).append(entry)
                for key, raw in rows:
                    m = json.loads(raw)
                    if (type(m) is not dict or set(m) != {"version","task_id","objective_id","attempt","files"}
                            or any(type(m[k]) is not int or m[k] <= 0 for k in ("version","task_id","objective_id","attempt"))
                            or m["version"] != 1
                            or key != f"isolated_manifest:v1:{m['task_id']}:{m['attempt']}"
                            or type(m["files"]) is not list or not 1 <= len(m["files"]) <= MAX_FILES):
                        raise ValueError("Identité du manifeste invalide")
                    task = conn.execute("SELECT objective_id,attempts,execution_scope,status,outcome,order_ref FROM tasks WHERE id=?",
                                        (m["task_id"],)).fetchone()
                    if (task is None or task[:4] != (m["objective_id"],m["attempt"],"isolated_document","done")
                            or task[4] not in ("completed","verified","rejected") or task[5] is not None):
                        raise ValueError("Identité de tâche divergente")
                    for item in m["files"]:
                        if (type(item) is not dict or set(item) != {"path","size","sha256"}
                                or type(item["size"]) is not int or not 0 < item["size"] <= MAX_FILE_BYTES
                                or type(item["sha256"]) is not str or not re.fullmatch(r"[0-9a-f]{64}",item["sha256"])):
                            raise ValueError("Preuve invalide")
                    rels = _paths(m["task_id"],[item["path"] for item in m["files"]])
                    if rels != [item["path"] for item in m["files"]] or sum(item["size"] for item in m["files"]) > MAX_TOTAL_BYTES:
                        raise ValueError("Liste de preuves invalide")
                    for item in m["files"]:
                        rel = item["path"]
                        matches = index.get(rel.casefold(),[])
                        if len(matches) != 1:
                            raise ValueError("Entrée absente ou ambiguë")
                        entry = matches[0]
                        mode = stat.S_IFMT(entry.external_attr >> 16)
                        if (entry.filename != rel or entry.is_dir() or mode not in (0,stat.S_IFREG)
                                or Path(rel).suffix.lower() not in EXTENSIONS or entry.file_size != item["size"]):
                            raise ValueError("Entrée non conforme")
                        h = hashlib.sha256()
                        size = 0
                        with z.open(entry) as stream:
                            while True:
                                block = stream.read(1024 * 1024)
                                if not block:
                                    break
                                size += len(block)
                                if size > item["size"]:
                                    raise ValueError("Taille divergente")
                                h.update(block)
                        if size != item["size"] or h.hexdigest() != item["sha256"]:
                            raise ValueError("Octets divergents")
                        count += 1
            return {"manifests":len(rows),"files":count}
    except (ValueError,TypeError,KeyError,OverflowError,OSError,RuntimeError,sqlite3.Error,zipfile.BadZipFile) as exc:
        raise IncidentMaintenanceRefused("Preuves documentaires de la sauvegarde incohérentes : examen manuel requis.") from exc
