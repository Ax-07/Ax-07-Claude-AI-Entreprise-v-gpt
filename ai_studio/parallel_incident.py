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
            # Une correction passe par le reçu de substitution et sa reprise,
            # jamais par la clôture ordinaire du lot.
            if row and db.kv_get(repair_task_key(row["id"])) is not None:
                return False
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


def _snapshot(db, *, marker=None):
    raw = db.kv_get(KEY) if marker is None else marker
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


def _assessment(cfg, db, snapshot, *, verify_files=True):
    from .isolated_evidence import load_verified
    reasons = []
    if snapshot["operations"] or snapshot["reservations"]:
        reasons.append("Opérations financières actives ou incertaines à réconcilier.")
    for item in snapshot["tasks"]:
        if item["status"] == "running":
            reasons.append(f"Tâche #{item['id']} encore acquise : récupération préalable requise.")
        if verify_files and item["status"] == "done" and item["outcome"] in ("completed","verified"):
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


def repair_key(objective_id):
    return f"isolated_repair:v1:objective:{objective_id}"


def inspect_repair_candidate(cfg, db):
    """Préqualification documentaire en lecture seule, sans autorisation ni réservation.

    Une candidature ne libère jamais le lot et ne permet ni de rejouer une
    tâche, ni d'exclure un résultat partiel de la clôture de mission.
    """
    with _resolution_gates(cfg):
        return _inspect_repair_locked(cfg, db)


def _repair_scope_digest(db, objective_id):
    """Figer la demande et les consignes durables pendant le parcours correctif."""
    obj = db.one("SELECT text,activity FROM objectives WHERE id=?", (objective_id,))
    if obj is None:
        raise ValueError("Objectif correctif introuvable.")
    return _digest({"objective":dict(obj),
                    "instruction":db.kv_get(f"mission_instruction:objectif:{objective_id}"),
                    "anchor":db.kv_get(f"mission_instruction_anchor:objectif:{objective_id}")})


def _check_repair_scope(db, record):
    if _repair_scope_digest(db,record["objective_id"]) != record["scope_sha256"]:
        raise ValueError("Consigne ou périmètre correctif modifié : arbitrage nécessaire.")


def _repair_followup_ready(db, objective_id, replacement_id=None):
    """Refuser avant dépense les autres travaux ouverts incompatibles avec la reprise."""
    opened = [r for r in db.q("SELECT * FROM tasks WHERE objective_id=? "
                              "AND status IN ('pending','running','blocked') ORDER BY id",(objective_id,))
              if r["id"] != replacement_id]
    # Le worker crée un suivi si aucun n'existe. Un suivi existant doit être
    # celui que le moteur peut compléter sans déplacer de dépendances.
    if not opened:
        return True
    if len(opened) != 1:
        return False
    pm = opened[0]
    return (pm["agent"] == "chef_projet" and pm["status"] == "pending"
            and pm["execution_scope"] == "legacy" and pm["created_by"] == "systeme"
            and pm["attempts"] == 0 and not db.one(
                "SELECT 1 FROM task_dependencies WHERE task_id=? LIMIT 1",(pm["id"],)))


