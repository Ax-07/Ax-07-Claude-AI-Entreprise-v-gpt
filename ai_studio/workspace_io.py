"""Primitives d'espace de travail ; contrat candidat pour tâches documentaires isolées.

Ce module ne démarre aucun worker et n'est pas un bac à sable OS. Les processus
externes ou modifications manuelles ne participent pas aux verrous coopératifs.
"""
from __future__ import annotations

import os
import stat
import tempfile
from contextlib import contextmanager
from pathlib import Path

from .process_lock import acquire

ISOLATED_ROOT = "travaux-isoles"
ISOLATED_AGENTS = frozenset(("recherche", "atelier", "developpement"))
ISOLATED_TOOLS = frozenset(("complete_task", "write_file", "read_file", "inspect_pdf", "list_files", "create_pdf"))


def reserved(base, path):
    try:
        parts = path.relative_to(base).parts
    except ValueError:
        return False
    return bool(parts and parts[0].casefold() == ISOLATED_ROOT)


def isolated_root(task_id):
    if type(task_id) is not int or task_id <= 0:
        raise ValueError("Identifiant de tâche isolée invalide.")
    return f"{ISOLATED_ROOT}/tache-{task_id}"


def eligible_context(ctx):
    """Le contrat vient du moteur, jamais des arguments d'un outil."""
    tid = ctx.isolated_task_id
    if type(tid) is not int or tid <= 0 or ctx.task is None or ctx.agent not in ISOLATED_AGENTS:
        return False
    fresh = ctx.db.task(tid)
    if not (fresh and ctx.task["id"] == tid and fresh["agent"] == ctx.agent
            and fresh["execution_scope"] == "isolated_document"
            and fresh["status"] == "running" and fresh["objective_id"] is not None
            and fresh["order_ref"] is None and fresh["created_by"] in ("pdg", "chef_projet")):
        return False
    if ctx.claimed_attempt is not None and fresh["attempts"] != ctx.claimed_attempt:
        return False
    obj = ctx.db.one("SELECT status,project_manager FROM objectives WHERE id=?", (fresh["objective_id"],))
    return bool(obj and obj["status"] == "active" and obj["project_manager"])


def no_alias(base, path):
    """Refuse liens symboliques, jonctions/reparse points et fichiers multiliés.

    La vérification est coopérative : un tiers qui change les chemins entre
    cette vérification et l'ouverture n'est pas couvert.
    """
    parts = path.relative_to(base).parts
    p = base
    for part in parts:
        p = p / part
        try:
            s = p.lstat()
        except FileNotFoundError:
            continue
        if (stat.S_ISLNK(s.st_mode)
                or getattr(s, "st_file_attributes", 0) & 0x400
                or (stat.S_ISREG(s.st_mode) and s.st_nlink > 1)):
            raise ValueError("Refusé : alias de fichier ou dossier non autorisé.")
        if not (stat.S_ISDIR(s.st_mode) or stat.S_ISREG(s.st_mode)):
            raise ValueError("Refusé : type de fichier non ordinaire.")


def check_scope(ctx, base, nominal, resolved, write):
    tid = ctx.isolated_task_id
    if tid is None:
        if write and (reserved(base, nominal) or reserved(base, resolved)):
            raise ValueError("Refusé : espace isolé réservé à la tâche désignée.")
        return
    if not eligible_context(ctx):
        raise ValueError("Refusé : contrat de tâche isolée invalide.")
    root = base / isolated_root(tid)
    if ".." in nominal.parts or not nominal.is_relative_to(root) or not resolved.is_relative_to(root):
        raise ValueError("Refusé : chemin hors du dossier isolé de cette tâche.")
    # Comparaison stricte des chemins + contrôle des alias avant accès.
    no_alias(base, nominal)
    if nominal != resolved:
        raise ValueError("Refusé : alias de chemin isolé.")


def walk_files(base, folder):
    """Parcours sans suivre d'alias, y compris les jonctions Windows."""
    no_alias(base, folder)
    for root, dirs, files in os.walk(folder, followlinks=False):
        root = Path(root)
        for name in sorted(dirs):
            no_alias(base, root / name)
        for name in sorted(files):
            p = root / name
            no_alias(base, p)
            if p.is_file():
                yield p


@contextmanager
def write_gate(cfg, task_id=None):
    """Verrou historique global ou verrou privé par dossier de tâche isolée."""
    if task_id is not None:
        isolated_root(task_id)
    name = "studio.workspace-write.lock" if task_id is None else f"studio.workspace-task-{task_id}.lock"
    with acquire(cfg.db_path, exclusive=True, lock_name=name):
        yield


@contextmanager
def atomic_output(dest):
    """Prépare dans le même dossier ; conserve l'ancienne version si erreur."""
    dest = Path(dest)
    fd, name = tempfile.mkstemp(prefix=".ecriture-", suffix=".tmp", dir=dest.parent)
    os.close(fd)
    tmp = Path(name)
    try:
        yield tmp
        os.replace(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)


def write_text(cfg, dest, content, append=False, limit=200_000, *, isolated_task_id=None):
    data = content.encode("utf-8")
    with write_gate(cfg, isolated_task_id):
        old_size = dest.stat().st_size if append and dest.is_file() else 0
        if limit is not None and old_size + len(data) > limit:
            raise ValueError("Refusé : fichier trop gros (200 Ko max).")
        dest.parent.mkdir(parents=True, exist_ok=True)
        with atomic_output(dest) as tmp:
            with tmp.open("wb") as out:
                if old_size:
                    import shutil
                    with dest.open("rb") as original:
                        shutil.copyfileobj(original, out)
                out.write(data)
        return old_size + len(data)
