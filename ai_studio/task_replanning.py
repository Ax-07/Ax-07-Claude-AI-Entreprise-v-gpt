"""Réparation bornée du plan documentaire ; ni réexécution ni transfert d'autorisation."""
from __future__ import annotations

from .db import iso
from .log_privacy import redact

# Premier périmètre : prérequis de production documentaire, pas d'action commerciale.
PRODUCERS = frozenset(("recherche", "atelier", "developpement"))
MANAGERS = frozenset(("pdg", "chef_projet"))
MAX_REPLAN = 20


def _positive_id(value):
    return type(value) is int and 0 < value < 2**63


def _complete(row):
    return row["status"] == "done" and row["outcome"] in ("completed", "verified")


def _same_objective(row, oid):
    return row is not None and row["objective_id"] == oid and row["order_ref"] is None


def _approval_or_uncertainty(db, tid):
    return bool(db.one("SELECT 1 FROM approvals WHERE task_id=? OR review_task=?", (tid, tid))
                or db.one("SELECT 1 FROM budget_reservations WHERE task_id=?", (tid,))
                or db.one("SELECT 1 FROM budget_operations WHERE task_id=? AND state IN ('active','uncertain')", (tid,)))


def _untouched(db, row):
    if (row["execution_scope"] != "legacy" or row["status"] != "pending" or row["attempts"] != 0 or row["result"] is not None
            or row["outcome"] is not None or row["cost_usd"] != 0
            or row["created_by"] not in MANAGERS or row["agent"] in ("rh", "pdg")
            or _approval_or_uncertainty(db, row["id"])):
        return False
    tid = row["id"]
    # Ne pas recopier une tâche qui porte déjà une référence métier ou un historique
    # de facturation, même si sa colonne attempts a été remise à zéro.
    return not any(db.one(sql, (tid,)) for sql in (
        "SELECT 1 FROM costs WHERE task_id=?",
        "SELECT 1 FROM budget_operations WHERE task_id=?",
        "SELECT 1 FROM tasks WHERE parent_id=?",
        "SELECT 1 FROM sales WHERE task_id=?",
        "SELECT 1 FROM inbox WHERE task_id=?",
        "SELECT 1 FROM videos WHERE task_id=?",
        "SELECT 1 FROM web_cache WHERE task_id=?",
    ))


def replan(ctx, prerequisite_id, replacement_id, reason):
    db = ctx.db
    if (ctx.agent not in MANAGERS or ctx.task is None
            or not _positive_id(prerequisite_id) or not _positive_id(replacement_id)
            or prerequisite_id == replacement_id or not isinstance(reason, str)
            or not 15 <= len(reason.strip()) <= 500):
        return "Refusé : responsable, deux tâches distinctes et motif d'équivalence précis requis."
    if db.conn.in_transaction:
        return "Refusé : transaction ouverte."
    with db.conn:
        db.conn.execute("BEGIN IMMEDIATE")
        current = db.task(ctx.task["id"])
        old, replacement = db.task(prerequisite_id), db.task(replacement_id)
        if (not current or current["agent"] != ctx.agent or current["status"] != "running"
                or current["order_ref"] is not None or current["objective_id"] is None):
            return "Refusé : objectif piloté en cours requis (hors commande)."
        oid = current["objective_id"]
        obj = db.one("SELECT status,project_manager FROM objectives WHERE id=?", (oid,))
        if not obj or obj["status"] != "active" or not obj["project_manager"]:
            return "Refusé : objectif non actif ou non piloté."
        if (not _same_objective(old, oid) or not _same_objective(replacement, oid)
                or old["execution_scope"] != "legacy" or replacement["execution_scope"] != "legacy"
                or old["agent"] not in PRODUCERS or old["agent"] != replacement["agent"]
                or old["status"] not in ("failed", "blocked", "done")
                or _complete(old) or not _complete(replacement)
                or replacement_id <= prerequisite_id
                or not (replacement["result"] or "").strip()
                or _approval_or_uncertainty(db, prerequisite_id)
                or _approval_or_uncertainty(db, replacement_id)):
            return "Refusé : correction documentaire complète, même agent et objectif, sans validation ni dépense incertaine requise."
        # Les descendants historiques annulés restent dans le graphe : on ne
        # traverse pas une chaîne ancienne en supposant qu'elle a été réparée.
        rows = db.q(
            "WITH RECURSIVE descendants(id) AS ("
            " SELECT task_id FROM task_dependencies WHERE prerequisite_id=?"
            " UNION SELECT d.task_id FROM task_dependencies d JOIN descendants x ON d.prerequisite_id=x.id"
            ") SELECT id FROM descendants ORDER BY id LIMIT ?", (prerequisite_id, MAX_REPLAN + 1))
        ids = [row[0] for row in rows]
        if not ids or len(ids) > MAX_REPLAN or replacement_id in ids or current["id"] in ids:
            return "Refusé : plan absent, trop grand ou correction/coordinateur dépendant du travail en échec."
        tasks = [db.task(tid) for tid in ids]
        if any(not _same_objective(t, oid) or not _untouched(db, t) for t in tasks):
            return "Refusé : une étape dépendante a déjà commencé, est annulée ou porte un historique métier ; arbitrage nécessaire."
        if db.open_task_count() > int(ctx.cfg["runtime"]["max_open_tasks"]):
            return "Refusé : limite de tâches ouvertes déjà dépassée."
        incoming = {}
        for tid in ids:
            deps = [r[0] for r in db.q("SELECT prerequisite_id FROM task_dependencies WHERE task_id=? ORDER BY prerequisite_id", (tid,))]
            for pid in deps:
                p = db.task(pid)
                if not _same_objective(p, oid) or p["status"] == "cancelled":
                    return "Refusé : un autre prérequis manque ou est annulé ; arbitrage nécessaire."
            incoming[tid] = deps
        # Toutes les vérifications précèdent les écritures. L'ordre des IDs
        # est topologique (CHECK prerequisite_id < task_id du schéma v2).
        mapping = {}
        stamp = iso()
        safe_reason = redact(reason.strip())[:500]
        for task in tasks:
            tid = task["id"]
            new = db.conn.execute(
                "INSERT INTO tasks(title,description,agent,priority,parent_id,objective_id,created_by,depth,created_at,updated_at,order_ref,activity)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (task["title"], task["description"], task["agent"], task["priority"], task["parent_id"],
                 oid, task["created_by"], task["depth"], stamp, stamp, None, task["activity"])).lastrowid
            deps = sorted({replacement_id if pid == prerequisite_id else mapping.get(pid, pid) for pid in incoming[tid]})
            db.conn.executemany("INSERT INTO task_dependencies(task_id,prerequisite_id) VALUES (?,?)",
                                [(new, pid) for pid in deps])
            mapping[tid] = new
            db.conn.execute("UPDATE tasks SET status='cancelled',result=?,updated_at=? WHERE id=?",
                            (f"Plan remplacé par #{new} ; correction #{replacement_id} du prérequis #{prerequisite_id}. Motif : {safe_reason}", stamp, tid))
            db.conn.execute("INSERT INTO events(ts,agent,kind,message,task_id) VALUES (?,?,?,?,?)",
                            (stamp, ctx.agent, "delegation",
                             f"Replanification #{tid} → #{new} ; prérequis #{prerequisite_id} → #{replacement_id}. Motif : {safe_reason}", new))
    return "Plan reconstitué sans réexécution : " + ", ".join(f"#{old_id} → #{new_id}" for old_id, new_id in mapping.items()) + ". Les autres prérequis et validations restent applicables."
