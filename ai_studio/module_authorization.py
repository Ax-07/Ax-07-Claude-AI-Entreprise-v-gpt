"""P2: autorisation propriétaire exacte, uniquement pour une recette simulée.

Le code hôte est de confiance. Aucun transport ni droit de génération réelle.
L'action dédiée ne passe jamais par le dispatch historique d'effets externes.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
import uuid
from decimal import Decimal
from contextlib import contextmanager

from . import approvals
from .db import iso
from .llm import BudgetGuard
from .module_contracts import ModuleContractError, current_task
from .module_finance import Reservation, _check_db, operation_key
from .process_lock import approval_gate

ACTION = "module_finance_simulation"
PREFIX = "module:p2:authorized:"
MODEL = "p2-simulation"
_FIELDS = {"version", "mode", "module", "operation", "agent", "task_id", "attempts",
           "order_ref", "model", "micros", "searches", "reference", "expires"}
_ID = re.compile(r"[A-Za-z0-9_-]{1,80}\Z")
_SHA = re.compile(r"[0-9a-f]{64}\Z")


def fixture_reference(asset_id, revision, content):
    """Référence opaque à un contenu fictif fourni par l'hôte, jamais à un chemin."""
    if (not isinstance(asset_id, str) or not _ID.fullmatch(asset_id)
            or type(revision) is not int or revision < 1
            or type(content) is not bytes or not 0 < len(content) <= 1024 * 1024):
        raise ModuleContractError("Référence fictive invalide.")
    return {"id": asset_id, "revision": revision, "sha256": hashlib.sha256(content).hexdigest()}


def digest(payload):
    return hashlib.sha256(approvals._canonical(payload).encode("utf-8")).hexdigest()


def key(payload):
    # Identité globale de l'opération, indépendamment de la demande d'approbation.
    return PREFIX + operation_key(payload["module"], payload["operation"]).removeprefix("module:p2:")


def validate(payload):
    if type(payload) is not dict or set(payload) != _FIELDS:
        raise ModuleContractError("Paramètres financiers inconnus ou incomplets.")
    if (type(payload["version"]) is not int or payload["version"] != 1
            or payload["mode"] != "simulation" or payload["model"] != MODEL
            or type(payload["micros"]) is not int or not 0 < payload["micros"] <= 1_000_000
            or type(payload["searches"]) is not int or payload["searches"] != 0
            or type(payload["task_id"]) is not int or payload["task_id"] < 1
            or type(payload["attempts"]) is not int or payload["attempts"] < 1
            or type(payload["expires"]) is not int
            or not isinstance(payload["agent"], str)
            or (payload["order_ref"] is not None and type(payload["order_ref"]) is not int)):
        raise ModuleContractError("Paramètres financiers invalides.")
    key(payload)
    ref = payload["reference"]
    if (type(ref) is not dict or set(ref) != {"id", "revision", "sha256"}
            or not isinstance(ref["id"], str) or not _ID.fullmatch(ref["id"])
            or type(ref["revision"]) is not int or ref["revision"] < 1
            or not isinstance(ref["sha256"], str) or not _SHA.fullmatch(ref["sha256"])):
        raise ModuleContractError("Référence fictive invalide.")


def _task_matches(db, payload):
    task = db.task(payload["task_id"])
    from .agents import ROLES
    if (task is None or payload["agent"] not in ROLES or task["agent"] != payload["agent"]
            or task["status"] != "running" or task["attempts"] != payload["attempts"]
            or task["order_ref"] != payload["order_ref"]):
        raise ModuleContractError("Contexte de tâche modifié.")
    if payload["expires"] <= int(time.time()):
        raise ModuleContractError("Autorisation expirée.")


def propose(ctx, *, module_id, operation_id, micros, reference):
    """Préparation par hôte de confiance, aucune approbation automatique."""
    _check_db(ctx.cfg, ctx.db)
    row = current_task(ctx)
    payload = {"version": 1, "mode": "simulation", "module": module_id,
               "operation": operation_id, "agent": ctx.agent, "task_id": row["id"],
               "attempts": row["attempts"], "order_ref": row["order_ref"], "model": MODEL,
               "micros": micros, "searches": 0, "reference": reference,
               "expires": int(time.time()) + 900}
    validate(payload)
    _task_matches(ctx.db, payload)
    aid = ctx.db.add_approval(ctx.agent, row["id"], ACTION, payload, "Réservation fictive P2")
    return {"id": aid, "digest": digest(payload), "payload": payload}