def _inspect_repair_locked(cfg, db, *, verify_files=True, prepared=None):
    """Sous les trois verrous ; verify_files=False réservé à la revérification SQL."""
    from .isolated_evidence import load_verified
    from .workspace_io import ISOLATED_AGENTS
    snapshot = _snapshot(db)
    if snapshot is None:
        return {"eligible": False, "reasons": ["Aucun incident documentaire à examiner."]}
    reasons = _assessment(cfg, db, snapshot, verify_files=verify_files)
    record = json.loads(db.kv_get(KEY))  # validé par _snapshot
    expected = {item["id"]: item["attempt"] for item in record["tasks"]}
    tasks = snapshot["tasks"]
    partial = [t for t in tasks if t["status"] == "done" and t["outcome"] == "partial"]
    if len(partial) != 1:
        reasons.append("Une seule tâche partielle est admissible dans ce premier périmètre.")
    if any(t["status"] != "done" or t["attempt"] != expected[t["id"]]
           or t["outcome"] not in ("completed", "verified", "partial") for t in tasks):
        reasons.append("Toutes les tentatives du lot doivent être terminées et identifiées.")
    if any(t.get("partial_reason") != "explicit_partial" or t["proof_sha256"] is not None
           for t in partial):
        reasons.append("Cause partielle non admissible : déclaration explicite sans preuve requise.")
    if (any(cfg.get("runtime", flag, default=False) is not True for flag in
            ("isolated_documents_enabled", "parallel_documents_enabled", "parallel_provider_clients_enabled"))
            or cfg.get("runtime", "selected_text_enabled", default=False) is not False
            or cfg.get("provider", default="auto") not in ("openai", "anthropic")):
        reasons.append("Configuration native documentaire explicite requise.")
    oid = tasks[0]["objective_id"]
    obj = db.one("SELECT status,project_manager,owner_check FROM objectives WHERE id=?", (oid,))
    if not obj or obj["status"] != "active" or obj["project_manager"] != "chef_projet" or obj["owner_check"] is not None:
        reasons.append("Objectif actif piloté, sans décision propriétaire préalable, requis.")
    if not _repair_followup_ready(db,oid,prepared["replacement_task_id"] if prepared is not None else None):
        reasons.append("Travaux ouverts incompatibles avec le suivi correctif.")
    existing = db.kv_get(repair_key(oid))
    if existing is not None and (prepared is None or json.loads(existing) != prepared):
        reasons.append("Une correction est déjà préparée pour cet objectif.")
    if db.one("SELECT 1 FROM approvals a JOIN tasks t ON (t.id=a.task_id OR t.id=a.review_task) "
              "WHERE t.objective_id=? LIMIT 1", (oid,)):
        reasons.append("Historique de validation dans la mission : arbitrage nécessaire.")
    if db.one("SELECT 1 FROM tasks WHERE objective_id=? AND order_ref IS NOT NULL LIMIT 1", (oid,)):
        reasons.append("Commande rattachée à la mission : arbitrage nécessaire.")
    candidate = None
    if len(partial) == 1:
        item = partial[0]
        tid = item["id"]
        row = db.task(tid)
        if (row["agent"] not in ISOLATED_AGENTS or row["created_by"] not in ("pdg", "chef_projet")
                or not (row["description"] or "").strip()):
            reasons.append("Producteur documentaire autorisé et consigne originale non vide requis.")
        if db.one("SELECT 1 FROM task_dependencies WHERE task_id=? OR prerequisite_id=? LIMIT 1", (tid, tid)):
            reasons.append("Dépendance de la tâche partielle : replanification préalable requise.")
        if db.one("SELECT 1 FROM tasks WHERE parent_id=? LIMIT 1", (tid,)):
            reasons.append("Sous-tâche existante : arbitrage nécessaire.")
        if any(db.one(sql, (oid,)) for sql in (
            "SELECT 1 FROM sales s JOIN tasks t ON t.id=s.task_id WHERE t.objective_id=? LIMIT 1",
            "SELECT 1 FROM inbox i JOIN tasks t ON t.id=i.task_id WHERE t.objective_id=? LIMIT 1",
            "SELECT 1 FROM videos v JOIN tasks t ON t.id=v.task_id WHERE t.objective_id=? LIMIT 1",
            "SELECT 1 FROM web_cache w JOIN tasks t ON t.id=w.task_id WHERE t.objective_id=? LIMIT 1",
        )):
            reasons.append("Historique externe dans la mission : arbitrage nécessaire.")
        # Toutes les autres productions de la mission doivent déjà être
        # attestées. Ne pas traiter une chaîne d'échecs comme un seul échec.
        others = db.q("SELECT id,status,outcome FROM tasks WHERE objective_id=? "
                      "AND execution_scope='isolated_document' AND id!=? ORDER BY id", (oid, tid))
        for other in others:
            if prepared is not None and other["id"] == prepared["replacement_task_id"]:
                continue
            if other["status"] != "done" or other["outcome"] not in ("completed", "verified"):
                reasons.append(f"Autre production #{other['id']} non terminée avec succès.")
                continue
            if verify_files:
                try:
                    load_verified(cfg, db, other["id"], oid)
                except (ValueError, OSError, RuntimeError):
                    reasons.append(f"Autre production #{other['id']} non attestée.")
        if db.open_task_count() + (0 if prepared is not None else 1) > int(cfg["runtime"]["max_open_tasks"]):
            reasons.append("Limite de tâches ouvertes atteinte.")
        candidate = {"task_id": tid, "attempt": item["attempt"], "objective_id": oid,
                     "agent": row["agent"], "execution_scope": "isolated_document"}
    if _snapshot(db) != snapshot:
        raise ValueError("État modifié pendant le contrôle ; actualiser.")
    return {"eligible": not reasons and candidate is not None, "batch_id": snapshot["batch_id"],
            "incident_digest": _digest(snapshot), "candidate": candidate if not reasons else None,
            "reasons": reasons}


def prepare_repair(cfg, db, incident_digest):
    """Préparation interne seulement : tâche bloquée et reçu atomiques.

    Aucun lancement, aucun transfert de preuve, aucune levée du marqueur.
    Une correction maximum par objectif, même après redémarrage.
    """
    if type(incident_digest) is not str or not re.fullmatch(r"[0-9a-f]{64}", incident_digest):
        raise ValueError("Empreinte d'incident exacte requise.")
    with _resolution_gates(cfg):
        if db.conn.in_transaction:
            raise RuntimeError("Transaction de préparation déjà ouverte.")
        plan = _inspect_repair_locked(cfg, db)
        if not plan["eligible"]:
            raise ValueError("Préparation refusée : " + " ".join(plan["reasons"]))
        if plan["incident_digest"] != incident_digest:
            raise ValueError("Incident périmé ; actualiser.")
        candidate = plan["candidate"]
        oid = candidate["objective_id"]
        snapshot = _snapshot(db)
        # Capturer aussi les autres tâches et leurs manifestes, sans lire les
        # fichiers sous la transaction d'écriture.
        from .missions import _isolated_closure_snapshot
        production = _isolated_closure_snapshot(db, oid)
        with db.conn:
            db.conn.execute("BEGIN IMMEDIATE")
            if (_snapshot(db) != snapshot or _isolated_closure_snapshot(db, oid) != production
                    or _inspect_repair_locked(cfg, db, verify_files=False) != plan):
                raise ValueError("Périmètre modifié pendant la préparation ; actualiser.")
            original = db.task(candidate["task_id"])
            remaining = _repair_remaining_micros(cfg, db, original)
            stamp = iso()
            # Ne pas appeler add_task : cette méthode valide et commit seule.
            # Copier uniquement le périmètre et la consigne originale, pas le
            # résultat partiel, les fichiers, les coûts ou les autorisations.
            replacement_id = db.conn.execute(
                "INSERT INTO tasks(title,description,agent,status,priority,parent_id,objective_id,"
                "created_by,depth,created_at,updated_at,order_ref,activity,execution_scope) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (("Correction : " + original["title"])[:120], original["description"],
                 original["agent"], "blocked", original["priority"], original["parent_id"], oid,
                 original["created_by"], original["depth"], stamp, stamp, None,
                 original["activity"], "isolated_document")).lastrowid
            receipt = {"version":1,"state":"prepared","objective_id":oid,
                       "batch_id":plan["batch_id"],"incident_digest":incident_digest,
                       "original_task_id":original["id"],"original_attempt":original["attempts"],
                       "original_sha256":_digest(dict(original)),
                       "replacement_task_id":replacement_id,
                       "replacement_sha256":_digest(dict(db.task(replacement_id))),
                       "prepared_limit_micros":max(0, remaining),
                       "scope_sha256":_repair_scope_digest(db,oid),
                       "prepared_at":stamp}
            db.conn.execute("INSERT INTO kv(k,v) VALUES (?,?)",
                            (repair_key(oid),json.dumps(receipt,sort_keys=True)))
            db.conn.execute("INSERT INTO kv(k,v) VALUES (?,?)",
                            (repair_task_key(replacement_id),str(oid)))
            db.conn.execute("INSERT INTO events(ts,agent,kind,message,task_id) VALUES (?,?,?,?,?)",
                            (stamp,"systeme","decision",
                             f"Correction #{replacement_id} préparée pour #{original['id']} ; bloquée, aucune exécution autorisée.",
                             replacement_id))
        return receipt


