"""Fenêtre de maintenance quotidienne pour les stores natifs (Studio, Automation, Cloud).

La sauvegarde quotidienne du moteur ne couvre que la base commune : dès qu'un store natif existe
(``studio-arrangement``, ``automation.db``, ``multimedia``), ``backup.make_backup`` refuse de tourner,
car ces stores ne se capturent de façon cohérente qu'au repos, par la capture coordonnée de
``module_native_backup`` (moteur et tableau de bord arrêtés, verrou P0 exclusif).

Ce module ne réimplémente aucune capture :

- côté moteur, ``request`` dit si la fenêtre du jour est due (une seule demande par jour). Lancé par
  ``demarrer.sh`` / ``demarrer.bat`` (variable ``AI_STUDIO_LANCEUR=1``), le moteur s'arrête avec le code
  ``MAINTENANCE_EXIT`` ; sinon le propriétaire est prévenu de lancer la maintenance lui-même ;
- côté lanceur, moteur arrêté, ``run`` appelle la capture coordonnée existante, publie sa base commune
  vérifiée dans les sauvegardes ordinaires, fait les copies externes, élague, journalise et prévient en
  cas d'échec. Le lanceur relance ensuite le moteur, quel que soit le résultat.
"""
from __future__ import annotations

import os
import shutil
from datetime import datetime
from pathlib import Path

MAINTENANCE_EXIT = 75          # EX_TEMPFAIL : arrêt volontaire, relance attendue après maintenance
LAUNCHER_ENV = "AI_STUDIO_LANCEUR"
PREFIX = "quotidien-"


def _today() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def native_stores(cfg) -> list[str]:
    from . import module_coordination as mc
    from .module_native_backup import TARGETS
    return [name for name in TARGETS if mc._exists(Path(cfg.data_dir) / name)]


def due(cfg, db, today: str | None = None) -> bool:
    today = today or _today()
    return (bool(cfg.get("backup", "enabled", default=True)) and bool(native_stores(cfg))
            and db.kv_get("last_backup_day") != today
            and db.kv_get("native_maintenance_requested") != today)


def request(cfg, db) -> bool:
    """Moteur : True s'il doit s'arrêter maintenant pour la fenêtre de maintenance du jour."""
    today = _today()
    if not due(cfg, db, today):
        return False
    db.kv_set("native_maintenance_requested", today)
    if os.environ.get(LAUNCHER_ENV) != "1":
        db.log("systeme", "sauvegarde", "Sauvegarde native due : arrêter le moteur puis lancer "
                                         "« python -m ai_studio maintenance-native »")
        from .backup import _alert
        _alert(cfg, db, "Sauvegarde du jour en attente : arrêter le moteur puis lancer la maintenance native.")
        return False
    db.log("systeme", "sauvegarde", "Arrêt du moteur pour la sauvegarde native du jour")
    return True


def _publish_common(cfg, bundle: Path, label: str) -> Path:
    """Copie la base commune vérifiée du bundle dans les sauvegardes ordinaires (jamais d'écrasement)."""
    from . import backup
    dest = backup.backup_dir(cfg) / label
    if dest.exists():
        return dest
    tmp = dest.with_name(dest.name + ".en-cours")
    shutil.rmtree(tmp, ignore_errors=True)
    shutil.copytree(bundle / "common", tmp)
    problems = backup.verify_dir(tmp)
    if problems:
        shutil.rmtree(tmp, ignore_errors=True)
        raise backup.BackupError("Copie de la base commune invalide : " + " ; ".join(problems))
    os.replace(tmp, dest)
    return dest


def _bundles(root: Path) -> list[Path]:
    return sorted(p for p in root.iterdir() if p.is_dir() and p.name.startswith(PREFIX)) if root.is_dir() else []


def _prune_bundles(root: Path, keep: int) -> list[str]:
    """Seuls les bundles quotidiens publiés par ce module sont élagués ; jamais une capture manuelle."""
    removed = []
    for old in _bundles(root)[:-keep] if keep > 0 else []:
        shutil.rmtree(old)
        removed.append(old.name)
    return removed


def _copy_bundle_external(cfg, bundle: Path, digest: str, keep: int) -> Path | None:
    from . import module_native_backup as native
    from . import backup
    ext = cfg.get("backup", "external_dir", default="")
    if not ext:
        return None
    if backup.external_encrypted(cfg):           # ADR-018 : fichier chiffré, jamais le bundle en clair
        from . import backup_crypto as bc
        reason = bc.problem()
        if reason:
            raise native.CoordinationError("Copie externe non chiffrable : " + reason)
        root = backup.external_root(cfg) / "natifs"
        target = root / (bundle.name + bc.SUFFIX)
        if target.exists():
            return target
        bc.encrypt_tree(bundle, target, backup._crypto_workdir(cfg), bc.passphrase())
        bc.prune(root, keep, PREFIX + "*" + bc.SUFFIX)
        return target
    root = Path(os.path.expandvars(os.path.expanduser(ext))) / "AI-Enterprise-Studio" / "natifs"
    target = root / bundle.name
    if target.exists():
        return target
    root.mkdir(parents=True, exist_ok=True)
    tmp = root / (bundle.name + ".en-cours")
    shutil.rmtree(tmp, ignore_errors=True)
    shutil.copytree(bundle, tmp)
    if native._digest(tmp / "manifest.json") != digest or native._inventory(tmp) != native._inventory(bundle):
        shutil.rmtree(tmp, ignore_errors=True)
        raise native.CoordinationError("Copie externe du bundle natif divergente.")
    os.replace(tmp, target)
    _prune_bundles(root, keep)
    return target


