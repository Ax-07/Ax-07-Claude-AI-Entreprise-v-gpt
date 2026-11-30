"""Bundle coordonné P2. Les adaptateurs natifs sont explicitement installés.

Aucun import de module indiqué par un payload. Aucun transport. Le registre
commun n'est jamais remplacé par cette procédure de restauration. Les stores
existants ne sont jamais écrasés. Les services métiers doivent être arrêtés :
Studio et Automation n'ont pas encore tous les accès sous la barrière P0.
"""
from contextlib import ExitStack, closing, contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import stat
import tempfile
import uuid

from . import backup, module_coordination as mc, module_witness as mw
from .module_maintenance import CoordinationError, _snapshot, require_covered
from .process_lock import acquire, journal_path

ROOT = "coordination-snapshots"
TARGETS = ("studio-arrangement", "automation.db", "multimedia")
CLOUD_LOCKS = {"jobs.sqlite3.operation.lock", "jobs.sqlite3.creative-render.lock",
               "jobs.sqlite3.media.runway.lock"}
COVERAGE = frozenset((*TARGETS, "creative-finance.bound", "creative-snapshots"))
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,62}\Z")
HEX = re.compile(r"[0-9a-f]{64}\Z")


def _fail(message):
    raise CoordinationError(message)


def _root(cfg):
    root = Path(cfg.data_dir) / ROOT
    root.mkdir(exist_ok=True, mode=0o700)
    mc._regular(root, directory=True)
    return root


def _name(name):
    if not isinstance(name, str) or not NAME.fullmatch(name):
        _fail("Nom de bundle invalide.")
    return name


def _digest(path):
    mc._regular(path)
    return backup._sha256(path)


def _inventory(root):
    mc._regular(root, directory=True)
    result = backup._file_inventory(root)
    for p in root.rglob("*"):
        if p.is_file() and p.stat().st_nlink != 1:
            _fail("Lien physique refusé dans le bundle.")
    return result


def _sync(path):
    if os.name != "nt":
        fd = os.open(path, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def _flush_tree(root):
    for p in root.rglob("*"):
        if p.is_file():
            # Sur Windows FlushFileBuffers requiert un descripteur en écriture.
            # Il s'agit exclusivement des copies de préparation, jamais du live.
            with p.open("rb+" if os.name == "nt" else "rb") as stream:
                os.fsync(stream.fileno())
    for p in sorted((p for p in root.rglob("*") if p.is_dir()), key=lambda p: len(p.parts), reverse=True):
        _sync(p)
    _sync(root)


def _atomic_json(path, value):
    tmp = path.with_name(path.name + ".pending-" + uuid.uuid4().hex)
    with tmp.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, sort_keys=True, ensure_ascii=True)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(tmp, path)
    _sync(path.parent)


@contextmanager
def _offline(cfg):
    from .local_ai import queue_gate
    with acquire(cfg.db_path, exclusive=True), backup._operation_lock(backup.backup_dir(cfg)), queue_gate(cfg, exclusive=True):
        if mc._exists(journal_path(cfg.db_path)):
            _fail("Restauration interrompue : récupération P0 requise.")
        with closing(mc._open(Path(cfg.db_path))) as common:
            mw.check(cfg.db_path, common)
            mc._binding(cfg, common)
            _snapshot(Path(cfg.db_path))
            if common.execute("SELECT 1 FROM budget_operations WHERE state IN ('active','uncertain') LIMIT 1").fetchone():
                _fail("Réservation R05 non terminale.")
            yield common


def _common_hash(conn):
    # Empreinte du contenu logique entier, pas de nouveau solde ou registre.
    h = hashlib.sha256()
    h.update(str(conn.execute("PRAGMA user_version").fetchone()[0]).encode())
    for statement in conn.iterdump():
        h.update(statement.encode("utf-8"))
        h.update(b"\n")
    return h.hexdigest()


def validate_capture_scope(cfg, coverage, destination, offline):
    """Contrat interne de _make_backup : destination fixe, aucun proxy."""
    if not offline or destination is None or not set(coverage) <= COVERAGE:
        _fail("Périmètre de capture native invalide.")
    path = Path(destination)
    if (path.name != "common" or path.parent.parent != Path(cfg.data_dir) / ROOT
            or not path.parent.name.startswith(".capture-") or mc._exists(path)):
        _fail("Destination commune native invalide.")