def _repair_remaining_micros(cfg, db, original):
    """Le plafond est estimé, arrondi prudemment comme BudgetGuard."""
    from .llm import BudgetGuard, _booked_micros, _micros, ROUND_FLOOR
    from .isolated_provider import _positive_number
    guard = BudgetGuard(cfg, db)
    caps = [cfg.get("budget", k) for k in ("daily_usd", "monthly_usd", "per_task_usd")]
    caps += [cfg.get("missions", "max_usd_per_mission"), guard._task_cap(original["id"])]
    if not all(_positive_number(cap) for cap in caps):
        raise ValueError("Plafonds explicites positifs requis.")
    # Ne pas donner un deuxième budget par tâche au remplacement. En cas de
    # divergence entre le résumé de tâche et le registre, retenir le plus élevé.
    spent = max(_booked_micros(original["cost_usd"]), _booked_micros(db.task_cost(original["id"])))
    task_left = _micros(caps[-1], ROUND_FLOOR) - spent
    return min(task_left, *(left for left, _ in guard._limits(original["id"])))


def _validate_prepared_repair(record, objective_id):
    try:
        if (type(record) is not dict or set(record) != {
                "version", "state", "objective_id", "batch_id", "incident_digest",
                "original_task_id", "original_attempt", "original_sha256",
                "replacement_task_id", "replacement_sha256", "prepared_limit_micros",
                "scope_sha256", "prepared_at"}
                or type(record["version"]) is not int or record["version"] != 1
                or record["state"] != "prepared"
                or type(record["objective_id"]) is not int or record["objective_id"] != objective_id
                or any(type(record[k]) is not int or not 0 < record[k] < 2**63
                       for k in ("original_task_id", "original_attempt", "replacement_task_id"))
                or record["replacement_task_id"] <= record["original_task_id"]
                or type(record["prepared_limit_micros"]) is not int or record["prepared_limit_micros"] < 0
                or type(record["prepared_at"]) is not str
                or any(type(record[k]) is not str or not re.fullmatch(r"[0-9a-f]{64}", record[k])
                       for k in ("incident_digest", "original_sha256", "replacement_sha256","scope_sha256"))
                or type(record["batch_id"]) is not str or not re.fullmatch(r"[0-9a-f]{32}", record["batch_id"])):
            raise ValueError()
    except (ValueError, TypeError, KeyError) as exc:
        raise ValueError("Reçu préparatoire absent, incompatible ou déjà autorisé.") from exc
    return record


def _prepared_repair(db, objective_id):
    try:
        record = json.loads(db.kv_get(repair_key(objective_id)))
    except (ValueError, TypeError) as exc:
        raise ValueError("Reçu préparatoire absent ou invalide.") from exc
    return _validate_prepared_repair(record, objective_id)


def repair_task_key(task_id):
    return f"isolated_repair:v1:task:{task_id}"


def repair_budget_record(db, task):
    """Lire le lien financier interne, sans fichier ni acquisition de verrou.

    Le lien par identifiant de tâche protège aussi contre un déplacement de
    mission. Un reçu ancien non indexé ne devient jamais une autorisation.
    """
    if task is None:
        return None
    tid, oid = task["id"], task["objective_id"]
    binding = db.kv_get(repair_task_key(tid))
    raw = db.kv_get(repair_key(oid)) if oid is not None else None
    if binding is None and raw is None:
        return None
    try:
        record = json.loads(raw)
        if type(record) is not dict:
            raise ValueError()
        if binding is None and record.get("replacement_task_id") != tid:
            return None
        if binding != str(oid) or record.get("replacement_task_id") != tid:
            raise ValueError()
        state = record.get("state")
        if state == "prepared":
            _validate_prepared_repair(record, oid)
        elif state == "authorized":
            prepared = {k:v for k,v in record.items()
                        if k not in ("prepared_digest","authorized_at","authorized_limit_micros")}
            prepared["state"] = "prepared"
            _validate_prepared_repair(prepared, oid)
            if (record.get("prepared_digest") != _digest(prepared)
                    or type(record.get("authorized_at")) is not str
                    or type(record.get("authorized_limit_micros")) is not int
                    or not 0 < record["authorized_limit_micros"] <= prepared["prepared_limit_micros"]):
                raise ValueError()
        else:
            raise ValueError()
        original = db.task(record["original_task_id"])
        if (not original or _digest(dict(original)) != record["original_sha256"]
                or original["objective_id"] != oid or original["outcome"] != "partial"
                or original["status"] != "done" or original["attempts"] != record["original_attempt"]
                or task["execution_scope"] != "isolated_document" or task["order_ref"] is not None
                or any(task[k] != original[k] for k in ("agent","description","created_by","activity","parent_id","depth","priority"))):
            raise ValueError()
    except (ValueError, TypeError, KeyError) as exc:
        raise ValueError("Lien financier correctif divergent : arbitrage requis.") from exc
    return record