def settle_sqlite(cfg) -> list[str]:
    """Lanceur, moteur arrêté, verrou exclusif tenu : une base laissée avec ses fichiers -wal, -shm ou -journal
    (processus arrêté sans fermer une connexion, coupure) est rouverte normalement, ce qui applique son journal
    comme le ferait toute ouverture après un arrêt brutal : rien n'est supprimé, les transactions confirmées
    rejoignent le fichier principal. Point de contrôle complet, contrôle d'intégrité, fermeture ; si un fichier
    annexe subsiste, la capture le refusera comme avant. Renvoie les bases remises d'aplomb (07/12/2026)."""
    import sqlite3
    from contextlib import closing
    from . import module_coordination as mc
    from .process_lock import acquire
    data = Path(cfg.data_dir)
    recovered = []
    with acquire(cfg.db_path, exclusive=True):
        for path in (Path(cfg.db_path), data / "automation.db"):
            if not mc._exists(path) or not any(mc._exists(Path(str(path) + s)) for s in ("-wal", "-shm", "-journal")):
                continue
            mc._regular(path)
            with closing(sqlite3.connect(path, isolation_level=None)) as conn:
                conn.execute("PRAGMA busy_timeout=5000")
                busy = conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
                if busy and busy[0]:
                    raise RuntimeError(f"{path.name} encore utilisée : arrêter toutes les connexions.")
                if conn.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                    raise RuntimeError(f"{path.name} : contrôle d'intégrité en échec, vérifier la base.")
            recovered.append(path.name)
    return recovered


def run(cfg) -> dict:
    """Lanceur, moteur et tableau de bord arrêtés. Ne lève jamais : la relance du moteur doit suivre."""
    from . import backup
    from . import module_native_backup as native
    today = _today()
    report = {"status": "rien", "day": today, "stores": native_stores(cfg)}
    if not report["stores"]:
        return report
    keep = max(1, int(cfg.get("backup", "keep", default=14)))
    name = PREFIX + today
    try:
        bundle = native._root(cfg) / name
        if bundle.exists():
            report["status"] = "deja"
            _record(cfg, report)
            return report
        report["recovered"] = settle_sqlite(cfg)
        bundle, digest = native.capture(cfg, name)
        common = _publish_common(cfg, bundle, today)
        report.update(status="ok", bundle=str(bundle), digest=digest, common=str(common))
        backup.prune(cfg, published=common)
        _prune_bundles(native._root(cfg), keep)
        try:
            external = backup.copy_external(cfg, common)
            external_bundle = _copy_bundle_external(cfg, bundle, digest, keep)
            report["external"] = bool(external or external_bundle)
        except Exception as exc:       # la sauvegarde locale reste valable
            report["external_error"] = type(exc).__name__
    except Exception as exc:
        report.update(status="echec", error=type(exc).__name__, detail=str(exc)[:300])
    _record(cfg, report)
    return report


def _record(cfg, report: dict) -> None:
    from .backup import _alert
    from .db import DB
    try:
        db = DB(cfg.db_path)
    except Exception:
        return
    try:
        if report["status"] == "deja":
            db.kv_set("last_backup_day", report["day"])
        elif report["status"] == "ok":
            if report.get("recovered"):
                db.log("systeme", "sauvegarde", "Base(s) remise(s) d'aplomb avant la sauvegarde (journal SQLite appliqué) : "
                                                 + ", ".join(report["recovered"]))
            db.kv_set("last_backup_day", report["day"])
            db.kv_set("native_bundle_digest:" + Path(report["bundle"]).name, report["digest"])
            db.log("systeme", "sauvegarde", f"Sauvegarde native du jour vérifiée ({', '.join(report['stores'])}) — "
                                             f"empreinte {report['digest'][:12]}…")
            if "external_error" in report:
                db.log("systeme", "sauvegarde", "Copie externe impossible")
                _alert(cfg, db, "Copie externe de la sauvegarde impossible : vérifier la destination.")
        elif report["status"] == "echec":
            db.log("systeme", "sauvegarde", "Sauvegarde native impossible : " + report["detail"])
            _alert(cfg, db, "Sauvegarde du jour impossible : " + report["detail"][:150])
    finally:
        db.conn.close()
