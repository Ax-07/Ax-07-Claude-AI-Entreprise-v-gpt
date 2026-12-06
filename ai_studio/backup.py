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

from . import schema_migrations as schema
import stat
import zipfile
from contextlib import closing, contextmanager
from datetime import datetime, timedelta
from pathlib import Path

from . import module_snapshot as ms

FILES = ("studio.db", "livrables.zip", "pieces_validees.zip", "config.json", "medias.zip", "videos.zip", "engine.sqlite", "local_ai_outputs.zip", ms.ARCHIVE)
MEDIA_ARCHIVES = {"medias": "medias.zip", "videos": "videos.zip"}
LOCAL_ARCHIVES = {"local_ai_outputs": "local_ai_outputs.zip"}
RESTORE_ARCHIVES = {**MEDIA_ARCHIVES, **LOCAL_ARCHIVES, ms.STORE: ms.ARCHIVE}
LOCAL_PAIR = ("engine.sqlite", "local_ai_outputs.zip")


def _queue_path(cfg):
    return Path(cfg.data_dir) / "local_ai" / "engine.sqlite"


def _queue_integrity(db_path, outputs):
    """Vérifie la base et la présence des vidéos terminées dans l'inventaire ZIP."""
    con = sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
    try:
        schema.check_version(con, schema.ENGINE_MIGRATIONS)
        if con.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise BackupError("File IA locale corrompue.")
        if con.execute("SELECT 1 FROM jobs WHERE state='running'").fetchone():
            raise BackupError("File IA locale active ou interrompue : résoudre les tâches en cours avant sauvegarde.")
        columns = {row[1] for row in con.execute("PRAGMA table_info(jobs)")}
        if "acknowledged_at" in columns and con.execute(
                "SELECT 1 FROM jobs WHERE state='interrupted' AND acknowledged_at IS NULL").fetchone():
            raise BackupError("File IA locale interrompue : vérification propriétaire requise avant sauvegarde.")
        for (jid,) in con.execute("SELECT id FROM jobs WHERE kind='generate' AND state='done'"):
            if str(jid) + ".mp4" not in outputs or outputs[str(jid) + ".mp4"] == hashlib.sha256(b"").hexdigest():
                raise BackupError("Production IA locale terminée absente ou vide.")
    finally:
        con.close()


def _backup_sources(cfg):
    return {"livrables": Path(cfg.workspace), "pieces_validees": _vault(cfg),
            "medias": Path(cfg.data_dir) / "medias", "videos": Path(cfg.data_dir) / "videos"}


def _file_inventory(root):
    """Empreintes des fichiers ordinaires ; refuse liens, jonctions et fichiers spéciaux."""
    def inspect(path):
        info = path.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise BackupError("Lien symbolique ou jonction refusé dans la sauvegarde.")
        if not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode)):
            raise BackupError("Fichier spécial refusé dans la sauvegarde.")
        return info
    result = {}
    if root.exists() or root.is_symlink():
        inspect(root)
        for path in root.rglob("*"):
            if stat.S_ISREG(inspect(path).st_mode):
                result[path.relative_to(root).as_posix()] = _sha256(path)
    return result


def _config_fingerprint(path):
    if path is None:
        return None
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
        raise BackupError("Configuration non ordinaire : sauvegarde refusée.")
    return _sha256(path)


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


def _creative_database_protected(folder: Path) -> bool:
    """Lire uniquement la base copiée, jamais ouvrir/rejouer ses sidecars.

    Une interruption ordinaire avant création du ZIP peut avoir déjà écrit
    studio.db. Ce seul fait ne prouve pas une conservation Creative.
    En cas de doute, garder la copie ; aucun secret ni reçu n'est retourné.
    """
    path = folder / "studio.db"
    try:
        # Un journal non résolu pourrait contenir un dossier absent de la
        # base principale : ne pas l'ignorer et ne jamais le supprimer.
        for suffix in ("-wal", "-shm", "-journal"):
            try:
                path.with_name(path.name + suffix).lstat()
            except FileNotFoundError:
                continue
            return True
        try:
            info = path.lstat()
        except FileNotFoundError:
            return False
        if not stat.S_ISREG(info.st_mode) or getattr(info,"st_file_attributes",0) & 0x400:
            return True
        from contextlib import closing
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as con:
            if con.execute("PRAGMA quick_check").fetchone() != ("ok",):
                return True
            if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='kv'").fetchone():
                return True
            return con.execute("SELECT 1 FROM kv WHERE k GLOB 'creative:render-review:v1:*' "
                               "OR k='parallel_document_batch:v1:unresolved' LIMIT 1").fetchone() is not None
    except (OSError,ValueError,RuntimeError,sqlite3.Error):
        return True