def _repair_authorization_plan(cfg, db, record, *, verify_files=True):
    if cfg.get("runtime", "isolated_repair_enabled", default=False) is not True:
        raise ValueError("Autorisation corrective désactivée.")
    _check_repair_scope(db,record)
    plan = _inspect_repair_locked(cfg, db, verify_files=verify_files, prepared=record)
    if (not plan["eligible"] or plan["incident_digest"] != record["incident_digest"]
            or plan["batch_id"] != record["batch_id"]
            or plan["candidate"]["task_id"] != record["original_task_id"]
            or plan["candidate"]["attempt"] != record["original_attempt"]
            or plan["candidate"]["objective_id"] != record["objective_id"]):
        raise ValueError("Incident ou périmètre divergent : " + " ".join(plan["reasons"]))
    original = db.task(record["original_task_id"])
    replacement = db.task(record["replacement_task_id"])
    if (not original or not replacement or _digest(dict(original)) != record["original_sha256"]
            or _digest(dict(replacement)) != record["replacement_sha256"]
            or replacement["status"] != "blocked" or replacement["attempts"] != 0
            or replacement["outcome"] is not None or replacement["result"] is not None
            or replacement["cost_usd"] != 0
            or replacement["execution_scope"] != "isolated_document"
            or replacement["order_ref"] is not None
            or any(replacement[k] != original[k] for k in
                   ("agent", "description", "objective_id", "created_by", "activity", "parent_id", "depth", "priority"))):
        raise ValueError("Identité de la correction préparée divergente.")
    tid = replacement["id"]
    if repair_budget_record(db, replacement) != record:
        raise ValueError("Lien financier préparatoire absent ou divergent.")
    if any(db.one(sql, (tid,)) for sql in (
            "SELECT 1 FROM costs WHERE task_id=?",
            "SELECT 1 FROM budget_operations WHERE task_id=?",
            "SELECT 1 FROM budget_reservations WHERE task_id=?",
            "SELECT 1 FROM tasks WHERE parent_id=?",
            "SELECT 1 FROM task_dependencies WHERE task_id=?",
            "SELECT 1 FROM task_dependencies WHERE prerequisite_id=?",
            "SELECT 1 FROM kv WHERE k GLOB ('isolated_manifest:v1:' || ? || ':*')",
            "SELECT 1 FROM kv WHERE k GLOB ('isolated_partial:v1:' || ? || ':*')",
    )):
        raise ValueError("Historique ou dépendance de la correction : autorisation refusée.")
    remaining = min(record["prepared_limit_micros"], _repair_remaining_micros(cfg, db, original))
    if remaining <= 0:
        raise ValueError("Aucun reliquat budgétaire estimé pour la correction.")
    return remaining


def authorize_repair(cfg, db, objective_id, prepared_digest):
    """Figer une autorisation interne bornée. Aucun droit d'exécution à ce stade.

    La tâche reste bloquée et le marqueur original intact. Le futur exécuteur
    devra consommer ce reçu et imposer sa limite avant chaque réservation.
    """
    if (type(objective_id) is not int or not 0 < objective_id < 2**63
            or type(prepared_digest) is not str or not re.fullmatch(r"[0-9a-f]{64}", prepared_digest)):
        raise ValueError("Objectif et empreinte préparatoire exacts requis.")
    from .missions import _isolated_closure_snapshot
    with _resolution_gates(cfg):
        if db.conn.in_transaction:
            raise RuntimeError("Transaction d'autorisation déjà ouverte.")
        raw = db.kv_get(repair_key(objective_id))
        record = _prepared_repair(db, objective_id)
        if _digest(record) != prepared_digest:
            raise ValueError("Reçu préparatoire périmé.")
        production = _isolated_closure_snapshot(db, objective_id)
        remaining = _repair_authorization_plan(cfg, db, record)
        with db.conn:
            db.conn.execute("BEGIN IMMEDIATE")
            if (db.kv_get(repair_key(objective_id)) != raw
                    or _isolated_closure_snapshot(db, objective_id) != production
                    or _repair_authorization_plan(cfg, db, record, verify_files=False) != remaining):
                raise ValueError("Périmètre ou budget modifié pendant l'autorisation.")
            stamp = iso()
            authorized = {**record, "state":"authorized", "prepared_digest":prepared_digest,
                          "authorized_at":stamp, "authorized_limit_micros":remaining}
            cur = db.conn.execute("UPDATE kv SET v=? WHERE k=? AND v=?",
                                  (json.dumps(authorized,sort_keys=True),repair_key(objective_id),raw))
            if cur.rowcount != 1:
                raise RuntimeError("Autorisation corrective divergente.")
            db.conn.execute("INSERT INTO events(ts,agent,kind,message,task_id) VALUES (?,?,?,?,?)",
                            (stamp,"systeme","decision",
                             f"Autorisation corrective bornée à {remaining} micro-USD ; tâche toujours bloquée.",
                             record["replacement_task_id"]))
        return authorized


def repair_execution_key(objective_id):
    return f"isolated_repair:v1:execution:{objective_id}"


