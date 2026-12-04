"""Relance historique commune CLI/HTTP ; aucune réinitialisation de preuve isolée."""
from .parallel_incident import KEY


class RetryRefused(RuntimeError):
    pass


def retry_legacy(cfg, db, task_id=None):
    if cfg.get("runtime", "selected_text_enabled", default=False) is True:
        raise RetryRefused("Relance historique interdite en mode individuel")
    if task_id is not None and (type(task_id) is not int or task_id <= 0):
        raise RetryRefused("Identifiant de tâche invalide")
    if db.conn.in_transaction:
        raise RetryRefused("Transaction de relance déjà ouverte")
    with db.conn:
        db.conn.execute("BEGIN IMMEDIATE")
        if db.kv_get(KEY) is not None:
            raise RetryRefused("Incident documentaire non résolu : relance suspendue")
        if task_id is not None:
            row = db.task(task_id)
            if row is not None and row["execution_scope"] == "isolated_document":
                raise RetryRefused("Relance isolée interdite par ce port historique : arbitrage et reprise contrôlée requis.")
            # Une tâche individuelle déjà engagée reste exclue définitivement de ce port.
            # Préserver le contrat historique : zéro tâche modifiée, même si son coût
            # est incertain. Le contrôle global d'incident reste prioritaire.
            if db.one("SELECT 1 FROM budget_operations WHERE task_id=? "
                      "AND operation_key LIKE 'selected-text:v1:%'", (task_id,)):
                return 0
            if db.one("SELECT 1 FROM budget_operations WHERE task_id=? AND state IN ('active','uncertain')", (task_id,)) or db.one(
                    "SELECT 1 FROM budget_reservations WHERE task_id=?", (task_id,)):
                raise RetryRefused("Dépense non résolue : réconciliation préalable requise.")
        sql = ("UPDATE tasks SET status='pending', attempts=0 WHERE status IN ('failed','blocked') "
               "AND execution_scope='legacy' "
               "AND NOT EXISTS (SELECT 1 FROM budget_operations o WHERE o.task_id=tasks.id "
               "AND (o.operation_key LIKE 'selected-text:v1:%' OR o.state IN ('active','uncertain'))) "
               "AND NOT EXISTS (SELECT 1 FROM budget_reservations r WHERE r.task_id=tasks.id)")
        args = ()
        if task_id is not None:
            sql += " AND id=?"
            args = (task_id,)
        return db.conn.execute(sql, args).rowcount
