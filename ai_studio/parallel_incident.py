"""Marqueur durable de lot documentaire et résolution propriétaire contrôlée.

Utilisé sous le scheduler_gate du cycle général. Un marqueur est posé avant
construction des clients, puis supprimé seulement au terme d'un lot réussi.
Une valeur inconnue ou malformée bloque aussi le moteur (fail closed).
Aucune suppression des preuves, aucune réconciliation financière implicite.
"""
from __future__ import annotations

import hashlib
import json
import re
from contextlib import contextmanager
from uuid import uuid4

from .db import iso

KEY = "parallel_document_batch:v1:unresolved"
MESSAGE = "Lot documentaire non résolu : arbitrage propriétaire requis avant tout nouveau cycle général."


def stopped_stats(db):
    if db.kv_get(KEY) is None:
        return None
    return {"ran": 0, "paused": None, "reviews": 0, "error": MESSAGE}


def begin_batch(db, pair):
    if (db.conn.in_transaction or len(pair) not in (1, 2)
            or len({t["id"] for t in pair}) != len(pair)):
        raise RuntimeError("Préparation du marqueur de lot invalide.")
    record = json.dumps({"version": 1 if len(pair) == 2 else 2, "id": uuid4().hex, "started_at": iso(),
                         "tasks": [{"id": t["id"], "attempt": t["attempts"] + 1,
                                    "objective_id": t["objective_id"]} for t in pair]},
                        sort_keys=True, separators=(",", ":"))
    from .process_lock import task_gate, finance_gate
    with task_gate(db.path, exclusive=True), finance_gate(db.path, exclusive=True), db.conn:
        db.conn.execute("BEGIN IMMEDIATE")
        db.conn.execute("INSERT INTO kv(k,v) VALUES (?,?)", (KEY, record))
    return record


def finish_batch(db, pair, marker, results):
    """Lever uniquement le marqueur de ce lot réussi, sous transaction.

    Les états incomplets, refus budgétaires, résultats ambigus et réservations
    restantes sont conservés pour examen. La vérification matérielle a eu lieu
    dans le runner ; on exige ici la trace durable de la tentative exacte.
    """
    if (len(pair) not in (1, 2) or len(results) != len(pair)
            or any(status != "done" or error is not None for status, error in results)):
        return False
    if db.conn.in_transaction:
        raise RuntimeError("Transaction de clôture de lot déjà ouverte.")
    with db.conn:
        db.conn.execute("BEGIN IMMEDIATE")
        if db.kv_get(KEY) != marker:
            raise RuntimeError("Marqueur de lot divergent.")
        from .isolated_evidence import manifest_key
        for t in pair:
            row = db.task(t["id"])
            attempt = t["attempts"] + 1
            if (not row or row["execution_scope"] != "isolated_document"
                    or row["objective_id"] != t["objective_id"] or row["order_ref"] is not None
                    or row["attempts"] != attempt or row["status"] != "done"
                    or row["outcome"] not in ("completed", "verified")
                    or not db.kv_get(manifest_key(t["id"], attempt))):
                return False
            if (db.one("SELECT 1 FROM budget_operations WHERE task_id=? AND state IN ('active','uncertain') LIMIT 1", (t["id"],))
                    or db.one("SELECT 1 FROM budget_reservations WHERE task_id=? LIMIT 1", (t["id"],))):
                return False
        cur = db.conn.execute("DELETE FROM kv WHERE k=? AND v=?", (KEY, marker))
        if cur.rowcount != 1:
            raise RuntimeError("Levée du marqueur de lot divergente.")
        return True

@contextmanager
def _resolution_gates(cfg):
    from .process_lock import scheduler_gate, task_gate, finance_gate
    with scheduler_gate(cfg.db_path), task_gate(cfg.db_path, exclusive=True), finance_gate(cfg.db_path, exclusive=True):
        yield


def _digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":")).encode("utf-8")).hexdigest()


def _snapshot(db):
    raw = db.kv_get(KEY)
    if raw is None:
        return None
    try:
        record = json.loads(raw)
        if (type(record) is not dict or set(record) != {"version","id","started_at","tasks"}
                or type(record["version"]) is not int or record["version"] not in (1, 2)
                or type(record["id"]) is not str or not re.fullmatch(r"[0-9a-f]{32}", record["id"])
                or type(record["started_at"]) is not str or len(record["started_at"]) > 64
                or type(record["tasks"]) is not list
                or len(record["tasks"]) != (2 if record["version"] == 1 else 1)):
            raise ValueError()
        for item in record["tasks"]:
            if (type(item) is not dict or set(item) != {"id","attempt","objective_id"}
                    or any(type(n) is not int or not 0 < n < 2**63 for n in item.values())):
                raise ValueError()
        if len(record["tasks"]) == 2 and (record["tasks"][0]["id"] == record["tasks"][1]["id"]
                or record["tasks"][0]["objective_id"] != record["tasks"][1]["objective_id"]):
            raise ValueError()
    except (ValueError, TypeError, KeyError) as exc:
        raise ValueError("Marqueur inconnu ou invalide : maintenance requise.") from exc
    from .isolated_evidence import manifest_key, partial_diagnostic
    tasks = []
    for item in record["tasks"]:
        row = db.task(item["id"])
        if (not row or row["execution_scope"] != "isolated_document"
                or row["objective_id"] != item["objective_id"] or row["order_ref"] is not None
                or row["attempts"] not in (item["attempt"]-1,item["attempt"])
                or row["status"] not in ("pending","running","blocked","failed","done","cancelled")
                or not db.one("SELECT 1 FROM objectives WHERE id=?", (item["objective_id"],))):
            raise ValueError("Identité ou état des tâches du lot divergent : maintenance requise.")
        proof = db.kv_get(manifest_key(row["id"],row["attempts"]))
        item_snapshot = {"id": row["id"], "objective_id": row["objective_id"],
                         "attempt": row["attempts"], "status": row["status"], "outcome": row["outcome"],
                         "row_sha256": _digest(dict(row)), "proof_sha256": _digest(proof) if proof is not None else None}
        diagnostic = partial_diagnostic(db, row["id"], row["objective_id"], row["attempts"])
        if diagnostic is not None:
            item_snapshot["partial_reason"] = diagnostic["reason"]
            item_snapshot["partial_sha256"] = _digest(diagnostic)
        tasks.append(item_snapshot)
    # Politique prudente : aucune réserve active/incertaine du moteur entier.
    operations = [tuple(r) for r in db.q("SELECT reservation_id,state FROM budget_operations "
                                         "WHERE state IN ('active','uncertain') ORDER BY reservation_id")]
    reservations = [tuple(r) for r in db.q("SELECT id FROM budget_reservations ORDER BY id")]
    return {"marker_sha256": _digest(raw), "batch_id": record["id"], "tasks": tasks,
            "operations": operations, "reservations": reservations}