def _native_studio():
    from .studio import archive
    from .studio.repository import Store
    from .studio.guard import import_gate
    return archive, Store, import_gate


def _native_cloud():
    from .multimedia import backup_bridge
    from .multimedia.locking import operation_lock
    return backup_bridge, operation_lock


def _db_check(path, version):
    with closing(mc._open(path)) as db:
        if db.execute("PRAGMA user_version").fetchone() != (version,) or db.execute("PRAGMA integrity_check").fetchone() != ("ok",) or db.execute("PRAGMA foreign_key_check").fetchone():
            _fail("Schéma ou intégrité métier incompatible.")


def _automation_check(path):
    # Lecture des vraies versions avec les validateurs natifs, sans Repository()
    # qui pourrait lancer une migration ou créer une base absente.
    from .automation.workflows import Repository
    _db_check(path, 9)
    with closing(mc._open(path)) as db:
        db.row_factory = sqlite3.Row
        if db.execute("SELECT 1 FROM automation_design_proposals p WHERE NOT EXISTS "
                      "(SELECT 1 FROM automation_design_decisions d WHERE d.series_id=p.series_id)").fetchone():
            _fail("Proposition Automation non terminale.")
        if db.execute("SELECT 1 FROM automation_runs WHERE state IN ('queued','running','paused')").fetchone():
            _fail("Exécution Automation non terminale.")
        if db.execute("SELECT 1 FROM automation_schedules WHERE state!='disabled'").fetchone():
            _fail("Planification Automation non désactivée.")
        if db.execute("SELECT 1 FROM automation_mock_operations WHERE state NOT IN ('denied','settled','released')").fetchone():
            _fail("Autorisation Automation non terminale.")
        for row in db.execute("SELECT id,head FROM automation_workflows"):
            head = Repository._head(db, row["id"])
            if head["head"] != row["head"]:
                _fail("Historique Automation divergent.")
            for version in range(1, row["head"]+1):
                revision = Repository._revision(db, row["id"], version)
                if revision["document"]["enabled"] is not False:
                    _fail("Workflow Automation activé.")


def _studio_check(path):
    _db_check(path / "projects.sqlite3", 2)
    with closing(mc._open(path / "projects.sqlite3")) as db:
        if "studio_arrangements" in mc._tables(db) and db.execute(
                "SELECT 1 FROM studio_arrangements WHERE status IN ('pending','approved')").fetchone():
            _fail("Arrangement Studio non terminal.")
    exports = path / "exports.sqlite3"
    if mc._exists(exports):
        _db_check(exports, 1)
        with closing(mc._open(exports)) as db:
            if db.execute("SELECT 1 FROM export_jobs WHERE status NOT IN ('succeeded','failed','cancelled','interrupted')").fetchone():
                _fail("Export Studio non terminal.")
            # Le stockage des exports n'est pas encore couvert par le contrat
            # de référence natif : refus plutôt que restaurer un résultat ambigu.
            if db.execute("SELECT 1 FROM export_jobs").fetchone():
                _fail("Historique exports Studio : contrat natif complémentaire requis.")
    if mc._exists(path/"exports") and _inventory(path/"exports"):
        _fail("Productions Studio hors contrat.")
    for name in ("staging", "quarantine"):
        folder = path / name
        if mc._exists(folder) and _inventory(folder):
            _fail("Fichiers Studio en attente ou quarantaine : conserver et traiter séparément.")


def _cloud_check(path, common):
    bridge, _ = _native_cloud()
    bridge._finance_state(common)
    bridge._validate_cloud(path, common)
    for key, raw in common.execute("SELECT k,v FROM kv WHERE k GLOB 'creative:r05:*'"):
        record = json.loads(raw)
        if record.get("stage") not in ("consumed", "revoked"):
            _fail("Autorisation financière Cloud non terminale.")
        if record["stage"] == "consumed" and not common.execute(
                "SELECT 1 FROM budget_operations WHERE operation_key=? AND state IN ('settled','released')", (key,)).fetchone():
            _fail("Consommation Cloud sans reçu terminal.")
    # Le bridge historique permet certaines demandes en attente. Ici aucun
    # droit de soumettre ne doit renaître lors d'une restauration de stockage.
    with closing(mc._open(path / "jobs.sqlite3")) as db:
        if db.execute("SELECT 1 FROM jobs WHERE state NOT IN ('succeeded','failed','cancelled','rejected')").fetchone():
            _fail("Demande Cloud non terminale.")


