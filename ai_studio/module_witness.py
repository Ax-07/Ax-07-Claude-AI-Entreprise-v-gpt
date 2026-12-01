"""Témoin anti-retour P2 (empreinte seulement, jamais comptabilité).

Le témoin est hors des archives P0. Sous BEGIN IMMEDIATE, vérifier l'état
antérieur, écrire/fsync le nouvel engagement AVANT le commit SQLite. Une
panne entre les deux bloque volontairement, sans réparation automatique.
Ce protocole n'est pas une transaction distribuée, ni une protection contre
la suppression simultanée de la base ET du témoin par le même compte OS.
"""
import hashlib
import json
import os
import stat
import tempfile
from pathlib import Path


class WitnessError(ValueError):
    pass


def location(db_path):
    return Path(db_path).resolve().with_name("studio.p2.witness.json")


def snapshot(conn):
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    result = []
    if "approvals" in tables:
        # Les propositions non décidées ne donnent aucun droit. La relecture
        # juridique conserve son propre cycle ; seules les décisions sont ancrées.
        result += [("approval", *tuple(r)) for r in conn.execute(
            "SELECT id,agent,task_id,action,payload,status,exec_key,owner_authorization,result,decided_at "
            "FROM approvals WHERE action='module_finance_simulation' "
            "AND status IN ('approved','rejected','consumed') ORDER BY id")] if "exec_key" in {
                r[1] for r in conn.execute("PRAGMA table_info(approvals)")} else []
    if "budget_operations" in tables:
        ops = list(conn.execute("SELECT * FROM budget_operations WHERE operation_key LIKE 'module:p2:%' ORDER BY reservation_id"))
        for op in ops:
            result.append(("operation", *tuple(op)))
        if ops:
            for table, field in (("costs", "cost_id"), ("budget_reservations", "reservation_id"),
                                 ("budget_search_reservations", "reservation_id")):
                pk = "reservation_id" if table == "budget_search_reservations" else "id"
                result += [(table, *tuple(r)) for r in conn.execute(
                    f"SELECT t.* FROM {table} t JOIN budget_operations o ON t.{pk}=o.{field} "
                    f"WHERE o.operation_key LIKE 'module:p2:%' ORDER BY t.{pk}")]
    # Ancrer les dossiers techniques Creative B8, y compris les retraits.
    # Aucun octet de pièce originale ni nouveau témoin : le même engagement
    # P2 couvre la chaîne KV entière. Une base historique sans dossier conserve
    # exactement son digest précédent.
    if "kv" in tables:
        result += [("creative_review", *tuple(r)) for r in conn.execute(
            "SELECT k,v FROM kv WHERE k GLOB 'creative:render-review:v1:*' ORDER BY k")]
    return result


def _digest(rows):
    return hashlib.sha256(json.dumps(rows, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def _read(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400 or info.st_size > 512:
        raise WitnessError("Témoin P2 non ordinaire.")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if (type(data) is not dict or set(data) != {"version", "sha256"} or type(data["version"]) is not int
                or data["version"] != 1 or not isinstance(data["sha256"], str)
                or len(data["sha256"]) != 64 or any(c not in "0123456789abcdef" for c in data["sha256"])):
            raise ValueError()
        return data["sha256"]
    except (OSError, ValueError) as exc:
        raise WitnessError("Témoin P2 invalide : intervention propriétaire requise.") from exc


def check(db_path, conn):
    if str(db_path) == ":memory:":
        return
    rows = snapshot(conn)
    saved = _read(location(db_path))
    if (saved is None and rows) or (saved is not None and saved != _digest(rows)):
        raise WitnessError("Historique P2 différent ou témoin absent : intervention propriétaire requise.")


def before_open(db_path):
    if str(db_path) != ":memory:" and (location(db_path).exists() or location(db_path).is_symlink()):
        if not Path(db_path).is_file() or Path(db_path).is_symlink():
            raise WitnessError("Base P2 absente ou non ordinaire : recréation interdite.")


def verify_open(db_path, conn):
    if str(db_path) == ":memory:":
        return
    # Ne pas imposer un verrou d'écriture aux bases historiques sans P2.
    if not location(db_path).exists() and not location(db_path).is_symlink() and not snapshot(conn):
        return
    conn.execute("BEGIN IMMEDIATE")
    try:
        check(db_path, conn)
    finally:
        conn.rollback()


def seal(db_path, conn):
    if str(db_path) == ":memory:":
        raise WitnessError("Opération P2 non persistante interdite.")
    if not conn.in_transaction:
        raise WitnessError("Témoin hors transaction.")
    path = location(db_path)
    rows = snapshot(conn)
    digest = _digest(rows)
    previous = _read(path)
    if previous == digest or (previous is None and not rows):
        return
    fd, temp = tempfile.mkstemp(prefix=".p2-witness-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump({"version": 1, "sha256": digest}, fh)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(temp, path)
        if os.name != "nt":
            directory = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)
