"""Premier banc de concurrence : deux tâches documentaires, aucun client réel construit ici."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from threading import Lock

from .db import DB
from .llm import BudgetGuard
from .runner import run_task
from .workspace_io import ISOLATED_AGENTS


def eligible_pair(rows):
    """Respecter strictement les deux premières places, sans chercher plus loin."""
    if len(rows) < 2:
        return ()
    a, b = rows[:2]
    if (a["id"] == b["id"] or a["agent"] == b["agent"]
            or a["objective_id"] != b["objective_id"] or a["objective_id"] is None):
        return ()
    if any(t["execution_scope"] != "isolated_document" or t["agent"] not in ISOLATED_AGENTS
           or t["status"] != "pending" or t["order_ref"] is not None
           or t["created_by"] not in ("pdg", "chef_projet") for t in (a, b)):
        return ()
    return a, b


class BatchControl:
    """Admission des appels et arrêt coopératif dans un lot.

    Le verrou ne couvre que la réservation, jamais le transport. Une
    réservation déjà admise avant stop est un appel autorisé en cours ;
    aucun nouvel appel n'est admis après le point de linéarisation de stop.
    """
    def __init__(self, admission_check=None):
        self._lock = Lock()
        self._stopped = False
        self._admission_check = admission_check

    def stop(self):
        with self._lock:
            self._stopped = True

    def reserve(self, guard, *args, **kwargs):
        with self._lock:
            if self._stopped:
                return None
            try:
                if self._admission_check is not None:
                    self._admission_check()
                return guard.reserve(*args, **kwargs)
            except BaseException:
                self._stopped = True
                raise


def _worker(cfg, snapshot, client, batch):
    try:
        db = DB(cfg.db_path)
        try:
            # Chaque worker dispose de sa connexion et de ses réservations financières.
            status = run_task(cfg, db, client, BudgetGuard(cfg, db), snapshot, batch=batch)
            if status in ("blocked", "failed", "pending"):
                batch.stop()
            return status
        finally:
            db.conn.close()
    except BaseException:
        batch.stop()
        raise


def run_pair(cfg, db, pair, factory, *, forbidden_client=None, admission_check=None):
    """Appelé sous le scheduler_gate du cycle. Aucun nouveau départ après jointure.

    Les deux départs du lot sont autorisés ensemble, jamais un troisième.
    Toute exception est restituée après drainage ; récupération explicite
    si une tâche est encore running. Pas de nouvelle tentative implicite.
    """
    if (cfg.get("runtime", "isolated_documents_enabled", default=False) is not True
            or cfg.get("runtime", "parallel_documents_enabled", default=False) is not True
            or len(pair) != 2 or not eligible_pair(pair)
            or db.path == ":memory:" or not callable(factory)):
        raise ValueError("Lot parallèle non autorisé.")
    # Aucun partage du client historique ou d'un client mutable entre workers.
    try:
        clients = [factory(t["id"]) for t in pair]
        if (clients[0] is clients[1] or any(c is forbidden_client or not callable(getattr(c, "complete", None)) for c in clients)):
            raise ValueError("Clients distincts requis.")
    except Exception as exc:
        return [(None, exc), ("skipped", None)]
    results = []
    batch = BatchControl(admission_check)
    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="studio-doc") as pool:
        futures = [pool.submit(_worker, cfg, dict(t), c, batch) for t, c in zip(pair, clients)]
        for future in futures:
            try:
                results.append((future.result(), None))
            except Exception as exc:
                results.append((None, exc))
    return results