def check_repair_admission(cfg, db, task, record, marker, token, *, running):
    """Contrôle SQL avant acquisition et avant chaque réservation du correcteur."""
    import hmac
    denied = "Correction non admise à l'exécution."
    if (record.get("state") != "authorized"
            or cfg.get("runtime","isolated_repair_enabled",default=False) is not True
            or any(cfg.get("runtime",f,default=False) is not True for f in
                   ("isolated_documents_enabled","parallel_documents_enabled","parallel_provider_clients_enabled"))
            or cfg.get("runtime","selected_text_enabled",default=False) is not False
            or type(token) is not str or not re.fullmatch(r"[0-9a-f]{64}",token)
            or type(marker) is not str or db.kv_get(KEY) != marker):
        raise ValueError(denied)
    try:
        ticket = json.loads(db.kv_get(repair_execution_key(task["objective_id"])))
        if (type(ticket) is not dict or set(ticket) != {
                "version","authorized_digest","original_marker","marker_sha256","token_sha256",
                "task_id","attempt","pending_sha256","pending_updated_at","started_at"}
                or type(ticket["version"]) is not int or ticket["version"] != 1
                or ticket["authorized_digest"] != _digest(record)
                or ticket["marker_sha256"] != _digest(marker)
                or not hmac.compare_digest(ticket["token_sha256"], _digest(token))
                or ticket["task_id"] != task["id"] or ticket["attempt"] != 1
                or task["status"] != ("running" if running else "pending")
                or task["attempts"] != (1 if running else 0)
                or _digest({**dict(task),"status":"pending","attempts":0,
                            "updated_at":ticket["pending_updated_at"]}) != ticket["pending_sha256"]):
            raise ValueError()
        _check_repair_scope(db,record)
        if not _repair_followup_ready(db,task["objective_id"],task["id"]):
            raise ValueError()
        batch = json.loads(marker)
        if batch["version"] != 2 or batch["tasks"] != [
                {"id":task["id"],"attempt":1,"objective_id":task["objective_id"]}]:
            raise ValueError()
        obj = db.one("SELECT status,project_manager,owner_check FROM objectives WHERE id=?", (task["objective_id"],))
        if not obj or (obj["status"],obj["project_manager"],obj["owner_check"]) != ("active","chef_projet",None):
            raise ValueError()
        if db.one("SELECT 1 FROM budget_operations WHERE state='uncertain' LIMIT 1"):
            raise ValueError()
        if db.one("SELECT 1 FROM budget_operations WHERE state='active' AND task_id IS NOT ? LIMIT 1",(task["id"],)):
            raise ValueError()
        if db.one("SELECT 1 FROM budget_reservations WHERE task_id IS NOT ? LIMIT 1",(task["id"],)):
            raise ValueError()
    except (ValueError,TypeError,KeyError) as exc:
        raise ValueError(denied) from exc


def execute_repair(cfg, db, historical, objective_id, authorized_digest):
    """Voie interne unitaire, sans cycle général ni services périodiques.

    Consomme l'autorisation une seule fois avant le départ. Le marqueur
    initial est conservé dans le ticket ; le nouveau marqueur reste posé,
    même après réussite, jusqu'à une décision de substitution distincte.
    """
    import secrets
    from .process_lock import execution_mode_gate, scheduler_gate, task_gate, finance_gate
    from .isolated_provider import prepare_provider_batch, ensure_batch_config
    from .parallel_documents import run_single
    from .missions import _isolated_closure_snapshot
    if (type(objective_id) is not int or not 0 < objective_id < 2**63
            or type(authorized_digest) is not str or not re.fullmatch(r"[0-9a-f]{64}",authorized_digest)):
        raise ValueError("Objectif et empreinte d'autorisation exacts requis.")
    if db.path == ":memory:" or db.conn.in_transaction:
        raise ValueError("Base durable hors transaction requise.")
    with execution_mode_gate(cfg.db_path), scheduler_gate(cfg.db_path):
        with task_gate(cfg.db_path,exclusive=True), finance_gate(cfg.db_path,exclusive=True):
            if db.kv_get(repair_execution_key(objective_id)) is not None:
                raise ValueError("Autorisation corrective déjà consommée ; aucun rejeu.")
            raw = db.kv_get(repair_key(objective_id))
            try:
                tid = json.loads(raw)["replacement_task_id"]
            except (TypeError,ValueError,KeyError) as exc:
                raise ValueError("Autorisation corrective absente.") from exc
            record = repair_budget_record(db,db.task(tid))
            if not record or record["state"] != "authorized" or _digest(record) != authorized_digest:
                raise ValueError("Autorisation corrective divergente.")
            production = _isolated_closure_snapshot(db,objective_id)
            remaining = _repair_authorization_plan(cfg,db,record)
            remaining = min(remaining,record["authorized_limit_micros"])
            if remaining <= 0:
                raise ValueError("Reliquat correctif épuisé.")
            batch_cfg,clients = prepare_provider_batch(cfg,historical,count=1)
            ensure_batch_config(cfg,batch_cfg)
            original_marker = db.kv_get(KEY)
            stamp = iso()
            marker = json.dumps({"version":2,"id":uuid4().hex,"started_at":stamp,
                                 "tasks":[{"id":tid,"attempt":1,"objective_id":objective_id}]},
                                sort_keys=True,separators=(",",":"))
            token = secrets.token_hex(32)
            with db.conn:
                db.conn.execute("BEGIN IMMEDIATE")
                if (db.kv_get(repair_key(objective_id)) != raw or db.kv_get(KEY) != original_marker
                        or _isolated_closure_snapshot(db,objective_id) != production
                        or min(_repair_authorization_plan(cfg,db,record,verify_files=False),
                               record["authorized_limit_micros"]) != remaining
                        or db.kv_get(repair_execution_key(objective_id)) is not None):
                    raise ValueError("Périmètre correctif modifié avant départ.")
                cur = db.conn.execute("UPDATE tasks SET status='pending',updated_at=? "
                                      "WHERE id=? AND status='blocked' AND attempts=0", (stamp,tid))
                if cur.rowcount != 1:
                    raise RuntimeError("Départ correctif divergent.")
                pending = dict(db.task(tid))
                ticket = {"version":1,"authorized_digest":authorized_digest,"original_marker":original_marker,
                          "marker_sha256":_digest(marker),"token_sha256":_digest(token),
                          "task_id":tid,"attempt":1,"pending_sha256":_digest(pending),
                          "pending_updated_at":stamp,"started_at":stamp}
                db.conn.execute("INSERT INTO kv(k,v) VALUES (?,?)",
                                (repair_execution_key(objective_id),json.dumps(ticket,sort_keys=True)))
                cur = db.conn.execute("UPDATE kv SET v=? WHERE k=? AND v=?",(marker,KEY,original_marker))
                if cur.rowcount != 1:
                    raise RuntimeError("Marqueur correctif divergent.")
                db.conn.execute("INSERT INTO events(ts,agent,kind,message,task_id) VALUES (?,?,?,?,?)",
                                (stamp,"systeme","decision","Autorisation corrective consommée ; cycle général arrêté.",tid))
        # Ne jamais retenir les verrous exclusifs pendant les réservations du worker.
        results = run_single(batch_cfg,db,pending,clients[0],forbidden_client=historical,
                             admission_check=lambda: ensure_batch_config(cfg,batch_cfg),
                             repair_token=token)
        status,error = results[0]
        # Le marqueur reste présent. Ni finish_batch ni résolution automatique.
        return {"task_id":tid,"status":status,"error":error is not None,
                "general_cycle_blocked":db.kv_get(KEY) is not None}


