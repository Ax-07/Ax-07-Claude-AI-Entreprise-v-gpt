"""Sauvegardes complètes et vérifiées (audit OPS-01).

Chaque sauvegarde (data/sauvegardes/AAAA-MM-JJ/) contient :
- studio.db : copie cohérente de la base (API de sauvegarde SQLite, même pendant que le moteur écrit) ;
- livrables.zip : l'espace de travail des agents (livrables, rapports, analyses…) ;
- pieces_validees.zip : le coffre des pièces jointes figées au moment des validations ;
- config.json : la configuration (sans secret : les clés restent dans .env, jamais sauvegardé) ;
- manifeste.json : empreinte SHA-256 et taille de chaque fichier.

La sauvegarde est vérifiée juste après sa création (intégrité SQLite, archives lisibles, empreintes). La restauration
vérifie le manifeste AVANT de toucher à quoi que ce soit, puis remplace base, livrables et coffre ensemble ; l'état
actuel est mis de côté dans data/archives/avant-restauration-<date>/ (rien n'est effacé).

Copie externe (backup.external_dir dans config.json : OneDrive, clé USB, disque réseau…) : chaque sauvegarde y est
copiée, pour survivre à une panne du PC. Chiffrement : la bibliothèque standard de Python ne sait pas écrire d'archive
chiffrée ; choisis donc un emplacement déjà chiffré (BitLocker, coffre-fort OneDrive).
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import stat
import zipfile
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path

FILES = ("studio.db", "livrables.zip", "pieces_validees.zip", "config.json", "medias.zip", "videos.zip")
MEDIA_ARCHIVES = {"medias": "medias.zip", "videos": "videos.zip"}


def _backup_sources(cfg):
    return {"livrables": Path(cfg.workspace), "pieces_validees": _vault(cfg),
            "medias": Path(cfg.data_dir) / "medias", "videos": Path(cfg.data_dir) / "videos"}


def _file_inventory(root):
    """Empreintes des fichiers ordinaires ; pas de suivi de liens symboliques."""
    result = {}
    if root.is_symlink():
        raise BackupError("Lien symbolique refusé dans la sauvegarde.")
    if root.exists():
        for path in root.rglob("*"):
            if path.is_symlink():
                raise BackupError("Lien symbolique refusé dans la sauvegarde.")
            if path.is_file():
                result[path.relative_to(root).as_posix()] = _sha256(path)
    return result


def _zip_inventory(path):
    result = {}
    with zipfile.ZipFile(path) as z:
        for item in z.infolist():
            if not item.is_dir():
                if item.filename in result:
                    raise BackupError("Entrée d'archive dupliquée.")
                with z.open(item) as fh:
                    digest = hashlib.sha256()
                    for chunk in iter(lambda: fh.read(1 << 20), b""):
                        digest.update(chunk)
                result[item.filename] = digest.hexdigest()
    return result


class BackupError(RuntimeError):
    pass


def backup_dir(cfg) -> Path:
    return Path(cfg.db_path).parent / "sauvegardes"


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _vault(cfg) -> Path:
    return Path(cfg.data_dir) / "pieces_validees"


@contextmanager
def _operation_lock(root: Path):
    """Verrou interprocessus des opérations de sauvegarde ; libéré à l'arrêt du processus."""
    root.mkdir(parents=True, exist_ok=True)
    with root.with_name(root.name + ".operations.lock").open("a+b") as handle:
        handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise BackupError("Une opération de sauvegarde/restauration est déjà en cours ou le verrou est indisponible.") from exc
        # La fermeture du descripteur libère le verrou, même si l'opération échoue.
        yield


def _safe_name(name: str) -> str:
    if not name or name in (".", "..") or "/" in name or "\\" in name or ":" in name or name.endswith(".en-cours"):
        raise BackupError("Nom de sauvegarde invalide.")
    return name


def _previous(dest: Path) -> Path:
    return dest.with_name(dest.name + ".precedente.en-cours")