def _bounded_copy_zip(stream,max_members,*,max_central=8*1024**2):
    """Borner les allocations avant ZipFile, même si le ZIP ment sur son nombre.
    _EndRecData est le lecteur EOCD/ZIP64 de CPython testé par les matrices ;
    toute indisponibilité ou divergence est un refus, pas un fallback illimité.
    Le proxy borne aussi les lectures si le fichier change entre les contrôles.
    """
    def require(ok,message):
        if not ok:
            raise BackupError(message)
    class BoundedReader:
        def __init__(self,source):
            self.source=source
        def __getattr__(self,name):
            return getattr(self.source,name)
        def read(self,size=-1):
            if size<0:
                data=self.source.read(max_central+1)
                require(len(data)<=max_central,"Lecture ZIP hors limites")
                return data
            require(size<=max_central,"Lecture ZIP hors limites")
            return self.source.read(size)
    limited=BoundedReader(stream)
    try:
        end=zipfile._EndRecData(limited)
        require(end is not None and end[zipfile._ECD_DISK_NUMBER]==end[zipfile._ECD_DISK_START]==0
                and end[zipfile._ECD_ENTRIES_THIS_DISK]==end[zipfile._ECD_ENTRIES_TOTAL]
                and 0<=end[zipfile._ECD_ENTRIES_TOTAL]<=max_members
                and 0<=end[zipfile._ECD_SIZE]<=max_central,
                "Répertoire ZIP hors limites ou invalide")
        declared=end[zipfile._ECD_ENTRIES_TOTAL]
    except (AttributeError,IndexError,TypeError) as exc:
        raise BackupError("Précontrôle ZIP indisponible") from exc
    archive=zipfile.ZipFile(limited)
    try:
        require(len(archive.infolist())==declared,"Nombre de membres ZIP divergent")
        return archive
    except BaseException:
        archive.close()
        raise

def _creative_copy_protected(folder: Path) -> bool:
    """Ne pas traiter les ciphertexts Creative comme des copies ordinaires.

    Une copie antérieure au gel peut ne pas contenir le journal actuel.
    Tant que la destruction indépendante n'est pas qualifiée, toute copie
    contenant ce préfixe réservé est conservée, même après expiration.
    Ce contrôle est sans déchiffrement et sans lecture du profil actif.
    """
    try:
        info = folder.lstat()
    except FileNotFoundError:
        return False
    except OSError:
        return True
    if not stat.S_ISDIR(info.st_mode) or getattr(info,"st_file_attributes",0) & 0x400:
        return True
    # Une sauvegarde coordonnée P2 complète ou interrompue n'est PAS
    # une sauvegarde commune ordinaire : le coffre et le SQLite se trouvent
    # sous common/. La rétention historique ne doit jamais la remplacer ou
    # la purger, même si sa préparation est incomplète ou illisible.
    # Les marqueurs sont distincts du manifeste historique "manifeste.json".
    for marker in ("common","manifest.json"):
        try:
            (folder/marker).lstat()
        except FileNotFoundError:
            continue
        except OSError:
            return True
        return True
    archive = folder / "pieces_validees.zip"
    try:
        info = archive.lstat()
    except FileNotFoundError:
        # Le ZIP peut ne pas avoir encore été créé lors d'un refus de
        # sauvegarde historique. Une base saine sans dossier peut être reprise.
        return _creative_database_protected(folder)
    except OSError:
        return True
    if not stat.S_ISREG(info.st_mode) or getattr(info,"st_file_attributes",0) & 0x400:
        return True
    try:
        # Même lecteur borné que l'inventaire B8, sans importer Studio
        # (les branches historiques P2 ne contiennent pas ce module).
        # Une grande archive non classifiable reste conservée.
        if info.st_nlink!=1 or info.st_size>2*1024**3:
            return True
        with archive.open("rb") as stream, _bounded_copy_zip(stream,8192) as z:
            for entry in z.infolist():
                name = entry.filename.replace("\\","/").casefold()
                if "creative-review-v1" in name.split("/"):
                    return True
        # Un ZIP vide/substitué ne doit pas masquer un reçu Creative.
        return _creative_database_protected(folder)
    except (OSError,ValueError,RuntimeError,zipfile.BadZipFile):
        return True


def _refuse_protected_copy(folder: Path):
    if _creative_copy_protected(folder):
        raise BackupError("Copie Creative/documentaire protégée ou indéterminée : conserver et vérifier séparément.")


