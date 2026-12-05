"""Preuves matérielles des livrables isolés et clôture transactionnelle.

Le contrôle porte sur les octets, pas sur la qualité, la conformité ou
l'auteur du contenu. Les manifestes sont calculés par le moteur.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import stat

from .workspace_io import isolated_root, no_alias, write_gate

MAX_FILES = 20
MAX_FILE_BYTES = 50 * 1024 * 1024
MAX_TOTAL_BYTES = 100 * 1024 * 1024
EXTENSIONS = frozenset((".txt", ".md", ".html", ".htm", ".css", ".js", ".json", ".csv", ".pdf", ".py"))
DOS_NAME = re.compile(r"^(CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])$", re.I)


def _identity(db, task_id, objective_id, statuses):
    if (type(task_id) is not int or not 0 < task_id < 2**63
            or type(objective_id) is not int or not 0 < objective_id < 2**63):
        raise ValueError("Identité du livrable invalide.")
    row = db.task(task_id)
    if (not row or row["execution_scope"] != "isolated_document"
            or row["objective_id"] != objective_id or row["order_ref"] is not None
            or row["status"] not in statuses or row["attempts"] < 1):
        raise ValueError("Tâche isolée acquise du même objectif requise.")
    return row


def _paths(task_id, paths):
    if type(paths) is not list or not 1 <= len(paths) <= MAX_FILES:
        raise ValueError("Déclarer 1 à 20 fichiers isolés.")
    root = isolated_root(task_id)
    seen = set()
    for rel in paths:
        if (type(rel) is not str or len(rel) > 500 or not rel.startswith(root + "/")
                or "\\" in rel or ":" in rel or any(ord(c) < 32 for c in rel)):
            raise ValueError("Chemin de livrable hors périmètre ou invalide.")
        parts = rel.split("/")
        if any(not p or p in (".", "..") or p.startswith(".") or p.endswith((" ", "."))
               or DOS_NAME.fullmatch(p.split(".")[0]) for p in parts):
            raise ValueError("Composant de chemin interdit.")
        folded = rel.casefold()
        if folded in seen:
            raise ValueError("Livrable en doublon.")
        seen.add(folded)
    return sorted(paths)


def _signature(st):
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns, st.st_nlink


def _same_opened(path_stat, fd_stat, *, windows=None):
    """Comparer chemin/descripteur sans confondre deux sémantiques de ctime.

    CPython Windows : stat(path) et fstat(fd) peuvent exposer respectivement
    création et changement de métadonnées (python/cpython#157671).
    Comparer ctime seulement entre deux mesures de même origine ; conserver
    identité, taille, mtime, liens et, si disponibles, dates de naissance.
    """
    if windows is None:
        windows = os.name == "nt"
    if not stat.S_ISREG(fd_stat.st_mode):
        return False
    if not windows:
        return _signature(path_stat) == _signature(fd_stat)
    common = ("st_dev", "st_ino", "st_size", "st_mtime_ns", "st_nlink")
    if any(getattr(path_stat, k) != getattr(fd_stat, k) for k in common):
        return False
    a = getattr(path_stat, "st_birthtime_ns", None)
    b = getattr(fd_stat, "st_birthtime_ns", None)
    return a is None or b is None or a == b


def _file(base, rel, remaining):
    path = base.joinpath(*rel.split("/"))
    no_alias(base, path)
    if path.resolve() != path or path.suffix.lower() not in EXTENSIONS:
        raise ValueError("Alias ou type de livrable non autorisé.")
    try:
        initial = path.stat()
        if (not stat.S_ISREG(initial.st_mode) or initial.st_nlink != 1
                or not 0 < initial.st_size <= min(MAX_FILE_BYTES, remaining)):
            raise ValueError("Livrable vide, non ordinaire ou hors limite de taille.")
        sha = hashlib.sha256()
        size = 0
        with path.open("rb") as stream:
            before = os.fstat(stream.fileno())
            if not _same_opened(initial, before):
                raise ValueError("Livrable modifié avant lecture.")
            while True:
                block = stream.read(1024 * 1024)
                if not block:
                    break
                size += len(block)
                if size > min(MAX_FILE_BYTES, remaining):
                    raise ValueError("Livrable hors limite de taille.")
                sha.update(block)
            after = os.fstat(stream.fileno())
        no_alias(base, path)
        if (_signature(before) != _signature(after)
                or _signature(initial) != _signature(path.stat()) or size != initial.st_size):
            raise ValueError("Livrable modifié pendant lecture.")
    except OSError as exc:
        raise ValueError("Livrable absent ou inaccessible.") from exc
    return {"path": rel, "size": size, "sha256": sha.hexdigest()}


def _snapshot(cfg, task_id, paths):
    base = cfg.workspace.resolve()
    files = []
    remaining = MAX_TOTAL_BYTES
    for rel in _paths(task_id, paths):
        evidence = _file(base, rel, remaining)
        files.append(evidence)
        remaining -= evidence["size"]
    return files


def capture(cfg, db, task_id, objective_id, paths):
    """Calculer une preuve pour la tentative actuellement running."""
    with write_gate(cfg, task_id):
        row = _identity(db, task_id, objective_id, ("running",))
        files = _snapshot(cfg, task_id, paths)
        fresh = _identity(db, task_id, objective_id, ("running",))
        if fresh["attempts"] != row["attempts"]:
            raise ValueError("Tentative modifiée pendant le contrôle.")
        return {"version": 1, "task_id": task_id, "objective_id": objective_id,
                "attempt": row["attempts"], "files": files}


def verify(cfg, db, task_id, objective_id, manifest):
    """Comparer un manifeste interne à une tâche réussie et aux octets actuels.

    L'appelant devra lire le manifeste depuis le stockage interne de confiance,
    jamais accepter un manifeste fourni par un agent comme preuve d'origine.
    """
    if (type(manifest) is not dict or set(manifest) != {"version", "task_id", "objective_id", "attempt", "files"}
            or any(type(manifest[k]) is not int for k in ("version", "task_id", "objective_id", "attempt"))
            or manifest["version"] != 1 or manifest["task_id"] != task_id
            or manifest["objective_id"] != objective_id or type(manifest["files"]) is not list
            or not 1 <= len(manifest["files"]) <= MAX_FILES):
        raise ValueError("Manifeste invalide ou hors périmètre.")
    for item in manifest["files"]:
        if (type(item) is not dict or set(item) != {"path", "size", "sha256"}
                or type(item["size"]) is not int or not 0 < item["size"] <= MAX_FILE_BYTES
                or type(item["sha256"]) is not str or not re.fullmatch(r"[0-9a-f]{64}", item["sha256"])):
            raise ValueError("Preuve de fichier invalide.")
    with write_gate(cfg, task_id):
        row = _identity(db, task_id, objective_id, ("done",))
        if row["outcome"] not in ("completed", "verified") or row["attempts"] != manifest["attempt"]:
            raise ValueError("Tentative non réussie ou manifeste périmé.")
        actual = _snapshot(cfg, task_id, [item["path"] for item in manifest["files"]])
        fresh = _identity(db, task_id, objective_id, ("done",))
        if fresh["outcome"] not in ("completed", "verified") or fresh["attempts"] != row["attempts"]:
            raise ValueError("Tentative modifiée pendant le contrôle.")
        if actual != manifest["files"]:
            raise ValueError("Livrable modifié depuis le manifeste.")
        return actual

def manifest_key(task_id, attempt):
    return f"isolated_manifest:v1:{task_id}:{attempt}"


def finish_with_manifest(cfg, db, task_id, objective_id, attempt, manifest, result, cost):
    """Persister le manifeste et la réussite dans une transaction unique.

    Le runner tient déjà le verrou d'exécution de tâche. Le verrou de fichiers
    couvre aussi la dernière lecture et la transaction terminale.
    """
    from .db import iso
    if type(manifest) is not dict or type(manifest.get("files")) is not list:
        raise ValueError("Preuve interne absente.")
    if db.conn.in_transaction:
        raise RuntimeError("Transaction de clôture déjà ouverte.")
    with write_gate(cfg, task_id):
        row = _identity(db, task_id, objective_id, ("running",))
        if row["attempts"] != attempt:
            raise RuntimeError("Tentative de clôture divergente.")
        files = _snapshot(cfg, task_id, [item["path"] for item in manifest["files"]])
        actual = {"version": 1, "task_id": task_id, "objective_id": objective_id,
                  "attempt": attempt, "files": files}
        if actual != manifest:
            raise ValueError("Preuve modifiée depuis la déclaration.")
        with db.conn:
            db.conn.execute("BEGIN IMMEDIATE")
            fresh = _identity(db, task_id, objective_id, ("running",))
            obj = db.one("SELECT status,project_manager FROM objectives WHERE id=?", (objective_id,))
            if fresh["attempts"] != attempt or not obj or obj["status"] != "active" or not obj["project_manager"]:
                raise RuntimeError("Périmètre de clôture devenu indisponible.")
            # INSERT strict : une preuve existante ne doit jamais être écrasée.
            db.conn.execute("INSERT INTO kv(k,v) VALUES (?,?)",
                            (manifest_key(task_id, attempt), json.dumps(actual, ensure_ascii=False, sort_keys=True)))
            cur = db.conn.execute("UPDATE tasks SET status='done',outcome='completed',result=?,cost_usd=?,updated_at=? "
                                  "WHERE id=? AND status='running' AND attempts=? AND execution_scope='isolated_document'",
                                  (result, cost, iso(), task_id, attempt))
            if cur.rowcount != 1:
                raise RuntimeError("Clôture concurrente refusée.")
    return actual


PARTIAL_REASONS = frozenset(("explicit_partial", "step_limit", "missing_explicit_completion",
                             "proof_invalid", "task_budget", "execution_incomplete", "unknown"))


def partial_key(task_id, attempt):
    return f"isolated_partial:v1:{task_id}:{attempt}"


def partial_diagnostic(db, task_id, objective_id, attempt):
    """Diagnostic moteur, jamais une preuve de réussite ni une autorisation."""
    raw = db.kv_get(partial_key(task_id, attempt))
    if raw is None:
        return None  # Les anciennes tentatives n'ont pas de diagnostic structuré.
    try:
        record = json.loads(raw)
        if (type(record) is not dict or set(record) != {"version", "task_id", "objective_id", "attempt", "reason"}
                or any(type(record[k]) is not int for k in ("version", "task_id", "objective_id", "attempt"))
                or record["version"] != 1 or record["task_id"] != task_id
                or record["objective_id"] != objective_id or record["attempt"] != attempt
                or type(record["reason"]) is not str or record["reason"] not in PARTIAL_REASONS):
            raise ValueError()
        row = _identity(db, task_id, objective_id, ("done",))
        if row["attempts"] != attempt or row["outcome"] != "partial" or db.kv_get(manifest_key(task_id, attempt)) is not None:
            raise ValueError()
    except (ValueError, TypeError, KeyError) as exc:
        raise ValueError("Diagnostic partiel divergent : examen requis.") from exc
    return record


def finish_partial(db, task_id, objective_id, attempt, result, cost, *, reason="unknown"):
    """Clôture partielle conditionnelle, sans preuve et sans écrasement.

    Si une décision concurrente a changé l'état, l'appelant doit arrêter
    le lot ; ne jamais restaurer arbitrairement l'ancien état.
    """
    from .db import iso
    if type(reason) is not str or reason not in PARTIAL_REASONS:
        raise ValueError("Cause de clôture partielle inconnue.")
    if db.conn.in_transaction:
        raise RuntimeError("Transaction de clôture partielle déjà ouverte.")
    with db.conn:
        db.conn.execute("BEGIN IMMEDIATE")
        cur = db.conn.execute(
            "UPDATE tasks SET status='done',outcome='partial',result=?,cost_usd=?,updated_at=? "
            "WHERE id=? AND objective_id=? AND order_ref IS NULL "
            "AND status='running' AND attempts=? AND execution_scope='isolated_document' "
            "AND EXISTS (SELECT 1 FROM objectives o WHERE o.id=tasks.objective_id "
            "AND o.status='active' AND COALESCE(o.project_manager,'')<>'') "
            "AND NOT EXISTS (SELECT 1 FROM kv WHERE k=?)",
            (result, cost, iso(), task_id, objective_id, attempt, manifest_key(task_id, attempt)))
        if cur.rowcount != 1:
            return False
        # INSERT strict et même transaction que l'état terminal : aucune
        # adoption ou réécriture rétroactive d'un diagnostic.
        record = {"version": 1, "task_id": task_id, "objective_id": objective_id,
                  "attempt": attempt, "reason": reason}
        db.conn.execute("INSERT INTO kv(k,v) VALUES (?,?)",
                        (partial_key(task_id, attempt), json.dumps(record, sort_keys=True)))
        return True


def load_verified(cfg, db, task_id, objective_id):
    """Charger exclusivement une preuve interne liée à la tentative courante."""
    row = _identity(db, task_id, objective_id, ("done",))
    raw = db.kv_get(manifest_key(task_id, row["attempts"]))
    if not raw:
        raise ValueError("Aucune preuve enregistrée pour cette tentative.")
    try:
        manifest = json.loads(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError("Manifeste interne invalide.") from exc
    verify(cfg, db, task_id, objective_id, manifest)
    return manifest
