"""Coordinated offline archive. Never replace the live R05 ledger."""
from contextlib import closing, contextmanager
import hashlib
import inspect
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import stat
from types import SimpleNamespace
import uuid

from .contracts import Conflict, PaidDisabled
from .finance import FinanceQuote
from .contracts import Request
from .media import media_filename
from .catalog import is_image, IMAGE_SIZES, is_audio, is_transcript
from .transcript_fixture import inspect_transcript
from .wav_fixture import inspect_wav
from .png_fixture import inspect_png
from .recovery_guard import KEY,check_binding
from .locking import operation_lock
from .media import MAX_FILE, MAX_STORAGE, TOKEN

NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,62}\Z")
DB = "jobs.sqlite3"
LOCKS = {DB+".operation.lock", DB+".creative-render.lock", DB+".media.runway.lock"}
MANIFEST = "creative-manifest.json"
MAX_DB = 128 * 1024 * 1024


def _contract():
    try:
        from ai_studio import backup
        from ai_studio.process_lock import acquire, journal_path
        from ai_studio.local_ai import queue_gate
        if "offline" not in inspect.signature(backup._make_backup).parameters:
            raise ValueError()
        if not callable(backup.verify_dir):
            raise ValueError()
    except (ImportError, AttributeError, ValueError):
        raise PaidDisabled("r05_backup_contract_required") from None
    return backup,acquire,journal_path,queue_gate


def _regular(path, directory=False):
    st=path.lstat()
    if getattr(st,"st_file_attributes",0)&0x400 or not (stat.S_ISDIR(st.st_mode) if directory else stat.S_ISREG(st.st_mode)):
        raise Conflict("unsafe_backup_path")
    return st


def _hash(path):
    _regular(path)
    digest=hashlib.sha256()
    size=0
    with path.open("rb") as stream:
        for chunk in iter(lambda:stream.read(65536),b""):
            size+=len(chunk)
            digest.update(chunk)
    return {"size":size,"sha256":digest.hexdigest()}


def _inventory(root, *, exclude=()):
    _regular(root,True)
    result={}
    def walk(folder):
        for p in sorted(folder.iterdir()):
            rel=p.relative_to(root).as_posix()
            st=p.lstat()
            if stat.S_ISDIR(st.st_mode):
                _regular(p,True)
                walk(p)
            else:
                _regular(p)
                if rel not in exclude:
                    result[rel]=_hash(p)
    walk(root)
    return result


def _open(path, *, immutable=False):
    _regular(path)
    uri=path.resolve().as_uri()+"?mode=ro"+("&immutable=1" if immutable else "")
    return sqlite3.connect(uri,uri=True,timeout=5)


def _finance_state(conn, *, include_profile=True):
    # Compare complete R05 history, not a balance computed by this module.
    payload={}
    try:
        for table in ("budget_operations","budget_reservations","budget_search_reservations","costs"):
            rows=conn.execute("SELECT * FROM "+table).fetchall()
            payload[table]=sorted(json.dumps(list(row),ensure_ascii=True,separators=(",",":")) for row in rows)
        if include_profile:
            payload["profile"]=[list(row) for row in conn.execute("SELECT k,v FROM kv WHERE k=?",(KEY,))]
        payload["consent"]=[list(row) for row in conn.execute(
            "SELECT k,v FROM kv WHERE k GLOB 'creative:r05:*' ORDER BY k")]
        if conn.execute("SELECT 1 FROM budget_operations WHERE state IN ('active','uncertain') LIMIT 1").fetchone():
            raise Conflict("unresolved_finance_backup")
    except sqlite3.Error:
        raise PaidDisabled("r05_backup_contract_required") from None
    return hashlib.sha256(json.dumps(payload,ensure_ascii=True,sort_keys=True,separators=(",",":")).encode("ascii")).hexdigest()