def _assessment(cfg, db, snapshot):
    from .isolated_evidence import load_verified
    reasons = []
    if snapshot["operations"] or snapshot["reservations"]:
        reasons.append("Opérations financières actives ou incertaines à réconcilier.")
    for item in snapshot["tasks"]:
        if item["status"] == "running":
            reasons.append(f"Tâche #{item['id']} encore acquise : récupération préalable requise.")
        if item["status"] == "done" and item["outcome"] in ("completed","verified"):
            try:
                load_verified(cfg, db, item["id"], item["objective_id"])
            except (ValueError, OSError, RuntimeError):
                reasons.append(f"Preuve de réussite de la tâche #{item['id']} non vérifiable.")
    return reasons


def inspect_incident(cfg, db):
    with _resolution_gates(cfg):
        snapshot = _snapshot(db)
        if snapshot is None:
            return {"blocked": False}
        reasons = _assessment(cfg, db, snapshot)
        if _snapshot(db) != snapshot:
            raise ValueError("État modifié pendant le contrôle ; actualiser.")
        return {"blocked": True, "batch_id": snapshot["batch_id"], "digest": _digest(snapshot),
                "tasks": [{k:v for k,v in item.items() if k not in ("row_sha256","proof_sha256","partial_sha256")}
                          for item in snapshot["tasks"]],
                "financial_operations": len(snapshot["operations"]),
                "financial_reservations": len(snapshot["reservations"]),
                "can_resolve": not reasons, "reasons": reasons}


def resolve_incident(cfg, db, body):
    """Décision propriétaire : libérer le cycle, jamais rejouer le lot."""
    if (type(body) is not dict or set(body) != {"confirm","digest","note"}
            or body["confirm"] is not True or type(body["digest"]) is not str
            or not re.fullmatch(r"[0-9a-f]{64}",body["digest"])
            or type(body["note"]) is not str or not 10 <= len(body["note"].strip()) <= 1000):
        raise ValueError("Confirmation, empreinte et motif explicite requis.")
    from .log_privacy import redact
    with _resolution_gates(cfg):
        snapshot = _snapshot(db)
        if snapshot is None or _digest(snapshot) != body["digest"]:
            raise ValueError("État de l'incident périmé ; actualiser.")
        reasons = _assessment(cfg, db, snapshot)
        if reasons:
            raise ValueError("Résolution refusée : " + " ".join(reasons))
        if db.conn.in_transaction:
            raise RuntimeError("Transaction de résolution déjà ouverte.")
        with db.conn:
            db.conn.execute("BEGIN IMMEDIATE")
            if _snapshot(db) != snapshot:
                raise ValueError("État de l'incident modifié ; actualiser.")
            quarantined = []
            for item in snapshot["tasks"]:
                if item["status"] == "pending":
                    cur = db.conn.execute("UPDATE tasks SET status='blocked',updated_at=? "
                                          "WHERE id=? AND status='pending' AND attempts=?",
                                          (iso(), item["id"], item["attempt"]))
                    if cur.rowcount != 1:
                        raise RuntimeError("Quarantaine divergente.")
                    quarantined.append(item["id"])
            receipt = {"version":1,"batch_id":snapshot["batch_id"],"digest":body["digest"],
                       "resolved_at":iso(),"note":redact(body["note"].strip()),
                       "tasks":snapshot["tasks"],"quarantined":quarantined}
            db.conn.execute("INSERT INTO kv(k,v) VALUES (?,?)",
                            ("parallel_document_batch:v1:resolution:"+snapshot["batch_id"],
                             json.dumps(receipt,ensure_ascii=False,sort_keys=True)))
            db.conn.execute("INSERT INTO events(ts,agent,kind,message,task_id) VALUES (?,?,?,?,NULL)",
                            (iso(),"proprietaire","decision","Lot documentaire résolu : "+snapshot["batch_id"]+
                             " ; aucune relance automatique."))
            if db.conn.execute("DELETE FROM kv WHERE k=?", (KEY,)).rowcount != 1:
                raise RuntimeError("Levée du marqueur divergente.")
        return {"ok":True,"batch_id":snapshot["batch_id"],"quarantined":quarantined}