def substitution_key(objective_id):
    return f"isolated_repair:v1:substitution:{objective_id}"


def _substitution_identity(db, objective_id):
    """Identité durable, sans accès aux fichiers ni changement de statut."""
    from .isolated_evidence import manifest_key, partial_diagnostic
    from .llm import _booked_micros
    try:
        record = json.loads(db.kv_get(repair_key(objective_id)))
        tid = record["replacement_task_id"]
        replacement = db.task(tid)
        if repair_budget_record(db,replacement) != record or record["state"] != "authorized":
            raise ValueError()
        ticket = json.loads(db.kv_get(repair_execution_key(objective_id)))
        if (type(ticket) is not dict or set(ticket) != {
                "version","authorized_digest","original_marker","marker_sha256","token_sha256",
                "task_id","attempt","pending_sha256","pending_updated_at","started_at"}
                or ticket["version"] != 1 or ticket["authorized_digest"] != _digest(record)
                or ticket["task_id"] != tid or ticket["attempt"] != 1
                or type(ticket["original_marker"]) is not str
                or replacement["status"] != "done" or replacement["attempts"] != 1
                or replacement["outcome"] not in ("completed","verified")):
            raise ValueError()
        original = db.task(record["original_task_id"])
        diagnostic = partial_diagnostic(db,original["id"],objective_id,original["attempts"])
        if not diagnostic or diagnostic["reason"] != "explicit_partial":
            raise ValueError()
        raw = db.kv_get(manifest_key(tid,1))
        if not raw:
            raise ValueError()
        spent = max(_booked_micros(replacement["cost_usd"]),_booked_micros(db.task_cost(tid)))
        if spent > record["authorized_limit_micros"]:
            raise ValueError()
        for candidate in (original["id"],tid):
            if (db.one("SELECT 1 FROM task_dependencies WHERE task_id=? OR prerequisite_id=? LIMIT 1",(candidate,candidate))
                    or db.one("SELECT 1 FROM tasks WHERE parent_id=? LIMIT 1",(candidate,))
                    or db.one("SELECT 1 FROM approvals WHERE task_id=? OR review_task=? LIMIT 1",(candidate,candidate))):
                raise ValueError()
        return {"version":1,"objective_id":objective_id,"original_task_id":original["id"],
                "original_attempt":original["attempts"],"original_sha256":_digest(dict(original)),
                "diagnostic_sha256":_digest(diagnostic),"replacement_task_id":tid,"replacement_attempt":1,
                "replacement_sha256":_digest({**dict(replacement),"outcome":"completed"}),
                "manifest_sha256":_digest(raw),"authorized_sha256":_digest(record),
                "execution_sha256":_digest(ticket),"cost_micros":spent}
    except (ValueError,TypeError,KeyError,IndexError) as exc:
        raise ValueError("Substitution documentaire non attestable.") from exc


def load_substitution(db, objective_id):
    """Le reçu ne dispense jamais du contrôle matériel du nouveau livrable."""
    raw = db.kv_get(substitution_key(objective_id))
    if raw is None:
        return None
    try:
        receipt = json.loads(raw)
        if type(receipt) is not dict or type(receipt.get("attested_at")) is not str:
            raise ValueError()
        if {k:v for k,v in receipt.items() if k != "attested_at"} != _substitution_identity(db,objective_id):
            raise ValueError()
    except (ValueError,TypeError,KeyError) as exc:
        raise ValueError("Reçu de substitution divergent.") from exc
    return receipt