def decide_owner(cfg, db, aid, body):
    """Uniquement depuis le routeur propriétaire authentifié, Origin exact."""
    _check_db(cfg, db)
    if (type(body) is not dict or set(body) != {"decision", "digest"}
            or body["decision"] not in ("approve", "reject")
            or not isinstance(body["digest"], str) or not _SHA.fullmatch(body["digest"])):
        raise ModuleContractError("Décision et empreinte exactes requises.")
    with approval_gate(cfg.db_path):
        db.conn.execute("BEGIN IMMEDIATE")
        try:
            from .module_witness import check, seal
            check(db.path, db.conn)
            row = db.approval(aid)
            if row is None or row["action"] != ACTION:
                raise ModuleContractError("Demande financière inconnue.")
            payload = json.loads(row["payload"])
            validate(payload)
            if digest(payload) != body["digest"]:
                raise ModuleContractError("Empreinte de demande modifiée.")
            if row["status"] not in ("pending", "approved"):
                raise ModuleContractError("Demande déjà terminée.")
            if body["decision"] == "approve":
                if row["status"] != "pending":
                    raise ModuleContractError("Demande déjà approuvée.")
                from .legal import ready_for_owner
                if row["legal_block"] or not ready_for_owner(cfg, row):
                    raise ModuleContractError("Relecture juridique requise.")
                _task_matches(db, payload)
                token = uuid.uuid4().hex
                proof = approvals._authorization(row, payload, token)
                status = "approved"
            else:
                token = proof = None
                status = "rejected"
            cur = db.conn.execute(
                "UPDATE approvals SET status=?,exec_key=?,owner_authorization=?,decided_at=? "
                "WHERE id=? AND status=? AND payload=? AND action=?",
                (status, token, proof, iso(), aid, row["status"], row["payload"], ACTION))
            if cur.rowcount != 1:
                raise ModuleContractError("Décision concurrente.")
            seal(db.path, db.conn)
            db.conn.commit()
            return {"id": aid, "status": status, "digest": body["digest"]}
        except BaseException:
            db.conn.rollback()
            raise


def consume_in_transaction(cfg, db, aid, payload, *, agent, task_id, model, micros, searches, op_key, attempts):
    """Appelé uniquement dans la transaction R05, avant le COMMIT du reçu."""
    if not db.conn.in_transaction or type(aid) is not int or aid < 1:
        raise ModuleContractError("Autorisation financière requise.")
    validate(payload)
    if (agent, task_id, model, micros, searches, op_key, attempts) != (
            payload["agent"], payload["task_id"], payload["model"], payload["micros"],
            payload["searches"], key(payload), payload["attempts"]):
        raise ModuleContractError("Réservation différente de la demande autorisée.")
    _task_matches(db, payload)
    row = db.approval(aid)
    from .legal import ready_for_owner
    if (row is None or row["action"] != ACTION or row["status"] != "approved"
            or row["agent"] != agent or row["task_id"] != task_id or row["legal_block"]
            or not ready_for_owner(cfg, row) or not approvals._authorized(row, payload)):
        raise ModuleContractError("Autorisation absente, révoquée ou modifiée.")
    cur = db.conn.execute("UPDATE approvals SET status='consumed',result='Réservation R05 simulée' "
                          "WHERE id=? AND status='approved' AND owner_authorization=?",
                          (aid, row["owner_authorization"]))
    if cur.rowcount != 1:
        raise ModuleContractError("Autorisation déjà consommée.")


@contextmanager
def reserve_authorized(ctx, aid, payload, *, asset_id, revision, fixture_content):
    """Aucun effet externe ; vérifier le contenu exact avant la réserve fictive."""
    _check_db(ctx.cfg, ctx.db)
    row = current_task(ctx)
    validate(payload)
    ref = payload["reference"]
    if fixture_reference(asset_id, revision, fixture_content) != ref:
        raise ModuleContractError("Référence fictive modifiée.")
    guard = BudgetGuard(ctx.cfg, ctx.db)
    rid = guard.reserve_fixed(ctx.agent, row["id"], MODEL, Decimal(payload["micros"]) / Decimal(1_000_000),
                              operation_key=key(payload), searches=0, expected_attempts=row["attempts"],
                              authorization_id=aid, authorization_payload=payload)
    reservation = Reservation(guard, rid, ctx.agent, row["id"], MODEL)
    try:
        yield reservation
    finally:
        reservation.uncertain()


def receipt(cfg, db, aid):
    """Reçu propriétaire projeté depuis les tables existantes, sans secret."""
    _check_db(cfg, db)
    row = db.approval(aid)
    if row is None or row["action"] != ACTION:
        raise ModuleContractError("Demande financière inconnue.")
    payload = json.loads(row["payload"])
    validate(payload)
    result = db.one("SELECT reservation_id,state,reserved_usd,actual_usd,cost_id FROM budget_operations "
                    "WHERE operation_key=?", (key(payload),))
    if row["status"] == "consumed" and (result is None or row["result"] != f"R05:{result['reservation_id']}"):
        raise ModuleContractError("Reçu financier manquant ou incohérent.")
    return {"id": aid, "status": row["status"], "digest": digest(payload), "payload": payload,
            "reservation": dict(result) if row["status"] == "consumed" and result is not None else None}
