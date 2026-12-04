"""Marqueur durable de lot documentaire, sans port de levée propriétaire.

Utilisé sous le scheduler_gate du cycle général. Un marqueur est posé avant
construction des clients, puis supprimé seulement au terme d'un lot réussi.
Une valeur inconnue ou malformée bloque aussi le moteur (fail closed).
Aucune suppression des preuves, aucune réconciliation financière implicite.
"""
from __future__ import annotations

import json
from uuid import uuid4

from .db import iso

KEY = "parallel_document_batch:v1:unresolved"
MESSAGE = "Lot documentaire non résolu : arbitrage propriétaire requis avant tout nouveau cycle général."


def stopped_stats(db):
    if db.kv_get(KEY) is None:
        return None
    return {"ran": 0, "paused": None, "reviews": 0, "error": MESSAGE}


def begin_batch(db, pair):
    if db.conn.in_transaction or len(pair) != 2 or pair[0]["id"] == pair[1]["id"]:
        raise RuntimeError("Préparation du marqueur de lot invalide.")
    record = json.dumps({"version": 1, "id": uuid4().hex, "started_at": iso(),
                         "tasks": [{"id": t["id"], "attempt": t["attempts"] + 1,
                                    "objective_id": t["objective_id"]} for t in pair]},
                        sort_keys=True, separators=(",", ":"))
    with db.conn:
        db.conn.execute("BEGIN IMMEDIATE")
        db.conn.execute("INSERT INTO kv(k,v) VALUES (?,?)", (KEY, record))
    return record


def finish_batch(db, pair, marker, results):
    """Lever uniquement le marqueur de ce lot réussi, sous transaction.

    Les états incomplets, refus budgétaires, résultats ambigus et réservations
    restantes sont conservés pour examen. La vérification matérielle a eu lieu
    dans le runner ; on exige ici la trace durable de la tentative exacte.
    """
    if len(results) != 2 or any(status != "done" or error is not None for status, error in results):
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