def _validate_cloud(root,common):
    inv=_inventory(root)
    if DB not in inv or inv[DB]["size"]>MAX_DB:
        raise Conflict("invalid_cloud_database")
    media={}
    for name,info in inv.items():
        if name==DB:
            continue
        parts=name.split("/")
        if (len(parts)!=3 or parts[0]!=DB+".media" or not TOKEN.fullmatch(parts[1])
                or parts[2] not in ("result.mp4","transfer.part","fixture.mp4","result.png","fixture.png","result.wav","fixture.wav","result.json","fixture.json")
                or info["size"]>MAX_FILE):
            raise Conflict("invalid_cloud_backup_entry")
        media[name]=info
    if sum(x["size"] for x in media.values())>MAX_STORAGE:
        raise Conflict("cloud_backup_quota")
    with closing(_open(root/DB,immutable=True)) as db:
        db.row_factory=sqlite3.Row
        if db.execute("PRAGMA integrity_check").fetchone()[0]!="ok" or db.execute("PRAGMA foreign_key_check").fetchone():
            raise Conflict("cloud_backup_integrity")
        if db.execute("PRAGMA user_version").fetchone()[0]!=3:
            raise Conflict("cloud_backup_schema")
        if db.execute("SELECT 1 FROM jobs WHERE state IN ('submitting','accepted','running','uncertain')").fetchone() or db.execute(
                "SELECT 1 FROM media_attempts WHERE state='downloading'").fetchone():
            raise Conflict("unresolved_cloud_backup")
        for r in db.execute("SELECT m.token,m.sha256,m.size_bytes,j.request_json FROM media_attempts m JOIN jobs j ON j.id=m.job_id WHERE m.state='verified'"):
            request=Request(**json.loads(r["request_json"]))
            relative=DB+".media/"+r["token"]+"/"+media_filename(request)
            if not TOKEN.fullmatch(r["token"]) or media.get(relative)!={"sha256":r["sha256"],"size":r["size_bytes"]}:
                raise Conflict("cloud_backup_media_integrity")
            if is_image(request):
                try:
                    inspect_png((root/relative).read_bytes(),IMAGE_SIZES[request.ratio])
                except (ValueError,KeyError,OSError):
                    raise Conflict("cloud_backup_media_integrity") from None
            elif is_transcript(request):
                try:
                    inspect_transcript((root/relative).read_bytes(),request)
                except (ValueError,OSError):
                    raise Conflict("cloud_backup_media_integrity") from None
            elif is_audio(request):
                try:
                    inspect_wav((root/relative).read_bytes(),request.duration)
                except (ValueError,OSError):
                    raise Conflict("cloud_backup_media_integrity") from None
        for key,value in common.execute("SELECT k,v FROM kv WHERE k GLOB 'creative:r05:*'"):
            record=json.loads(value)
            q=FinanceQuote(**record["quote"])
            job=db.execute("SELECT request_hash FROM jobs WHERE id=?",(q.job_id,)).fetchone()
            if q.operation_key!=key or q.fingerprint!=record["fingerprint"] or job is None or job[0]!=q.request_hash:
                raise Conflict("cloud_backup_quote_integrity")
        for key, in common.execute("SELECT operation_key FROM budget_operations WHERE operation_key GLOB 'creative:r05:*'"):
            if common.execute("SELECT 1 FROM kv WHERE k=?",(key,)).fetchone() is None:
                raise Conflict("cloud_backup_receipt_integrity")
    from .source_authorization import validate_archived_authorizations
    validate_archived_authorizations(root, common)
    return inv


def _base(cfg):
    root=Path(cfg.data_dir)/"creative-snapshots"
    root.mkdir(mode=0o700,exist_ok=True)
    _regular(root,True)
    return root


def _name(name):
    if type(name) is not str or not NAME.fullmatch(name):
        raise Conflict("invalid_backup_name")
    return name


@contextmanager
def _offline(cfg):
    backup,acquire,journal_path,queue_gate=_contract()
    from ai_studio.process_lock import MaintenanceBusy
    try:
        with acquire(cfg.db_path,exclusive=True):
            if journal_path(cfg.db_path).exists():
                raise Conflict("maintenance_recovery_required")
            with queue_gate(cfg,exclusive=True):
                yield backup
    except MaintenanceBusy:
        raise Conflict("common_maintenance_busy") from None


def _verify(root,backup):
    try:
        _regular(root,True)
        _regular(root/MANIFEST)
        manifest=json.loads((root/MANIFEST).read_text(encoding="utf-8"))
        if set(manifest)!={"version","files","finance"} or type(manifest["version"]) is not int or manifest["version"] not in (1,2):
            raise Conflict("cloud_backup_manifest")
        if _inventory(root,exclude=(MANIFEST,))!=manifest["files"]:
            raise Conflict("cloud_backup_manifest")
        if backup.verify_dir(root/"common"):
            raise Conflict("common_backup_integrity")
        with closing(_open(root/"common"/"studio.db",immutable=True)) as common:
            if _finance_state(common,include_profile=manifest["version"]==2)!=manifest["finance"]:
                raise Conflict("cloud_backup_finance_integrity")
            _validate_cloud(root/"multimedia",common)
        return manifest
    except (OSError,ValueError,TypeError,KeyError,sqlite3.Error):
        raise Conflict("cloud_backup_invalid") from None