def _recover_previous(dest: Path):
    previous = _previous(dest)
    if previous.exists():
        if dest.exists():
            raise BackupError("Deux versions de sauvegarde subsistent : vérifier les copies avant nettoyage.")
        if verify_dir(previous):
            raise BackupError("Copie précédente à vérifier manuellement ; aucun fichier supprimé.")
        os.replace(previous, dest)


def _publish_verified(tmp: Path, dest: Path):
    """Ne supprime l'ancienne copie qu'après publication de la nouvelle."""
    previous = _previous(dest)
    _recover_previous(dest)
    if dest.exists():
        os.replace(dest, previous)
    try:
        os.replace(tmp, dest)
    except BaseException:
        if previous.exists() and not dest.exists():
            os.replace(previous, dest)
        raise
    if previous.exists():
        shutil.rmtree(previous, onerror=_force)


def make_backup(cfg, db, label: str | None = None) -> Path:
    label = _safe_name(label or datetime.now().strftime("%Y-%m-%d"))
    with _operation_lock(backup_dir(cfg)):
        return _make_backup(cfg, db, label)


def _make_backup(cfg, db, label: str) -> Path:
    dest = backup_dir(cfg) / label
    _recover_previous(dest)
    tmp = dest.with_name(dest.name + ".en-cours")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    sources = _backup_sources(cfg)
    version = db.conn.execute("PRAGMA data_version").fetchone()[0]
    inventories = {name: _file_inventory(src) for name, src in sources.items()}
    target = sqlite3.connect(str(tmp / "studio.db"))
    try:
        db.conn.backup(target)
    finally:
        target.close()
    for name, src in sources.items():
        if src.exists():
            shutil.make_archive(str(tmp / name), "zip", src)
        else:
            with zipfile.ZipFile(tmp / f"{name}.zip", "w"):
                pass
    if any(_zip_inventory(tmp / (name + ".zip")) != inventories[name] or
           _file_inventory(src) != inventories[name] for name, src in sources.items()):
        raise BackupError("Fichiers modifiés pendant la sauvegarde : réessayer.")
    if db.conn.execute("PRAGMA data_version").fetchone()[0] != version:
        raise BackupError("Base modifiée pendant la sauvegarde : réessayer.")
    conf = Path(cfg.root) / "config.json" if hasattr(cfg, "root") else None
    if conf and conf.is_file():
        shutil.copy2(conf, tmp / "config.json")
    manifest = {"version": 2, "created_at": datetime.now().isoformat(timespec="seconds"), "files": {
        f.name: {"sha256": _sha256(f), "size": f.stat().st_size} for f in sorted(tmp.iterdir()) if f.is_file()}}
    (tmp / "manifeste.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False), encoding="utf-8")
    problems = verify_dir(tmp)
    if problems:
        shutil.rmtree(tmp, ignore_errors=True)
        raise BackupError("sauvegarde invalide : " + " ; ".join(problems))
    _publish_verified(tmp, dest)
    prune(cfg)
    return dest


def verify_dir(d: Path) -> list[str]:
    """Contrôle d'intégrité d'une sauvegarde : manifeste, empreintes, base SQLite et archives lisibles."""
    problems = []
    try:
        manifest = json.loads((d / "manifeste.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ["manifeste absent ou illisible (sauvegarde ancienne ou abîmée)"]
    if not isinstance(manifest, dict) or not isinstance(manifest.get("files"), dict):
        return ["manifeste invalide"]
    version = manifest.get("version", 1)
    if version not in (1, 2):
        return ["version de manifeste inconnue"]
    for name, info in manifest["files"].items():
        if name not in FILES or not isinstance(info, dict) or not {"size", "sha256"} <= info.keys():
            return ["entrée de manifeste invalide"]
        p = d / name
        if not p.is_file():
            problems.append(f"{name} manquant")
        elif p.stat().st_size != info["size"] or _sha256(p) != info["sha256"]:
            problems.append(f"{name} modifié ou abîmé (empreinte différente)")
    required = ("studio.db", "livrables.zip", "pieces_validees.zip")
    if version == 2:
        required += tuple(MEDIA_ARCHIVES.values())
    for name in required:
        if name not in manifest.get("files", {}):
            problems.append(f"{name} absent du manifeste")
    if problems:
        return problems
    con = sqlite3.connect((d / "studio.db").resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
    try:
        if con.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            problems.append("base SQLite corrompue")
    except sqlite3.DatabaseError as e:
        problems.append(f"base SQLite illisible ({e})")
    finally:
        con.close()
    for name in (n for n in manifest["files"] if n.endswith(".zip")):
        try:
            with zipfile.ZipFile(d / name) as z:
                bad = z.testzip()
            if bad:
                problems.append(f"{name} : fichier abîmé ({bad})")
        except zipfile.BadZipFile:
            problems.append(f"{name} illisible")
    return problems


def verify(cfg, name: str) -> list[str]:
    d = backup_dir(cfg) / _safe_name(name)
    if not d.is_dir():
        raise FileNotFoundError(f"Sauvegarde introuvable : {name}")
    return verify_dir(d)


def _force(func, path, exc_info):
    """Suppression d'un fichier en lecture seule (coffre des pièces validées), notamment sous Windows."""
    os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
    func(path)


def prune(cfg) -> list[str]:
    keep = max(1, int(cfg.get("backup", "keep", default=14)))
    root = backup_dir(cfg)
    if not root.exists():
        return []
    dirs = sorted((d for d in root.iterdir() if d.is_dir() and not d.name.endswith(".en-cours")), key=lambda d: d.name)
    removed = []
    for d in dirs[:-keep]:
        shutil.rmtree(d, onerror=_force)
        removed.append(d.name)
    return removed


def copy_external(cfg, dest: Path) -> Path | None:
    """Copie la sauvegarde dans backup.external_dir (autre disque, OneDrive…) et y garde le même nombre de copies."""
    ext = cfg.get("backup", "external_dir", default="")
    if not ext:
        return None
    root = Path(os.path.expandvars(os.path.expanduser(ext))) / "AI-Enterprise-Studio"
    if root.resolve() == backup_dir(cfg).resolve():
        raise BackupError("La copie externe doit utiliser un autre dossier.")
    with _operation_lock(backup_dir(cfg)):
        with _operation_lock(root):
            return _copy_external(cfg, dest, root)


def _copy_external(cfg, dest: Path, root: Path) -> Path:
    target = root / _safe_name(dest.name)
    _recover_previous(target)
    tmp = target.with_name(target.name + ".en-cours")
    shutil.rmtree(tmp, ignore_errors=True)
    shutil.copytree(dest, tmp)
    problems = verify_dir(tmp)
    if problems:
        shutil.rmtree(tmp, ignore_errors=True)
        raise BackupError("copie externe invalide : " + " ; ".join(problems))
    _publish_verified(tmp, target)
    keep = max(1, int(cfg.get("backup", "keep", default=14)))
    for d in sorted((d for d in root.iterdir() if d.is_dir() and not d.name.endswith(".en-cours")), key=lambda d: d.name)[:-keep]:
        shutil.rmtree(d, onerror=_force)
    return target


def daily(cfg, db) -> Path | None:
    """Une sauvegarde par jour au maximum. Ne lève jamais d'exception (le moteur doit continuer)."""
    if not cfg.get("backup", "enabled", default=True):
        return None
    today = datetime.now().strftime("%Y-%m-%d")
    if db.kv_get("last_backup_day") == today:
        return None
    try:
        dest = make_backup(cfg, db, today)
    except Exception as e:
        db.log("systeme", "sauvegarde", f"Sauvegarde impossible : {e}")
        _alert(cfg, db, f"Sauvegarde du jour impossible : {e}")
        return None
    db.kv_set("last_backup_day", today)
    db.log("systeme", "sauvegarde", f"Sauvegarde du jour vérifiée : {dest}")
    try:
        ext = copy_external(cfg, dest)
        if ext:
            db.log("systeme", "sauvegarde", f"Copie externe vérifiée : {ext}")
    except Exception as e:
        db.log("systeme", "sauvegarde", f"Copie externe impossible : {e}")
        _alert(cfg, db, f"Copie externe de la sauvegarde impossible : {e}")
    return dest


def _alert(cfg, db, message: str) -> None:
    try:
        from . import notify
        notify.send(cfg, db, "Sauvegarde : problème", message[:200])
    except Exception:
        pass


def list_backups(cfg) -> list[dict]:
    root = backup_dir(cfg)
    if not root.exists():
        return []
    out = []
    for d in sorted((d for d in root.iterdir() if d.is_dir() and not d.name.endswith(".en-cours")), key=lambda d: d.name, reverse=True):
        size = sum(f.stat().st_size for f in d.iterdir() if f.is_file())
        out.append({"name": d.name, "path": str(d), "size": size, "complete": (d / "manifeste.json").is_file()})
    return out


def engine_running(cfg, *, immutable: bool = False) -> bool:
    """Le moteur a-t-il fait un cycle il y a moins de 3 minutes ? (restaurer pendant qu'il tourne mélangerait tout)"""
    try:
        uri = Path(cfg.db_path).resolve().as_uri() + "?mode=ro"
        if immutable:
            uri += "&immutable=1"
        con = sqlite3.connect(uri, uri=True)
        try:
            row = con.execute("SELECT v FROM kv WHERE k='last_cycle_at'").fetchone()
        finally:
            con.close()
        if not row:
            return False
        last = datetime.fromisoformat(row[0])
        return datetime.now(last.tzinfo) - last < timedelta(minutes=3)
    except (sqlite3.Error, ValueError, OSError):
        return False


def restore(cfg, name: str, force: bool = False) -> dict:
    """Restauration intégrale : base, livrables et coffre des pièces validées. Le moteur doit être arrêté.

    Vérifie la sauvegarde d'abord (rien n'est touché si elle est abîmée), prépare les dossiers à côté, puis échange.
    L'état actuel est conservé dans data/archives/avant-restauration-<date>/."""
    name = _safe_name(name)
    from .process_lock import acquire, MaintenanceBusy, journal_path
    try:
        with acquire(cfg.db_path, exclusive=True), _operation_lock(backup_dir(cfg)):
            if journal_path(cfg.db_path).exists():
                raise BackupError("Restauration interrompue : utiliser recuperer-restauration.")
            return _restore(cfg, name, force)
    except MaintenanceBusy as exc:
        raise BackupError(str(exc)) from exc


def _require_no_sqlite_sidecars(db_path: Path):
    # Un WAL peut contenir des transactions confirmées absentes du fichier principal.
    # Même --forcer ne doit jamais autoriser leur suppression.
    if any(Path(str(db_path) + ext).exists() for ext in ("-wal", "-shm", "-journal")):
        raise BackupError("Fichiers SQLite auxiliaires présents : arrêter le moteur et toutes les connexions, puis vérifier la base avant restauration.")


def _restore(cfg, name: str, force: bool) -> dict:
    src = backup_dir(cfg) / name
    _recover_previous(src)
    if not src.is_dir():
        raise FileNotFoundError(f"Sauvegarde introuvable : {name}")
    problems = verify_dir(src)
    if problems:
        raise BackupError(f"Sauvegarde {name} non restaurable : " + " ; ".join(problems))
    db_path = Path(cfg.db_path)
    _require_no_sqlite_sidecars(db_path)
    # Une lecture SQLite classique en mode WAL peut créer elle-même les sidecars.
    # Lecture immutable uniquement après contrôle d'absence des sidecars ; ne remplace pas un verrou moteur.
    if not force and engine_running(cfg, immutable=True):
        raise BackupError("le moteur semble tourner (cycle il y a moins de 3 min) : arrête-le avant de restaurer.")
    _require_no_sqlite_sidecars(db_path)
    data = Path(cfg.data_dir)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    keep = data / "archives" / f"avant-restauration-{stamp}"
    keep.mkdir(parents=True, exist_ok=False)
    # Tous les éléments sont préparés dans une archive unique avant toute mutation.
    manifest = json.loads((src / "manifeste.json").read_text(encoding="utf-8"))
    extra = [key for key, archive in MEDIA_ARCHIVES.items() if archive in manifest["files"]]
    entries = _restore_entries(cfg, keep, extra)
    for key, live, stage, old in entries:
        if key == "studio.db":
            shutil.copy2(src / key, stage)
        else:
            stage.mkdir()
            zname = {"workspace": "livrables.zip", "pieces_validees": "pieces_validees.zip", **MEDIA_ARCHIVES}[key]
            with zipfile.ZipFile(src / zname) as z:
                for member in z.namelist():
                    target = (stage / member).resolve()
                    if stage.resolve() not in target.parents and target != stage.resolve():
                        raise BackupError(f"{zname} : chemin refusé ({member})")
                z.extractall(stage)
    for file in _vault_files(keep / "pieces_validees.restauration"):
        os.chmod(file, stat.S_IREAD)
    _require_no_sqlite_sidecars(db_path)
    # Les renommages doivent rester sur le même système de fichiers.
    for _, live, _, _ in entries:
        if live.parent.stat().st_dev != keep.stat().st_dev:
            raise BackupError("Restauration : les dossiers doivent être sur le même volume.")
    from .process_lock import journal_path
    marker = journal_path(db_path)
    state = {"version": 1, "archive": keep.name,
             "present": {key: live.exists() for key, live, _, _ in entries}}
    pending = marker.with_suffix(".tmp")
    with pending.open("w", encoding="utf-8") as fh:
        json.dump(state, fh)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(pending, marker)
    try:
        for _, live, stage, old in entries:
            if live.exists():
                os.replace(live, old)
            os.replace(stage, live)
        marker.unlink()
    except Exception:
        _rollback(cfg)
        raise
    return {"db": str(db_path), "workspace": str(cfg.workspace), "vault": str(_vault(cfg)), "previous": str(keep),
            "media_restored": extra, "legacy_media_preserved": len(extra) != len(MEDIA_ARCHIVES)}


def _restore_entries(cfg, keep, extra=()):
    targets = [("studio.db", Path(cfg.db_path)), ("workspace", Path(cfg.workspace)),
               ("pieces_validees", _vault(cfg))]
    targets.extend((key, Path(cfg.data_dir) / key) for key in extra)
    return [(key, live, keep / (key + ".restauration"), keep / key) for key, live in targets]


def _rollback(cfg):
    """Retour arrière idempotent ; ne supprime ni copie originale ni copie restaurée."""
    from .process_lock import journal_path
    marker = journal_path(cfg.db_path)
    if not marker.exists():
        return None
    state = json.loads(marker.read_text(encoding="utf-8"))
    name = state["archive"]
    if state.get("version") != 1 or not name.startswith("avant-restauration-"):
        raise BackupError("Journal de restauration inconnu : intervention manuelle requise.")
    keep = Path(cfg.data_dir) / "archives" / _safe_name(name)
    if not keep.is_dir():
        raise BackupError("Archive de récupération introuvable.")
    entries = _restore_entries(cfg, keep, [key for key in MEDIA_ARCHIVES if key in state["present"]])
    if set(state["present"]) != {key for key, _, _, _ in entries}:
        raise BackupError("Journal de restauration incomplet.")
    _require_no_sqlite_sidecars(Path(cfg.db_path))
    for key, live, stage, old in reversed(entries):
        displaced = keep / (key + ".restauration-interrompue")
        if old.exists() or (not state["present"][key] and not stage.exists()):
            if live.exists():
                if displaced.exists():
                    # Une interruption de récupération peut laisser une copie déplacée.
                    # Ne jamais écraser une version existante.
                    raise BackupError("Deux versions à examiner dans " + str(keep))
                os.replace(live, displaced)
            if old.exists():
                os.replace(old, live)
    marker.unlink()
    return keep


def recover_restore(cfg):
    """À lancer moteur/serveur arrêtés ; ne requiert pas d'ouverture SQLite."""
    from .process_lock import acquire, MaintenanceBusy
    try:
        with acquire(cfg.db_path, exclusive=True), _operation_lock(backup_dir(cfg)):
            return _rollback(cfg)
    except MaintenanceBusy as exc:
        raise BackupError(str(exc)) from exc


def _vault_files(d: Path | None):
    if not d or not d.exists():
        return []
    return [p for p in d.rglob("*") if p.is_file()]