def attest_repair(cfg, db, objective_id, authorized_digest):
    """Attester la substitution matérielle, sans lever le blocage général."""
    from .isolated_evidence import load_verified
    from .missions import _isolated_closure_snapshot
    if (type(objective_id) is not int or not 0 < objective_id < 2**63
            or type(authorized_digest) is not str or not re.fullmatch(r"[0-9a-f]{64}",authorized_digest)):
        raise ValueError("Objectif et empreinte d'autorisation exacts requis.")
    with _resolution_gates(cfg):
        if cfg.get("runtime","isolated_repair_enabled",default=False) is not True:
            raise ValueError("Substitution corrective désactivée.")
        if db.conn.in_transaction or db.kv_get(substitution_key(objective_id)) is not None:
            raise ValueError("Substitution déjà attestée ou transaction ouverte.")
        identity = _substitution_identity(db,objective_id)
        if identity["authorized_sha256"] != authorized_digest:
            raise ValueError("Autorisation corrective divergente.")
        record = json.loads(db.kv_get(repair_key(objective_id)))
        _check_repair_scope(db,record)
        ticket = json.loads(db.kv_get(repair_execution_key(objective_id)))
        snapshot = _snapshot(db)
        tid = identity["replacement_task_id"]
        obj = db.one("SELECT status,project_manager,owner_check FROM objectives WHERE id=?",(objective_id,))
        if (not obj or tuple(obj) != ("active","chef_projet",None)
                or snapshot is None or snapshot["marker_sha256"] != ticket["marker_sha256"]
                or len(snapshot["tasks"]) != 1 or snapshot["tasks"][0]["id"] != tid
                or snapshot["tasks"][0]["attempt"] != 1 or snapshot["tasks"][0]["outcome"] != "completed"
                or _assessment(cfg,db,snapshot)):
            raise ValueError("Lot correctif non stabilisé ou preuve invalide.")
        original_snapshot = _snapshot(db,marker=ticket["original_marker"])
        if (_digest(original_snapshot) != record["incident_digest"]
                or original_snapshot["batch_id"] != record["batch_id"]
                or _assessment(cfg,db,original_snapshot)):
            raise ValueError("Lot original divergent.")
        production = _isolated_closure_snapshot(db,objective_id)
        for task_id,status,outcome,attempt,raw in production:
            if task_id == identity["original_task_id"]:
                continue
            if status != "done" or outcome not in ("completed","verified") or not raw:
                raise ValueError("Autre production non attestée.")
            load_verified(cfg,db,task_id,objective_id)
        with db.conn:
            db.conn.execute("BEGIN IMMEDIATE")
            if (_snapshot(db) != snapshot or _snapshot(db,marker=ticket["original_marker"]) != original_snapshot
                    or _isolated_closure_snapshot(db,objective_id) != production
                    or _substitution_identity(db,objective_id) != identity
                    or tuple(db.one("SELECT status,project_manager,owner_check FROM objectives WHERE id=?",
                                    (objective_id,)) or ()) != ("active","chef_projet",None)):
                raise ValueError("Périmètre modifié pendant l'attestation.")
            _check_repair_scope(db,record)
            receipt = {**identity,"attested_at":iso()}
            db.conn.execute("INSERT INTO kv(k,v) VALUES (?,?)",
                            (substitution_key(objective_id),json.dumps(receipt,sort_keys=True)))
            db.conn.execute("INSERT INTO events(ts,agent,kind,message,task_id) VALUES (?,?,?,?,?)",
                            (receipt["attested_at"],"systeme","mission",
                             f"Substitution matérielle #{identity['original_task_id']} → #{tid} attestée ; historique conservé.",tid))
        return receipt


def repair_resume_key(objective_id):
    return f"isolated_repair:v1:resume:{objective_id}"


def _repair_resume_plan(cfg, db, objective_id, receipt_digest, *, verify_files=True):
    from .missions import _isolated_closure_snapshot
    from .isolated_evidence import load_verified
    if cfg.get("runtime","isolated_repair_enabled",default=False) is not True:
        raise ValueError("Reprise corrective désactivée.")
    receipt = load_substitution(db,objective_id)
    if not receipt or _digest(receipt) != receipt_digest or db.kv_get(repair_resume_key(objective_id)) is not None:
        raise ValueError("Substitution absente, divergente ou déjà utilisée.")
    ticket = json.loads(db.kv_get(repair_execution_key(objective_id)))
    record = json.loads(db.kv_get(repair_key(objective_id)))
    _check_repair_scope(db,record)
    snapshot = _snapshot(db)
    if (snapshot is None or snapshot["marker_sha256"] != ticket["marker_sha256"]
            or len(snapshot["tasks"]) != 1
            or snapshot["tasks"][0]["id"] != receipt["replacement_task_id"]
            or snapshot["tasks"][0]["status"] != "done"
            or snapshot["tasks"][0]["outcome"] != "completed"
            or _assessment(cfg,db,snapshot,verify_files=verify_files)):
        raise ValueError("Correction non stabilisée.")
    original = _snapshot(db,marker=ticket["original_marker"])
    if (_digest(original) != record["incident_digest"]
            or _assessment(cfg,db,original,verify_files=verify_files)):
        raise ValueError("Lot original divergent.")
    obj = db.one("SELECT status,project_manager,owner_check FROM objectives WHERE id=?",(objective_id,))
    if not obj or tuple(obj) != ("active","chef_projet",None):
        raise ValueError("Mission non admissible à la reprise.")
    if db.one("SELECT 1 FROM approvals a JOIN tasks t ON (t.id=a.task_id OR t.id=a.review_task) "
              "WHERE t.objective_id=? LIMIT 1",(objective_id,)):
        raise ValueError("Historique de validation : arbitrage nécessaire.")
    if db.one("SELECT 1 FROM tasks WHERE objective_id=? AND order_ref IS NOT NULL LIMIT 1",(objective_id,)):
        raise ValueError("Commande rattachée : arbitrage nécessaire.")
    opened = db.q("SELECT * FROM tasks WHERE objective_id=? AND status IN ('pending','running','blocked') ORDER BY id",
                  (objective_id,))
    if (len(opened) != 1 or opened[0]["agent"] != "chef_projet" or opened[0]["status"] != "pending"
            or opened[0]["execution_scope"] != "legacy" or opened[0]["created_by"] != "systeme"
            or opened[0]["attempts"] != 0 or not _repair_followup_ready(db,objective_id)):
        raise ValueError("Un seul suivi vierge du chef de projet est requis.")
    production = _isolated_closure_snapshot(db,objective_id)
    ids = []
    for tid,status,outcome,attempt,raw in production:
        if tid == receipt["original_task_id"]:
            continue
        if status != "done" or outcome not in ("completed","verified") or not raw:
            raise ValueError("Autre production non attestée.")
        if verify_files:
            load_verified(cfg,db,tid,objective_id)
        ids.append(tid)
    if receipt["replacement_task_id"] not in ids:
        raise ValueError("Remplacement absent du dossier.")
    from .llm import BudgetGuard
    BudgetGuard(cfg,db).check(opened[0]["id"])
    return {"snapshot":snapshot,"original":original,"production":production,"receipt":receipt,
            "pm":dict(opened[0]),"task_ids":ids}