def _crm_check(current, saved):
    # Même garde native, avec le garde strict du socle lorsque Cloud est absent.
    with closing(mc._open(current)) as live, closing(mc._open(saved)) as old:
        tables = {t for t in mc._tables(live) | mc._tables(old) if t.startswith("crm_")}
        if not tables:
            return
        from .business.restore_guard import check
        if mc._crm_state(live, tables) != mc._crm_state(old, tables):
            _fail("Preuves CRM divergentes.")
        # Le garde natif ouvre la base courante en mode ro/WAL. Isoler ces
        # lectures sur copies pour ne pas recréer de sidecars sur le profil.
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp)/"live.db", Path(tmp)/"saved.db"
            shutil.copy2(current, a)
            shutil.copy2(saved, b)
            check(a, b)


def _copy_cloud(source, dest, common):
    bridge, _ = _native_cloud()
    _inventory(source)
    before = bridge._inventory(source, exclude=CLOUD_LOCKS)
    dest.mkdir()
    for relative in before:
        out = dest / relative
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source / relative, out)
    if bridge._inventory(dest) != before or bridge._inventory(source, exclude=CLOUD_LOCKS) != before:
        _fail("Stockage Cloud modifié pendant capture.")
    _cloud_check(dest, common)


def _copy_studio(cfg, source, dest):
    archive, Store, import_gate = _native_studio()
    _studio_check(source)
    # Capture complète des octets, plus archive métier native validée. Pas de
    # migration sur le profil vivant. Le garde import natif ne couvre pas
    # tous les writers : comparaison avant/après et arrêt propriétaire requis.
    before = _inventory(source)
    shutil.copytree(source, dest)
    if _inventory(dest) != before or _inventory(source) != before:
        _fail("Stockage Studio modifié pendant capture.")
    _studio_check(dest)
    from types import SimpleNamespace
    clone = Store(SimpleNamespace(data_dir=dest.parent, get=cfg.get))
    archive.export(clone, dest.parent / "studio-native.zip")
    _studio_archive_check(dest, dest.parent / "studio-native.zip")
    _studio_check(dest)


def _studio_archive_check(store_path, zip_path):
    archive, Store, _ = _native_studio()

    class ReadOnlyStore:
        assets = staticmethod(Store.assets)

        @contextmanager
        def transaction(self):
            with closing(mc._open(store_path/"projects.sqlite3")) as conn:
                conn.row_factory = sqlite3.Row
                yield conn

    with archive.read_archive(zip_path, "backup") as (z, manifest, assets):
        if archive.snapshot(ReadOnlyStore()) != manifest:
            _fail("Manifeste Studio et base divergents.")
        for asset in assets.values():
            rel = archive.asset_entry(asset)
            if _digest(store_path/rel) != asset["sha256"]:
                _fail("Média Studio divergent.")
            h = hashlib.sha256()
            with z.open(rel) as stream:
                for chunk in iter(lambda: stream.read(1024*1024), b""):
                    h.update(chunk)
            if h.hexdigest() != asset["sha256"]:
                _fail("Archive média Studio divergente.")


@contextmanager
def _freeze_sqlite(path):
    # Le verrou de base natif bloque aussi les writers non coopératifs qui
    # utilisent SQLite normalement. Pas de mode WAL forcé ni de migration.
    mc._regular(path)
    with closing(mc._open(path)) as probe:
        if probe.execute("PRAGMA journal_mode").fetchone()[0] != "delete":
            _fail("Mode SQLite natif hors contrat de capture.")
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=rw", uri=True, timeout=0, isolation_level=None)) as conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            yield
        finally:
            conn.rollback()


@contextmanager
def _freeze(cfg, stores):
    root = Path(cfg.data_dir)
    with ExitStack() as stack:
        if "studio-arrangement" in stores:
            source = root/"studio-arrangement"
            _inventory(source)
            _studio_check(source)
            _, Store, gate = _native_studio()
            stack.enter_context(gate(Store(cfg)))
            stack.enter_context(_freeze_sqlite(source/"projects.sqlite3"))
            if mc._exists(source/"exports.sqlite3"):
                from .studio.render.jobs import Queue
                stack.enter_context(Queue(Store(cfg)).worker_gate())
                stack.enter_context(_freeze_sqlite(source/"exports.sqlite3"))
        if "automation.db" in stores:
            stack.enter_context(_freeze_sqlite(root/"automation.db"))
        if "multimedia" in stores:
            _inventory(root/"multimedia")
            _, lock = _native_cloud()
            stack.enter_context(lock(root/"multimedia"/"jobs.sqlite3.operation.lock"))
        yield