def _publish_verified(tmp: Path, dest: Path):
    """Ne supprime l'ancienne copie qu'après publication de la nouvelle."""
    previous = _previous(dest)
    _recover_previous(dest)
    _refuse_protected_copy(dest)
    if dest.exists():
        os.replace(dest, previous)
    try:
        os.replace(tmp, dest)
    except BaseException:
        if previous.exists() and not dest.exists():
            os.replace(previous, dest)
        raise
    if previous.exists():
        _refuse_protected_copy(previous)
        shutil.rmtree(previous, onerror=_force)


def make_backup(cfg, db, label: str | None = None) -> Path:
    label = _safe_name(label or datetime.now().strftime("%Y-%m-%d"))
    from .local_ai import queue_gate
    from .process_lock import MaintenanceBusy
    try:
        with _operation_lock(backup_dir(cfg)), queue_gate(cfg, exclusive=True):
            return _make_backup(cfg, db, label)
    except MaintenanceBusy as exc:
        raise BackupError("File IA locale occupée : réessayer la sauvegarde à l'arrêt du worker.") from exc


def _offline_read_connection(path):
    # Sous barrière exclusive : sans sidecars, immutable évite que la lecture
    # d'une base en WAL en crée. Avec sidecars préexistants, lire le WAL réel,
    # ne jamais les ignorer ni les supprimer.
    path = Path(path)
    sidecars = any(Path(str(path) + suffix).exists() or Path(str(path) + suffix).is_symlink()
                   for suffix in ("-wal", "-shm", "-journal"))
    uri = path.resolve().as_uri() + "?mode=ro" + ("" if sidecars else "&immutable=1")
    return sqlite3.connect(uri, uri=True, timeout=5)


def make_offline_backup(cfg, label: str | None = None) -> Path:
    """Capture au repos : interdit tous les accès coopératifs pendant la sauvegarde.
    Ne lance aucune migration et n'ouvre pas de connexion DB protégée partagée.
    """
    from types import SimpleNamespace
    from .local_ai import queue_gate
    from .process_lock import acquire, MaintenanceBusy, journal_path
    label = _safe_name(label or datetime.now().strftime("%Y-%m-%d_%H%M%S"))
    try:
        with acquire(cfg.db_path, exclusive=True), _operation_lock(backup_dir(cfg)), queue_gate(cfg, exclusive=True):
            if journal_path(cfg.db_path).exists():
                raise BackupError("Restauration interrompue : récupérer avant sauvegarde.")
            conn = _offline_read_connection(Path(cfg.db_path))
            try:
                return _make_backup(cfg, SimpleNamespace(conn=conn), label, offline=True)
            finally:
                conn.close()
    except MaintenanceBusy as exc:
        raise BackupError("Sauvegarde hors ligne : arrêter le moteur, le serveur et les workers.") from exc


