"""Récupération propriétaire en quarantaine, jamais dans le workspace actif."""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import stat
import zipfile
from contextlib import closing
from pathlib import Path
from uuid import uuid4

from . import backup
from .db import iso
from .incident_maintenance import verify_archived_documents, IncidentMaintenanceRefused
from .isolated_evidence import manifest_key, _paths
from .process_lock import acquire, journal_path, MaintenanceBusy
from .workspace_io import no_alias


class RecoveryRefused(ValueError):
    pass


def _regular(path):
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or getattr(info, "st_file_attributes", 0) & 0x400):
        raise RecoveryRefused("Fichier de récupération non ordinaire.")
    return path


def _manifest(conn, tid):
    row = conn.execute("SELECT objective_id,attempts,execution_scope,status,outcome,order_ref FROM tasks WHERE id=?", (tid,)).fetchone()
    if (not row or row[0] is None or row[1] < 1 or row[2:4] != ("isolated_document","done")
            or row[4] not in ("completed","verified","rejected") or row[5] is not None):
        raise RecoveryRefused("Tentative documentaire terminée requise.")
    key = manifest_key(tid,row[1])
    raw = conn.execute("SELECT v FROM kv WHERE k=?", (key,)).fetchone()
    if not raw:
        raise RecoveryRefused("Manifeste de la tentative absent.")
    return row, key, raw[0]


def _readonly(path):
    backup._require_no_sqlite_sidecars(path)
    _regular(path)
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)


def recover_copy(cfg, name, tid, relative_path, *, confirmed=False):
    """Extraire un seul fichier prouvé vers un dossier unique hors workspace.

    La preuve doit être celle de la tentative courante dans la base live.
    Le reçu final distingue une copie complète d'une préparation interrompue.
    Aucune mise à jour des tâches, preuves, incidents ou coûts.
    """
    if confirmed is not True:
        raise RecoveryRefused("Confirmation propriétaire explicite requise.")
    if type(tid) is not int or not 0 < tid < 2**63:
        raise RecoveryRefused("Identifiant de tâche invalide.")
    _paths(tid,[relative_path])
    try:
        with acquire(cfg.db_path, exclusive=True), backup._operation_lock(backup.backup_dir(cfg)):
            if journal_path(cfg.db_path).exists():
                raise RecoveryRefused("Restauration interrompue : récupération P0 préalable requise.")
            return _recover_locked(cfg,name,tid,relative_path)
    except (MaintenanceBusy, IncidentMaintenanceRefused, backup.BackupError, sqlite3.Error,
            OSError, zipfile.BadZipFile, KeyError, TypeError, RuntimeError) as exc:
        raise RecoveryRefused("Récupération refusée : vérifier les accès, la sauvegarde et les preuves.") from exc


def _recover_locked(cfg,name,tid,relative_path):
    root = backup.backup_dir(cfg).resolve()
    folder = root / backup._safe_name(name)
    no_alias(root,folder)
    if not folder.is_dir() or folder.resolve() != folder:
        raise RecoveryRefused("Sauvegarde introuvable ou alias refusé.")
    for filename in ("studio.db","livrables.zip","manifeste.json"):
        _regular(folder / filename)
    problems = backup.verify_dir(folder)
    if problems:
        raise RecoveryRefused("Sauvegarde non vérifiable.")
    verify_archived_documents(folder)
    with closing(_readonly(Path(cfg.db_path))) as live, closing(_readonly(folder / "studio.db")) as archived:
        current = _manifest(live,tid)
        old = _manifest(archived,tid)
        # Le verdict propriétaire peut évoluer (completed -> verified/rejected),
        # mais pas l'identité, le numéro de tentative ou les octets du manifeste.
        if current[0][:4] != old[0][:4] or current[1:] != old[1:]:
            raise RecoveryRefused("La preuve de la sauvegarde ne correspond pas à la tentative actuelle.")
        manifest = json.loads(current[2])
        items = [item for item in manifest["files"] if item["path"] == relative_path]
        if len(items) != 1:
            raise RecoveryRefused("Fichier absent de la preuve actuelle.")
        item = items[0]
        attempt = current[0][1]
    # Emplacement fixe hors workspace, nom indépendant de tout argument libre.
    data = Path(cfg.data_dir).resolve()
    workspace = Path(cfg.workspace).resolve()
    base = data / "recuperations-documentaires"
    if base == workspace or workspace in base.parents or base in workspace.parents:
        raise RecoveryRefused("Dossier de récupération et workspace doivent être distincts.")
    no_alias(data,base)
    base.mkdir(exist_ok=True)
    no_alias(data,base)
    dest = base / f"tache-{tid}-essai-{attempt}-{uuid4().hex}"
    dest.mkdir(exist_ok=False)
    filename = Path(relative_path).name
    # Sous-dossier fixe : même un livrable nommé recu.json ne peut écraser le reçu.
    payload = dest / "fichier"
    payload.mkdir(exist_ok=False)
    target = payload / filename
    h = hashlib.sha256()
    size = 0
    with zipfile.ZipFile(folder / "livrables.zip") as z:
        matches = [e for e in z.infolist() if e.filename.casefold() == relative_path.casefold()]
        if len(matches) != 1 or matches[0].filename != relative_path or matches[0].file_size != item["size"]:
            raise RecoveryRefused("Entrée de sauvegarde divergente.")
        with z.open(matches[0]) as source, target.open("xb") as out:
            while True:
                block = source.read(1024 * 1024)
                if not block:
                    break
                size += len(block)
                if size > item["size"]:
                    raise RecoveryRefused("Taille de récupération divergente.")
                h.update(block)
                out.write(block)
            out.flush()
            os.fsync(out.fileno())
    if size != item["size"] or h.hexdigest() != item["sha256"] or backup._sha256(target) != item["sha256"]:
        raise RecoveryRefused("Empreinte de récupération divergente.")
    if backup.verify_dir(folder):
        raise RecoveryRefused("Sauvegarde modifiée pendant la récupération.")
    receipt = {"version":1,"kind":"document-recovery-copy","created_at":iso(),
               "backup":name,"task_id":tid,"objective_id":current[0][0],"attempt":attempt,
               "manifest_sha256":hashlib.sha256(current[2].encode("utf-8")).hexdigest(),
               "file":item,"copy":"fichier/"+filename,"restored":False}
    # Publication du reçu en dernier ; un dossier sans reçu est incomplet.
    tmp = dest / "recu.en-cours"
    with tmp.open("x",encoding="utf-8") as fh:
        json.dump(receipt,fh,ensure_ascii=False,sort_keys=True)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp,dest / "recu.json")
    return {"directory":str(dest),"copy":str(target),"sha256":item["sha256"],"restored":False}