def capture(cfg, name):
    """Capture explicite, sans écrasement. Retourne le chemin et son empreinte."""
    name = _name(name)
    with _offline(cfg) as common:
        root = _root(cfg)
        destination = root / name
        if mc._exists(destination):
            _fail("Bundle déjà présent.")
        stage = root / (".capture-" + uuid.uuid4().hex)
        stage.mkdir(mode=0o700)
        stores = [k for k in TARGETS if mc._exists(Path(cfg.data_dir)/k)]
        if not stores:
            _fail("Aucun store natif présent.")
        coverage = set(stores)
        if "multimedia" in stores:
            coverage.update(("creative-finance.bound", "creative-snapshots"))
        require_covered(cfg, covered=coverage)
        before = _common_hash(common)
        with _freeze(cfg, stores):
            return _capture_locked(cfg, common, stage, destination, stores, coverage, before)


def _capture_locked(cfg, common, stage, destination, stores, coverage, before):
    root = destination.parent
    for key in stores:
        source = Path(cfg.data_dir) / key
        if key == "studio-arrangement":
            _copy_studio(cfg, source, stage / key)
        elif key == "automation.db":
            _automation_check(source)
            digest = _digest(source)
            shutil.copy2(source, stage / key)
            if _digest(source) != digest or _digest(stage/key) != digest:
                _fail("Automation modifiée pendant capture.")
            _automation_check(stage/key)
        else:
            _copy_cloud(source, stage/key, common)
    backup._make_backup(cfg, type("ReadOnly", (), {"conn": common})(), "common",
                        offline=True, native_coverage=coverage, native_destination=stage/"common")
    with closing(mc._open(stage/"common"/"studio.db")) as saved:
        if _common_hash(saved) != before or _common_hash(common) != before:
            _fail("Base commune divergente.")
    _crm_check(Path(cfg.db_path), stage/"common"/"studio.db")
    manifest = {"version":1,"stores":stores,"common":before,"files":_inventory(stage)}
    _atomic_json(stage/"manifest.json", manifest)
    digest = _digest(stage/"manifest.json")
    _verify(cfg, stage, digest)
    if mc._exists(destination):
        _fail("Bundle déjà présent.")
    _flush_tree(stage)
    os.rename(stage, destination)
    _sync(root)
    return destination, digest


def _verify(cfg, root, expected_digest):
    if not isinstance(expected_digest, str) or not HEX.fullmatch(expected_digest):
        _fail("Empreinte indépendante du manifeste requise.")
    mc._regular(root, directory=True)
    path = root / "manifest.json"
    if mc._regular(path).st_size > 16*1024*1024 or _digest(path) != expected_digest:
        _fail("Empreinte du bundle divergente.")
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if (set(manifest) != {"version","stores","common","files"} or type(manifest["version"]) is not int or manifest["version"] != 1
            or not isinstance(manifest["stores"], list) or not manifest["stores"]
            or manifest["stores"] != [k for k in TARGETS if k in manifest["stores"]]):
        _fail("Contrat de bundle incompatible.")
    inv = _inventory(root)
    inv.pop("manifest.json")
    if inv != manifest["files"] or backup.verify_dir(root/"common"):
        _fail("Bundle ou archive commune incohérent.")
    for rel in inv:
        if rel == "studio-native.zip" and "studio-arrangement" in manifest["stores"]:
            continue
        if not (rel.startswith("common/") or any(rel == k or rel.startswith(k+"/") for k in manifest["stores"])):
            _fail("Entrée de bundle inconnue.")
    with closing(mc._open(root/"common"/"studio.db")) as saved:
        if _common_hash(saved) != manifest["common"]:
            _fail("Preuve commune divergente.")
        for key in manifest["stores"]:
            target = root / key
            if key == "studio-arrangement":
                _studio_check(target)
                _studio_archive_check(target, root/"studio-native.zip")
            elif key == "automation.db":
                _automation_check(target)
            else:
                _cloud_check(target, saved)
    return manifest


