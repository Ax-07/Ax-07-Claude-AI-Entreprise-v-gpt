"""Consolidation interne de fichiers attestés, sans publication ni validation.

Un ZIP contient les octets d'origine et un manifeste de provenance. La
publication locale est sans écrasement. Les outils de direction utilisent
un reçu durable, sans droit de lecture générique du ZIP. Les modifications
OS non coopératives restent hors garantie.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import tempfile
import zipfile

from .workspace_io import no_alias, verified_outputs, write_gate

MAX_TASKS = 10
MAX_FILES = 40
MAX_BYTES = 100 * 1024 * 1024


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")


def _authority(ctx):
    if (ctx.agent not in ("pdg", "chef_projet") or ctx.task is None or ctx.finished
            or ctx.isolated_task_id is not None
            or ctx.claimed_attempt is None or ctx.claimed_attempt < 1
            or ctx.cfg.get("runtime", "isolated_documents_enabled", default=False) is not True
            or ctx.cfg.get("runtime", "selected_text_enabled", default=False) is True):
        raise ValueError("Consolidation réservée à une direction acquise et au mode isolé activé.")
    current = ctx.db.task(ctx.task["id"])
    if (not current or current["status"] != "running" or current["agent"] != ctx.agent
            or current["attempts"] != ctx.claimed_attempt or current["order_ref"] is not None
            or current["objective_id"] is None or current["execution_scope"] != "legacy"):
        raise ValueError("Contexte de consolidation invalide.")
    obj = ctx.db.one("SELECT status,project_manager FROM objectives WHERE id=?", (current["objective_id"],))
    if not obj or obj["status"] != "active" or not obj["project_manager"]:
        raise ValueError("Objectif actif piloté requis.")
    return current


def _sources(ctx, task_ids):
    current = _authority(ctx)
    if (type(task_ids) is not list or not 1 <= len(task_ids) <= MAX_TASKS
            or any(type(t) is not int or not 0 < t < 2**63 for t in task_ids)
            or len(set(task_ids)) != len(task_ids)):
        raise ValueError("Indiquer 1 à 10 identifiants distincts de tâches isolées.")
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
        manifest_bytes = _canonical(proof)
        if (archive.namelist() != expected or archive.getinfo("manifest.json").file_size != len(manifest_bytes)
                or archive.read("manifest.json") != manifest_bytes):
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


def _receipt_key(fingerprint):
    return "isolated_consolidation:v1:" + fingerprint


def _destination(base, objective_id, fingerprint):
    return base / "travaux-isoles" / "consolidations" / f"objectif-{objective_id}" / f"lot-{fingerprint}.zip"


def _archive_digest(base, path):
    no_alias(base, path)
    if path.resolve() != path:
        raise ValueError("Alias d'archive refusé.")
    sha, size = hashlib.sha256(), 0
    before = path.stat()
    if not stat.S_ISREG(before.st_mode) or not 0 < before.st_size <= MAX_BYTES + 2 * 1024 * 1024:
        raise ValueError("Archive non ordinaire ou hors limite.")
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            size += len(block)
            if size > MAX_BYTES + 2 * 1024 * 1024:
                raise ValueError("Archive hors limite.")
            sha.update(block)
    after = path.stat()
    if (size != before.st_size or before.st_size != after.st_size
            or before.st_mtime_ns != after.st_mtime_ns or before.st_ino != after.st_ino):
        raise ValueError("Archive modifiée pendant la lecture.")
    return size, sha.hexdigest()


def _verify_receipt(ctx, fingerprint):
    current = _authority(ctx)
    if type(fingerprint) is not str or not re.fullmatch(r"[0-9a-f]{64}", fingerprint):
        raise ValueError("Identifiant de consolidation invalide.")
    raw = ctx.db.kv_get(_receipt_key(fingerprint))
    if not raw:
        raise ValueError("Reçu interne absent ; aucune adoption automatique.")
    receipt = json.loads(raw)
    proof = receipt["manifest"]
    if (proof["objective_id"] != current["objective_id"]
            or hashlib.sha256(_canonical(proof)).hexdigest() != fingerprint
            or receipt["manifest_sha256"] != fingerprint):
        raise ValueError("Reçu invalide ou hors mission.")
    ids = sorted({f["task_id"] for f in proof["files"]})
    fresh = _sources(ctx, ids)
    if fresh["files"] != proof["files"]:
        raise ValueError("Sources modifiées ou tentative périmée.")
    base = ctx.cfg.workspace.resolve()
    path = _destination(base, current["objective_id"], fingerprint)
    if receipt["path"] != path.relative_to(base).as_posix():
        raise ValueError("Chemin de reçu divergent.")
    size, sha = _archive_digest(base, path)
    if size != receipt["archive_size"] or sha != receipt["archive_sha256"]:
        raise ValueError("Archive modifiée depuis le reçu.")
    _check_archive(path, proof)
    if _sources(ctx, ids)["files"] != proof["files"] or ctx.db.kv_get(_receipt_key(fingerprint)) != raw:
        raise ValueError("État modifié pendant la vérification.")
    return receipt


def verify_receipt(ctx, fingerprint):
    with write_gate(ctx.cfg):
        return _verify_receipt(ctx, fingerprint)


def consolidate(ctx, task_ids, *, durable=False):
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
        dest = _destination(base, proof["objective_id"], fingerprint)
        if durable and ctx.db.kv_get(_receipt_key(fingerprint)) is not None:
            return _verify_receipt(ctx, fingerprint)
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
        receipt = {"path": dest.relative_to(base).as_posix(), "manifest_sha256": fingerprint,
                   "manifest": proof}
        if durable:
            size, sha = _archive_digest(base, dest)
            receipt.update(archive_size=size, archive_sha256=sha)
            if _sources(ctx, task_ids) != proof:
                raise ValueError("Archive sans reçu : sources modifiées ; examen requis.")
            # Fichier publié avant SQLite : en cas de panne, l'archive orpheline
            # reste bloquée à la prochaine tentative. Pas d'adoption implicite.
            if ctx.db.conn.in_transaction:
                raise RuntimeError("Transaction de reçu déjà ouverte.")
            with ctx.db.conn:
                ctx.db.conn.execute("BEGIN IMMEDIATE")
                _authority(ctx)
                for item in proof["files"]:
                    from .isolated_evidence import manifest_key
                    row = ctx.db.task(item["task_id"])
                    raw = ctx.db.kv_get(manifest_key(item["task_id"], item["attempt"]))
                    if (not row or row["objective_id"] != proof["objective_id"]
                            or row["status"] != "done" or row["outcome"] not in ("completed","verified")
                            or row["attempts"] != item["attempt"] or not raw
                            or {k: item[k] for k in ("path","size","sha256")} not in json.loads(raw)["files"]):
                        raise ValueError("Archive sans reçu : état de source divergent ; examen requis.")
                ctx.db.conn.execute("INSERT INTO kv(k,v) VALUES (?,?)",
                                    (_receipt_key(fingerprint), _canonical(receipt).decode("utf-8")))
        return receipt
