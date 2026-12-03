"""Consolidation interne de fichiers attestés, sans publication ni validation.

Un ZIP contient les octets d'origine et un manifeste de provenance. La
publication locale est sans écrasement. Cette primitive n'est pas encore
exposée comme outil de modèle ; aucun droit de lecture générique du ZIP
n'est ajouté. Les modifications OS non coopératives restent hors garantie.
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
import zipfile

from .workspace_io import no_alias, verified_outputs, write_gate

MAX_TASKS = 10
MAX_FILES = 40
MAX_BYTES = 100 * 1024 * 1024


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")


def _sources(ctx, task_ids):
    if (ctx.agent not in ("pdg", "chef_projet") or ctx.task is None or ctx.finished
            or ctx.claimed_attempt is None or ctx.claimed_attempt < 1
            or ctx.cfg.get("runtime", "isolated_documents_enabled", default=False) is not True):
        raise ValueError("Consolidation réservée à une direction acquise et au mode isolé activé.")
    if (type(task_ids) is not list or not 1 <= len(task_ids) <= MAX_TASKS
            or any(type(t) is not int or not 0 < t < 2**63 for t in task_ids)
            or len(set(task_ids)) != len(task_ids)):
        raise ValueError("Indiquer 1 à 10 identifiants distincts de tâches isolées.")
    current = ctx.db.task(ctx.task["id"])
    if (not current or current["status"] != "running" or current["agent"] != ctx.agent
            or current["attempts"] != ctx.claimed_attempt or current["order_ref"] is not None
            or current["objective_id"] is None or current["execution_scope"] != "legacy"):
        raise ValueError("Contexte de consolidation invalide.")
    manifests = [verified_outputs(ctx, tid) for tid in sorted(task_ids)]
    files = []
    for proof in manifests:
        for item in proof["files"]:
            files.append({**item, "task_id": proof["task_id"], "attempt": proof["attempt"],
                          "member": "sources/" + item["path"]})
    if len(files) > MAX_FILES or sum(f["size"] for f in files) > MAX_BYTES:
        raise ValueError("Limites de consolidation dépassées.")
    return {"version": 1, "objective_id": current["objective_id"],
            "coordinator_task_id": current["id"], "coordinator_attempt": current["attempts"],
            "files": files}


def _copy_member(base, archive, item):
    src = base.joinpath(*item["path"].split("/"))
    no_alias(base, src)
    if src.resolve() != src:
        raise ValueError("Alias de source refusé.")
    size, sha = 0, hashlib.sha256()
    with src.open("rb") as stream, archive.open(item["member"], "w") as out:
        while True:
            block = stream.read(1024 * 1024)
            if not block:
                break
            size += len(block)
            if size > item["size"]:
                raise ValueError("Source modifiée pendant la copie.")
            sha.update(block)
            out.write(block)
    if size != item["size"] or sha.hexdigest() != item["sha256"]:
        raise ValueError("Source modifiée pendant la copie.")


def _check_archive(path, proof):
    """Contrôler le contenu de l'archive créée, sans extraire ni exécuter."""
    with zipfile.ZipFile(path, "r") as archive:
        expected = ["manifest.json"] + [f["member"] for f in proof["files"]]
        if archive.namelist() != expected or archive.read("manifest.json") != _canonical(proof):
            raise ValueError("Manifeste ou membres de l'archive divergents.")
        for item in proof["files"]:
            if archive.getinfo(item["member"]).file_size != item["size"]:
                raise ValueError("Taille de copie divergente.")
            sha = hashlib.sha256()
            with archive.open(item["member"]) as stream:
                for block in iter(lambda: stream.read(1024 * 1024), b""):
                    sha.update(block)
            if sha.hexdigest() != item["sha256"]:
                raise ValueError("Empreinte de copie divergente.")


def consolidate(ctx, task_ids):
    """Créer une archive locale inédite, avec identité issue du manifeste.

    Le verrou de publication est acquis avant les verrous de lecture
    individuels ; ceux-ci ne sont pas conservés pendant le commit SQLite.
    Il n'y a pas de transaction distribuée FS/DB : le ZIP est la preuve
    autonome de cette copie, aucun état de mission n'est modifié.
    """
    base = ctx.cfg.workspace.resolve()
    with write_gate(ctx.cfg):
        proof = _sources(ctx, task_ids)
        fingerprint = hashlib.sha256(_canonical(proof)).hexdigest()
        dest = base / "travaux-isoles" / "consolidations" / (
            f"objectif-{proof['objective_id']}") / f"lot-{fingerprint}.zip"
        no_alias(base, dest)
        if dest.resolve() != dest or dest.exists():
            raise ValueError("Archive existante ou chemin non autorisé ; aucun écrasement.")
        dest.parent.mkdir(parents=True, exist_ok=True)
        no_alias(base, dest.parent)
        fd, name = tempfile.mkstemp(prefix=".consolidation-", suffix=".tmp", dir=dest.parent)
        os.close(fd)
        from pathlib import Path
        tmp = Path(name)
        try:
            with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                archive.writestr("manifest.json", _canonical(proof))
                for item in proof["files"]:
                    _copy_member(base, archive, item)
            _check_archive(tmp, proof)
            if _sources(ctx, task_ids) != proof:
                raise ValueError("Sources ou autorisation modifiées pendant la consolidation.")
            no_alias(base, dest)
            if dest.resolve() != dest:
                raise ValueError("Alias de destination refusé.")
            # Création exclusive : os.replace écraserait une version existante.
            try:
                os.link(tmp, dest)
            except FileExistsError as exc:
                raise ValueError("Archive existante ; aucun écrasement.") from exc
        finally:
            tmp.unlink(missing_ok=True)
        return {"path": dest.relative_to(base).as_posix(), "manifest_sha256": fingerprint,
                "manifest": proof}