def resume_repaired_mission(cfg, db, objective_id, receipt_digest):
    """Lever le seul arrêt correctif attesté et réveiller le suivi existant.

    Aucun appel fournisseur, aucune clôture ni validation de fond ici.
    """
    if (type(objective_id) is not int or not 0 < objective_id < 2**63
            or type(receipt_digest) is not str or not re.fullmatch(r"[0-9a-f]{64}",receipt_digest)):
        raise ValueError("Objectif et empreinte de substitution exacts requis.")
    with _resolution_gates(cfg):
        if db.conn.in_transaction:
            raise RuntimeError("Transaction de reprise déjà ouverte.")
        plan = _repair_resume_plan(cfg,db,objective_id,receipt_digest)
        marker = db.kv_get(KEY)
        with db.conn:
            db.conn.execute("BEGIN IMMEDIATE")
            if db.kv_get(KEY) != marker or _repair_resume_plan(
                    cfg,db,objective_id,receipt_digest,verify_files=False) != plan:
                raise ValueError("Périmètre modifié pendant la reprise.")
            stamp = iso()
            pm = plan["pm"]
            receipt = plan["receipt"]
            message = (f"\n\nCorrection matérielle attestée : la tâche partielle #{receipt['original_task_id']} "
                       f"reste historique ; remplacement #{receipt['replacement_task_id']}. "
                       f"Relis et consolide les livrables attestés des tâches {', '.join(map(str,plan['task_ids']))}. "
                       "Vérifie le reçu de consolidation, expose les limites et clôture seulement si le travail "
                       "est conforme. La validation propriétaire reste distincte. Ne relance pas le producteur partiel.")
            cur = db.conn.execute("UPDATE tasks SET description=?,updated_at=? WHERE id=? AND status='pending' AND attempts=0",
                                  (pm["description"]+message,stamp,pm["id"]))
            if cur.rowcount != 1:
                raise RuntimeError("Suivi correctif divergent.")
            resumed = {"version":1,"objective_id":objective_id,"substitution_sha256":receipt_digest,
                       "batch_id":plan["snapshot"]["batch_id"],"incident_digest":_digest(plan["snapshot"]),
                       "pm_task_id":pm["id"],"task_ids":plan["task_ids"],"resumed_at":stamp}
            db.conn.execute("INSERT INTO kv(k,v) VALUES (?,?)",
                            (repair_resume_key(objective_id),json.dumps(resumed,sort_keys=True)))
            db.conn.execute("INSERT INTO events(ts,agent,kind,message,task_id) VALUES (?,?,?,?,?)",
                            (stamp,"systeme","mission","Reprise documentaire attestée ; suivi à exécuter au cycle suivant.",pm["id"]))
            if db.conn.execute("DELETE FROM kv WHERE k=? AND v=?",(KEY,marker)).rowcount != 1:
                raise RuntimeError("Levée du marqueur correctif divergente.")
        return resumed


def repair_cycle(cfg, db, historical):
    """Un seul parcours neuf, jamais reprise automatique après interruption."""
    stats = stopped_stats(db)
    if stats is None or cfg.get("runtime","isolated_repair_enabled",default=False) is not True:
        return stats
    try:
        plan = inspect_repair_candidate(cfg,db)
        if not plan["eligible"]:
            return stats
        prepared = prepare_repair(cfg,db,plan["incident_digest"])
        oid = prepared["objective_id"]
        authorized = authorize_repair(cfg,db,oid,_digest(prepared))
        result = execute_repair(cfg,db,historical,oid,_digest(authorized))
        stats["ran"] = int(result["status"] not in (None,"skipped"))
        if result["error"] or result["status"] != "done":
            return stats
        receipt = attest_repair(cfg,db,oid,_digest(authorized))
        resume_repaired_mission(cfg,db,oid,_digest(receipt))
    except Exception:
        # Aucun détail fournisseur/secret, aucun second départ. Un reçu déjà
        # préparé ou consommé rend le prochain passage inéligible.
        return stats
    stats["error"] = None
    stats["repair_resumed"] = True
    return stats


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