def capture(cfg,name):
    """Complete common backup plus cloud DB/media under common exclusive gate."""
    name=_name(name)
    with _offline(cfg) as backup:
        root=_base(cfg)
        dest=root/name
        if dest.exists() or dest.is_symlink():
            raise Conflict("backup_already_exists")
        live=Path(cfg.data_dir)/"multimedia"
        _regular(live,True)
        with operation_lock(live/(DB+".operation.lock")), closing(_open(Path(cfg.db_path))) as common:
            check_binding(cfg,common,allow_unbound=True)
            finance=_finance_state(common)
            before=_inventory(live,exclude=LOCKS)
            if DB not in before or any(p in before for p in (DB+"-wal",DB+"-shm",DB+"-journal")):
                raise Conflict("cloud_backup_sidecars")
            stage=root/(".capture-"+uuid.uuid4().hex)
            stage.mkdir(mode=0o700)
            # Exact common offline capture implementation, redirected ONLY to new staging.
            # Common source paths remain the actual profile; retention sees only the stage.
            proxy=SimpleNamespace(db_path=stage/"studio.db",data_dir=cfg.data_dir,
                                  workspace=cfg.workspace,root=cfg.root,get=cfg.get)
            produced=backup._make_backup(proxy,SimpleNamespace(conn=common),"common",offline=True)
            os.rename(produced,stage/"common")
            (stage/"sauvegardes").rmdir()
            target=stage/"multimedia"
            target.mkdir(mode=0o700)
            for relative in before:
                source=live/relative
                out=target/relative
                out.parent.mkdir(parents=True,exist_ok=True)
                shutil.copy2(source,out)
            if _inventory(target)!=before or _inventory(live,exclude=LOCKS)!=before or _finance_state(common)!=finance:
                raise Conflict("cloud_backup_changed")
            _validate_cloud(target,common)
            manifest={"version":2,"finance":finance,"files":_inventory(stage)}
            with (stage/MANIFEST).open("x",encoding="utf-8") as stream:
                json.dump(manifest,stream,sort_keys=True)
                stream.flush()
                os.fsync(stream.fileno())
            _verify(stage,backup)
            if dest.exists() or dest.is_symlink():
                raise Conflict("backup_already_exists")
            if _inventory(live,exclude=LOCKS)!=before or _finance_state(common)!=finance:
                raise Conflict("cloud_backup_changed")
            os.rename(stage,dest)
            return dest


def verify(cfg,name):
    backup,*_=_contract()
    return _verify(_base(cfg)/_name(name),backup)


def restore_missing_media(cfg,name):
    """Only restore missing cloud storage; never replace any common financial data."""
    name=_name(name)
    with _offline(cfg) as backup:
        root=_base(cfg)/name
        manifest=_verify(root,backup)
        if manifest["version"]!=2:
            raise Conflict("creative_legacy_archive_inspection_only")
        live=Path(cfg.data_dir)/"multimedia"
        if live.exists() or live.is_symlink():
            raise Conflict("cloud_restore_existing_storage")
        with closing(_open(Path(cfg.db_path))) as common:
            check_binding(cfg,common,allow_unbound=True)
            if _finance_state(common)!=manifest["finance"]:
                raise Conflict("cloud_restore_financial_history_changed")
            stage=Path(cfg.data_dir)/(".creative-restore-"+uuid.uuid4().hex)
            shutil.copytree(root/"multimedia",stage)
            if _inventory(stage)!=_inventory(root/"multimedia"):
                raise Conflict("cloud_restore_integrity")
            _validate_cloud(stage,common)
            if live.exists() or live.is_symlink() or _finance_state(common)!=manifest["finance"]:
                raise Conflict("cloud_restore_changed")
            os.rename(stage,live)
        # Match Repository.path's canonical representation (including NTFS 8.3 aliases).
        return live.resolve(strict=True)


def main(argv=None):
    """Explicit local owner maintenance command; no HTTP access or automatic restore."""
    import argparse
    from ai_studio.config import load_config
    parser=argparse.ArgumentParser(description="Sauvegarde Creative coordonnée (moteur et serveur arrêtés)")
    parser.add_argument("action",choices=("capture","verify","restore-missing-media"))
    parser.add_argument("name")
    parser.add_argument("--confirm",action="store_true",help="Confirmer la restauration du stockage manquant")
    args=parser.parse_args(argv)
    if args.action=="restore-missing-media" and not args.confirm:
        parser.error("--confirm requis ; vérifier la sauvegarde et l'état financier")
    cfg=load_config()
    try:
        if args.action=="capture":
            capture(cfg,args.name)
        elif args.action=="verify":
            verify(cfg,args.name)
        else:
            restore_missing_media(cfg,args.name)
    except Exception:
        parser.exit(1,"Opération refusée : vérifier le contrat R05, l'arrêt des accès et les données.\n")
    print("Opération Creative terminée et vérifiée.")
    return 0


if __name__=="__main__":
    raise SystemExit(main())