def _make_backup(cfg, db, label: str, *, offline=False, native_coverage=(), native_destination=None) -> Path:
    if db.conn.in_transaction:
        raise BackupError("Transaction SQLite ouverte : terminer la transaction avant sauvegarde.")
    if native_coverage or native_destination is not None:
        # Appel interne du coordinateur, sous barrières exclusives. Jamais de
        # proxy de cfg : le témoin et les chemins R05 restent ceux du profil.
        from .module_native_backup import validate_capture_scope
        validate_capture_scope(cfg, native_coverage, native_destination, offline)
    from .module_maintenance import require_covered, CoordinationError
    try:
        require_covered(cfg, covered=native_coverage)
    except CoordinationError as exc:
        raise BackupError(str(exc)) from exc
    changes = db.conn.total_changes
    dest = Path(native_destination) if native_destination is not None else backup_dir(cfg) / label
    _recover_previous(dest)
    _refuse_protected_copy(dest)
    tmp = dest.with_name(dest.name + ".en-cours")
    _refuse_protected_copy(tmp)
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    sources = _backup_sources(cfg)
    fixture = ms.present(cfg)
    if fixture:
        if not offline:
            raise BackupError("Store P2 fictif : capture hors ligne obligatoire.")
        try:
            ms.validate_tree(Path(cfg.data_dir) / ms.STORE)
        except (ms.SnapshotError, sqlite3.Error, OSError) as exc:
            raise BackupError("Store P2 fictif incohérent.") from exc
        sources[ms.STORE] = Path(cfg.data_dir) / ms.STORE
    queue = _queue_path(cfg)
    outputs = queue.parent / "outputs"
    if queue.exists():
        sources["local_ai_outputs"] = outputs
    elif _file_inventory(outputs):
        raise BackupError("Productions IA locale sans file associée : sauvegarde refusée.")
    conf = Path(cfg.root) / "config.json" if hasattr(cfg, "root") else None
    config_digest = _config_fingerprint(conf)
    version = db.conn.execute("PRAGMA data_version").fetchone()[0]
    inventories = {name: _file_inventory(src) for name, src in sources.items()}
    target = sqlite3.connect(str(tmp / "studio.db"))
    try:
        db.conn.backup(target)
    finally:
        target.close()
    from .module_witness import check as check_witness, WitnessError
    try:
        from contextlib import closing
        with closing(sqlite3.connect((tmp / "studio.db").resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as copied:
            check_witness(cfg.db_path, copied)
    except (WitnessError, sqlite3.Error) as exc:
        raise BackupError("Historique P2 incohérent : capture refusée.") from exc
    if queue.exists():
        source = (_offline_read_connection(queue) if offline else
                  sqlite3.connect(queue.resolve().as_uri() + "?mode=ro", uri=True))
        try:
            target = sqlite3.connect(str(tmp / "engine.sqlite"))
            try:
                source.backup(target)
                target.execute("PRAGMA journal_mode=DELETE")
            finally:
                target.close()
        finally:
            source.close()
        _queue_integrity(tmp / "engine.sqlite", inventories["local_ai_outputs"])
    for name, src in sources.items():
        if src.exists():
            shutil.make_archive(str(tmp / name), "zip", src)
        else:
            with zipfile.ZipFile(tmp / f"{name}.zip", "w"):
                pass
    if any(_zip_inventory(tmp / (name + ".zip")) != inventories[name] or
           _file_inventory(src) != inventories[name] for name, src in sources.items()):
        raise BackupError("Fichiers modifiés pendant la sauvegarde : réessayer.")
    if (db.conn.in_transaction or db.conn.total_changes != changes or
            db.conn.execute("PRAGMA data_version").fetchone()[0] != version):
        raise BackupError("Base modifiée pendant la sauvegarde : réessayer.")
    if config_digest is not None:
        shutil.copy2(conf, tmp / "config.json")
        if _sha256(tmp / "config.json") != config_digest:
            raise BackupError("Configuration modifiée pendant la sauvegarde : réessayer.")
    if _config_fingerprint(conf) != config_digest:
        raise BackupError("Configuration modifiée pendant la sauvegarde : réessayer.")
    manifest = {"version": 4 if fixture else 3, "capture": "offline" if offline else "optimistic",
                "local_ai_included": queue.exists(), "created_at": datetime.now().isoformat(timespec="seconds"), "files": {
        f.name: {"sha256": _sha256(f), "size": f.stat().st_size} for f in sorted(tmp.iterdir()) if f.is_file()}}
    (tmp / "manifeste.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False), encoding="utf-8")
    problems = verify_dir(tmp)
    if problems:
        if not _creative_copy_protected(tmp):
            shutil.rmtree(tmp, ignore_errors=True)
        raise BackupError("sauvegarde invalide : " + " ; ".join(problems))
    # Retester après la vérification, qui peut prendre du temps pour les vidéos.
    if (db.conn.in_transaction or db.conn.total_changes != changes or
            db.conn.execute("PRAGMA data_version").fetchone()[0] != version):
        raise BackupError("Base modifiée pendant la sauvegarde : réessayer.")
    if any(_file_inventory(src) != inventories[name] for name, src in sources.items()):
        raise BackupError("Fichiers modifiés pendant la sauvegarde : réessayer.")
    if _config_fingerprint(conf) != config_digest:
        raise BackupError("Configuration modifiée pendant la sauvegarde : réessayer.")
    try:
        require_covered(cfg, covered=native_coverage)
    except CoordinationError as exc:
        raise BackupError(str(exc)) from exc
    _publish_verified(tmp, dest)
    if native_destination is None:
        prune(cfg, published=dest)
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
    if type(version) is not int or version not in (1, 2, 3, 4):
        return ["version de manifeste inconnue"]
    if (ms.ARCHIVE in manifest["files"]) != (version == 4) or (version == 4 and manifest.get("capture") != "offline"):
        return ["contrat multibase P2 incompatible"]
    for name, info in manifest["files"].items():
        if name not in FILES or not isinstance(info, dict) or not {"size", "sha256"} <= info.keys():
            return ["entrée de manifeste invalide"]
        p = d / name
        if p.is_symlink() or not p.is_file():
            problems.append(f"{name} manquant ou lien refusé")
        elif p.stat().st_size != info["size"] or _sha256(p) != info["sha256"]:
            problems.append(f"{name} modifié ou abîmé (empreinte différente)")
    required = ("studio.db", "livrables.zip", "pieces_validees.zip")
    if version >= 2:
        required += tuple(MEDIA_ARCHIVES.values())
    local = [name for name in LOCAL_PAIR if name in manifest["files"]]
    if version >= 3:
        if type(manifest.get("local_ai_included")) is not bool or len(local) != (2 if manifest["local_ai_included"] else 0):
            return ["file IA locale et productions doivent être sauvegardées ensemble"]
    elif local:
        return ["périmètre IA locale incompatible avec ce manifeste"]
    for name in required:
        if name not in manifest.get("files", {}):
            problems.append(f"{name} absent du manifeste")
    if problems:
        return problems
    con = None
    try:
        con = sqlite3.connect((d / "studio.db").resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
        schema.check_version(con, schema.STUDIO_MIGRATIONS)
        if con.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            problems.append("base SQLite corrompue")
        # Le coffre Creative doit correspondre aux reçus du MÊME SQLite.
        # Les pins P2 anciens n'ont pas le module : ne l'importer que si
        # un dossier ou un ciphertext réservé existe ; absence = refus.
        try:
            has_review = con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='kv'").fetchone() and con.execute(
                "SELECT 1 FROM kv WHERE k GLOB 'creative:render-review:v1:*' LIMIT 1").fetchone()
            with zipfile.ZipFile(d / "pieces_validees.zip") as pieces:
                has_cipher = any(n == "creative-review-v1" or n.startswith("creative-review-v1/") and not n.endswith("/")
                                 for n in pieces.namelist())
            if has_review or has_cipher:
                from .studio.creative_review_history import verify_vault_inventory
                verify_vault_inventory(con,_zip_inventory(d / "pieces_validees.zip"))
        except (ImportError, ValueError, RuntimeError, KeyError, TypeError, OSError, sqlite3.Error, zipfile.BadZipFile):
            problems.append("coffre chiffré Creative du bundle incohérent")
    except (sqlite3.Error, OSError):
        problems.append("base SQLite illisible")
    finally:
        if con is not None:
            con.close()
    for name in (n for n in manifest["files"] if n.endswith(".zip") and n != ms.ARCHIVE):
        try:
            with zipfile.ZipFile(d / name) as z:
                bad = z.testzip()
            if bad:
                problems.append(f"{name} : fichier abîmé ({bad})")
        except zipfile.BadZipFile:
            problems.append(f"{name} illisible")
    if not problems and local:
        try:
            _queue_integrity(d / "engine.sqlite", _zip_inventory(d / "local_ai_outputs.zip"))
        except (BackupError, sqlite3.Error, OSError, zipfile.BadZipFile):
            problems.append("file IA locale ou productions incohérentes")
    if not problems and version == 4:
        try:
            ms.validate_archive(d / ms.ARCHIVE)
        except (ms.SnapshotError, BackupError, sqlite3.Error, OSError, zipfile.BadZipFile):
            problems.append("store fictif P2 incohérent")
    return problems


def inspect_document_backup(cfg, name: str) -> dict:
    """Vérification complémentaire, sans restauration ni extraction."""
    from .incident_maintenance import verify_archived_documents, IncidentMaintenanceRefused
    with _operation_lock(backup_dir(cfg)):
        folder = backup_dir(cfg) / _safe_name(name)
        problems = verify_dir(folder)
        if problems:
            raise BackupError("Sauvegarde non vérifiable : " + " ; ".join(problems))
        try:
            return verify_archived_documents(folder)
        except IncidentMaintenanceRefused as exc:
            raise BackupError(str(exc)) from exc


def verify(cfg, name: str) -> list[str]:
    d = backup_dir(cfg) / _safe_name(name)
    if not d.is_dir():
        raise FileNotFoundError(f"Sauvegarde introuvable : {name}")
    return verify_dir(d)


def _force(func, path, exc_info):
    """Suppression d'un fichier en lecture seule (coffre des pièces validées), notamment sous Windows."""
    os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
    func(path)


def _prune_verified(root: Path, keep: int, *, published: Path | None = None) -> list[str]:
    """Ne jamais supprimer la copie publiée, ni les anciennes si les retenues sont douteuses."""
    if not root.exists():
        return []
    dirs = sorted((d for d in root.iterdir() if d.is_dir() and not d.name.endswith(".en-cours")),
                  key=lambda d: d.name)
    if len(dirs) <= keep:
        return []
    # Un nom personnalisé, une horloge reculée ou un changement de format peut
    # classer la copie qui vient d'être publiée parmi les anciennes. Ne jamais
    # rendre un chemin déjà supprimé, notamment avant sa copie externe.
    if published is not None and published not in dirs[-keep:]:
        return []
    try:
        # Politique conservatrice : si une copie retenue est douteuse, suspendre la
        # rétention entière plutôt que de risquer de perdre le dernier point sain.
        for d in dirs[-keep:]:
            info = d.lstat()
            if (d.is_symlink() or getattr(info, "st_file_attributes", 0) & 0x400
                    or verify_dir(d)):
                return []
    except Exception:
        return []  # accès/lecture impossible : ne rien supprimer
    removed = []
    for d in dirs[:-keep]:
        info = d.lstat()
        if d.is_symlink() or getattr(info, "st_file_attributes", 0) & 0x400:
            continue
        if _creative_copy_protected(d):
            continue
        shutil.rmtree(d, onerror=_force)
        removed.append(d.name)
    return removed


def prune(cfg, *, published: Path | None = None) -> list[str]:
    return _prune_verified(backup_dir(cfg), max(1, int(cfg.get("backup", "keep", default=14))),
                           published=published)


def external_encrypted(cfg) -> bool:
    """Copie externe chiffrée (par défaut, ADR-018) ; backup.external_encrypt=false garde l'ancienne copie en clair."""
    return cfg.get("backup", "external_encrypt", default=True) is not False


def external_root(cfg) -> Path | None:
    ext = cfg.get("backup", "external_dir", default="")
    if not ext:
        return None
    base = Path(os.path.expandvars(os.path.expanduser(ext)))
    return base / ("AI-Enterprise-Studio-chiffre" if external_encrypted(cfg) else "AI-Enterprise-Studio")


def external_problem(cfg) -> str | None:
    """Ce qui empêche la copie externe chiffrée (pour le tableau de bord), ou None."""
    if external_root(cfg) is None or not external_encrypted(cfg):
        return None
    from .backup_crypto import problem
    return problem()


def copy_external(cfg, dest: Path) -> Path | None:
    """Copie la sauvegarde dans backup.external_dir (autre disque, OneDrive…) et y garde le même nombre de copies.
    Par défaut la copie est un fichier chiffré `.aesbak` (backup_crypto) ; sans phrase secrète, rien n'est copié."""
    ext = cfg.get("backup", "external_dir", default="")
    if not ext:
        return None
    if external_encrypted(cfg):
        return _copy_external_encrypted(cfg, dest)
    root = Path(os.path.expandvars(os.path.expanduser(ext))) / "AI-Enterprise-Studio"
    if root.resolve() == backup_dir(cfg).resolve():
        raise BackupError("La copie externe doit utiliser un autre dossier.")
    with _operation_lock(backup_dir(cfg)):
        with _operation_lock(root):
            return _copy_external(cfg, dest, root)


def _copy_external_encrypted(cfg, dest: Path) -> Path:
    from . import backup_crypto as bc
    reason = bc.problem()
    if reason:
        raise BackupError("Copie externe non chiffrable : " + reason)
    try:
        return _copy_external_encrypted_checked(cfg, dest, bc)
    except bc.CryptoError as exc:
        raise BackupError("Copie externe chiffrée impossible : " + str(exc)) from None


def _copy_external_encrypted_checked(cfg, dest: Path, bc) -> Path:
    root = external_root(cfg)
    if root.resolve() == backup_dir(cfg).resolve():
        raise BackupError("La copie externe doit utiliser un autre dossier.")
    problems = verify_dir(dest)
    if problems:
        raise BackupError("sauvegarde locale invalide : " + " ; ".join(problems))
    with _operation_lock(backup_dir(cfg)):
        root.mkdir(parents=True, exist_ok=True)
        with _operation_lock(root):
            target = root / (_safe_name(dest.name) + bc.SUFFIX)
            bc.encrypt_tree(dest, target, _crypto_workdir(cfg), bc.passphrase())
            bc.prune(root, max(1, int(cfg.get("backup", "keep", default=14))))
            return target


def _crypto_workdir(cfg) -> Path:
    """Archives en clair temporaires du chiffrement : disque local, hors du dossier des sauvegardes."""
    return backup_dir(cfg).with_name("sauvegardes.chiffrement")


def restore_external(cfg, encrypted: Path) -> Path:
    """Déchiffre une copie externe `.aesbak` dans les sauvegardes locales et la vérifie ; puis `restaurer NOM`."""
    from . import backup_crypto as bc
    encrypted = Path(encrypted)
    if not encrypted.name.endswith(bc.SUFFIX):
        raise BackupError(f"Fichier {bc.SUFFIX} attendu.")
    try:
        return _restore_external(cfg, encrypted, bc)
    except bc.CryptoError as exc:
        raise BackupError(str(exc)) from None


def _restore_external(cfg, encrypted: Path, bc) -> Path:
    name = _safe_name(encrypted.name[:-len(bc.SUFFIX)])
    if name.startswith("quotidien-"):            # bundle des stores natifs (maintenance_native) : sa propre racine
        from . import module_native_backup as native
        native._name(name)
        return bc.decrypt_tree(encrypted, native._root(cfg) / name, _crypto_workdir(cfg), bc.passphrase())
    root = backup_dir(cfg)
    root.mkdir(parents=True, exist_ok=True)
    with _operation_lock(root):
        dest = bc.decrypt_tree(encrypted, root / name, _crypto_workdir(cfg), bc.passphrase())
    problems = verify_dir(dest)
    if problems:
        raise BackupError("Sauvegarde déchiffrée mais invalide : " + " ; ".join(problems))
    return dest


def _copy_external(cfg, dest: Path, root: Path) -> Path:
    target = root / _safe_name(dest.name)
    _recover_previous(target)
    _refuse_protected_copy(target)
    tmp = target.with_name(target.name + ".en-cours")
    _refuse_protected_copy(tmp)
    shutil.rmtree(tmp, ignore_errors=True)
    shutil.copytree(dest, tmp)
    problems = verify_dir(tmp)
    if problems:
        if not _creative_copy_protected(tmp):
            shutil.rmtree(tmp, ignore_errors=True)
        raise BackupError("copie externe invalide : " + " ; ".join(problems))
    _publish_verified(tmp, target)
    _prune_verified(root, max(1, int(cfg.get("backup", "keep", default=14))), published=target)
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
    except Exception:
        db.log("systeme", "sauvegarde", "Sauvegarde impossible : vérifier l'état des fichiers et des processus")
        _alert(cfg, db, "Sauvegarde du jour impossible : vérifier le tableau de bord.")
        return None
    db.kv_set("last_backup_day", today)
    db.log("systeme", "sauvegarde", "Sauvegarde du jour vérifiée")
    try:
        ext = copy_external(cfg, dest)
        if ext:
            db.log("systeme", "sauvegarde", "Copie externe vérifiée")
    except Exception:
        db.log("systeme", "sauvegarde", "Copie externe impossible")
        _alert(cfg, db, "Copie externe de la sauvegarde impossible : vérifier la destination.")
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
    _require_no_sqlite_sidecars(src / "studio.db")
    from .incident_maintenance import (require_safe_restore as require_incident_restore,
                                       verify_archived_documents, IncidentMaintenanceRefused)
    try:
        require_incident_restore(db_path, src / "studio.db")
        verify_archived_documents(src)
    except IncidentMaintenanceRefused as exc:
        raise BackupError(str(exc)) from exc
    if ms.present(cfg):
        manifest_preview = json.loads((src / "manifeste.json").read_text(encoding="utf-8"))
        if ms.ARCHIVE not in manifest_preview["files"]:
            raise BackupError("Store P2 fictif absent de la sauvegarde.")
        try:
            ms.validate_tree(Path(cfg.data_dir) / ms.STORE)
        except (ms.SnapshotError, sqlite3.Error, OSError) as exc:
            raise BackupError("Store P2 fictif actuel incohérent.") from exc
    from .module_maintenance import require_safe_restore, CoordinationError
    try:
        crm_diverged = require_safe_restore(cfg, src / "studio.db", crm_override=force)
    except CoordinationError as exc:
        raise BackupError(str(exc)) from exc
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
    extra = [key for key, archive in RESTORE_ARCHIVES.items() if archive in manifest["files"]]
    if "engine.sqlite" in manifest["files"]:
        extra.append("engine.sqlite")
        _queue_path(cfg).parent.mkdir(parents=True, exist_ok=True)
        _require_no_sqlite_sidecars(_queue_path(cfg))
    entries = _restore_entries(cfg, keep, extra)
    for key, live, stage, old in entries:
        if key in ("studio.db", "engine.sqlite"):
            shutil.copy2(src / key, stage)
        else:
            stage.mkdir()
            zname = {"workspace": "livrables.zip", "pieces_validees": "pieces_validees.zip", **RESTORE_ARCHIVES}[key]
            with zipfile.ZipFile(src / zname) as z:
                for member in z.namelist():
                    target = (stage / member).resolve()
                    if stage.resolve() not in target.parents and target != stage.resolve():
                        raise BackupError(f"{zname} : chemin refusé ({member})")
                z.extractall(stage)
    if crm_diverged:
        # Restauration forcée d'un CRM réel : aucune opposition actuelle ne doit disparaître.
        reapply_oppositions(db_path, keep / "studio.db.restauration")
    if ms.STORE in extra:
        try:
            ms.validate_tree(keep / (ms.STORE + ".restauration"))
        except (ms.SnapshotError, sqlite3.Error, OSError) as exc:
            raise BackupError("Store P2 fictif restauré incohérent.") from exc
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
            "media_restored": [key for key in extra if key in MEDIA_ARCHIVES],
            "legacy_media_preserved": not set(MEDIA_ARCHIVES) <= set(extra),
            "local_ai_restored": "engine.sqlite" in extra}


def _oppositions(conn) -> set[str]:
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type IN ('table','view')")}
    emails = set()
    if "crm_blocked_emails" in tables:
        emails.update(r[0] for r in conn.execute("SELECT email FROM crm_blocked_emails"))
    elif "crm_suppressions" in tables:
        emails.update(r[0] for r in conn.execute("SELECT email FROM crm_suppressions"))
    if "prospects" in tables:
        emails.update(r[0] for r in conn.execute("SELECT lower(trim(email)) FROM prospects WHERE status='stop'"))
    return {e for e in emails if isinstance(e, str) and e}


def reapply_oppositions(live_db: Path, staged_db: Path) -> int:
    """Copie dans la base restaurée (préparée, pas encore en place) toutes les oppositions de la base
    actuelle : registre CRM (alias compris) et STOP historiques des prospects. Vérifie le résultat."""
    with closing(sqlite3.connect(live_db.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as live:
        wanted = _oppositions(live)
    from .business import suppression
    conn = sqlite3.connect(staged_db, isolation_level=None)
    try:
        conn.execute("BEGIN IMMEDIATE")
        try:
            suppression.install(conn)
            stamp = datetime.now().isoformat(timespec="seconds")
            for email in sorted(wanted):
                conn.execute("INSERT OR IGNORE INTO crm_suppressions VALUES (?,?)", (email, stamp))
            suppression.enforce(conn)
            missing = wanted - _oppositions(conn)
            if missing:
                raise BackupError("Oppositions non réappliquées : restauration annulée.")
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
    finally:
        conn.close()
    return len(wanted)


def _restore_entries(cfg, keep, extra=()):
    targets = [("studio.db", Path(cfg.db_path)), ("workspace", Path(cfg.workspace)),
               ("pieces_validees", _vault(cfg))]
    for key in extra:
        live = (_queue_path(cfg) if key == "engine.sqlite" else
                _queue_path(cfg).parent / "outputs" if key == "local_ai_outputs" else Path(cfg.data_dir) / key)
        targets.append((key, live))
    return [(key, live, keep / (key + ".restauration"), keep / key) for key, live in targets]


def _rollback(cfg):
    """Retour arrière idempotent ; ne supprime ni copie originale ni copie restaurée."""
    from .process_lock import journal_path
    marker = journal_path(cfg.db_path)
    if not marker.exists():
        return None
    state = json.loads(marker.read_text(encoding="utf-8"))
    name = state["archive"]
    if state.get("version") == 2:
        from .module_native_backup import rollback_missing
        return rollback_missing(cfg, state, marker)
    if state.get("version") != 1 or not name.startswith("avant-restauration-"):
        raise BackupError("Journal de restauration inconnu : intervention manuelle requise.")
    keep = Path(cfg.data_dir) / "archives" / _safe_name(name)
    if not keep.is_dir():
        raise BackupError("Archive de récupération introuvable.")
    extra = [key for key in (*RESTORE_ARCHIVES, "engine.sqlite") if key in state["present"]]
    if ("engine.sqlite" in extra) != ("local_ai_outputs" in extra):
        raise BackupError("Journal de restauration IA locale incomplet.")
    if "engine.sqlite" in extra:
        _require_no_sqlite_sidecars(_queue_path(cfg))
    entries = _restore_entries(cfg, keep, extra)
    if set(state["present"]) != {key for key, _, _, _ in entries}:
        raise BackupError("Journal de restauration incomplet.")
    _require_no_sqlite_sidecars(Path(cfg.db_path))
    # Préflight : ne pas déclarer récupéré un état dont un élément d'origine manque.
    for key, live, stage, old in entries:
        displaced = keep / (key + ".restauration-interrompue")
        if type(state["present"][key]) is not bool:
            raise BackupError("Journal de restauration invalide.")
        if state["present"][key] and not old.exists():
            if not live.exists() or (not stage.exists() and not displaced.exists()):
                raise BackupError("État précédent incomplet : intervention manuelle requise.")
        if old.exists() and live.exists() and (stage.exists() or displaced.exists()):
            raise BackupError("Versions de restauration ambiguës : intervention manuelle requise.")
        if not state["present"][key] and (old.exists() or (stage.exists() and live.exists())):
            raise BackupError("Versions de restauration ambiguës : intervention manuelle requise.")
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