def verify(cfg, name, expected_digest):
    return _verify(cfg, _root(cfg)/_name(name), expected_digest)


def restore_missing(cfg, name, expected_digest, *, confirmed=False):
    """Réintégration des stores manquants seulement. Aucun échange de studio.db."""
    if confirmed is not True:
        _fail("Confirmation propriétaire requise.")
    with _offline(cfg) as common:
        root = _root(cfg)/_name(name)
        manifest = _verify(cfg, root, expected_digest)
        if _common_hash(common) != manifest["common"]:
            _fail("Historique commun divergent : restauration refusée.")
        _crm_check(Path(cfg.db_path), root/"common"/"studio.db")
        data = Path(cfg.data_dir)
        stores = manifest["stores"]
        if any(mc._exists(data/k) for k in stores):
            _fail("Store existant : aucun écrasement autorisé.")
        keep = data/"archives"/("avant-restauration-native-"+uuid.uuid4().hex)
        keep.mkdir(parents=True, exist_ok=False)
        for key in stores:
            source, stage = root/key, keep/(key+".restauration")
            if source.is_dir():
                shutil.copytree(source, stage)
                if _inventory(stage) != _inventory(source):
                    _fail("Copie de restauration divergente.")
            else:
                shutil.copy2(source, stage)
                if _digest(stage) != _digest(source):
                    _fail("Copie SQLite divergente.")
        _verify(cfg, root, expected_digest)
        _flush_tree(keep)
        marker = journal_path(cfg.db_path)
        state = {"version":2,"archive":keep.name,"stores":stores,"present":{key:False for key in stores}}
        _atomic_json(marker, state)
        try:
            for key in stores:
                if mc._exists(data/key):
                    _fail("Store réapparu durant la restauration.")
                os.rename(keep/(key+".restauration"), data/key)
                _sync(data)
            marker.unlink()
            _sync(marker.parent)
        except Exception:
            rollback_missing(cfg, state, marker)
            raise
        return stores


def rollback_missing(cfg, state, marker):
    """Journal P0 v2 : retour à l'absence des stores, copies conservées."""
    backup._require_no_sqlite_sidecars(Path(cfg.db_path))
    name = state.get("archive","")
    stores = state.get("stores")
    if (not re.fullmatch(r"avant-restauration-native-[0-9a-f]{32}",name) or
            not isinstance(stores,list) or not stores or stores != [k for k in TARGETS if k in stores]
            or state.get("present") != {key:False for key in stores}):
        _fail("Journal natif incompatible.")
    data = Path(cfg.data_dir)
    keep = data/"archives"/name
    mc._regular(keep, directory=True)
    for key in stores:
        live, stage, displaced = data/key, keep/(key+".restauration"), keep/(key+".restauration-interrompue")
        if sum(mc._exists(p) for p in (live,stage,displaced)) != 1:
            _fail("Copies natives ambiguës : intervention propriétaire.")
        for path in (live,stage,displaced):
            if mc._exists(path):
                mc._regular(path,directory=key!="automation.db")
    for key in reversed(stores):
        live = data/key
        if mc._exists(live):
            os.rename(live, keep/(key+".restauration-interrompue"))
            _sync(data)
            _sync(keep)
    marker.unlink()
    _sync(marker.parent)
    return keep


def main(argv=None):
    import argparse
    from .config import load_config
    parser = argparse.ArgumentParser(description="Coordination native P2 hors ligne")
    parser.add_argument("action", choices=("capture","verify","restore-missing"))
    parser.add_argument("name")
    parser.add_argument("--expected-digest")
    parser.add_argument("--confirm", action="store_true")
    args = parser.parse_args(argv)
    try:
        cfg = load_config()
        if args.action == "capture":
            path, digest = capture(cfg,args.name)
            print("Bundle vérifié :",path,"SHA-256 manifeste :",digest)
        elif args.action == "verify":
            verify(cfg,args.name,args.expected_digest)
            print("Bundle vérifié.")
        else:
            restore_missing(cfg,args.name,args.expected_digest,confirmed=args.confirm)
            print("Stores manquants restitués, base commune inchangée.")
    except (ValueError,RuntimeError,ImportError,OSError,sqlite3.Error):
        parser.exit(1,"Coordination refusée : vérifier les modules installés, les verrous et les preuves indépendantes.\n")


if __name__ == "__main__":
    main()
