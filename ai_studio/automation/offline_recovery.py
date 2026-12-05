"""V10 offline preflight and isolated archive rehearsal.

No production restoration, enrollment, shared ledger or HTTP file access.
The trusted host must hold P0 exclusive access AND stop all native writers
before calling inspect_offline. The fixture harness owns its temporary root.
"""
import io
import hashlib
import os
import sqlite3
import stat
import tempfile
import zipfile
from contextlib import closing, contextmanager
from pathlib import Path
from .validation import canonical, parse, fields, require, validate, integer
from .design import Design, sha, is_digest
from .workflows import Repository
from .directory import Directory, load_directory
from .scheduler import Scheduler
from .governance import MockGovernance
from .engine import Engine
from .simulation import validate_output
from .business_exchange import BusinessExchange
from .library import Library, parameters
from .connectors import Connectors
from .supervision_schema import event_revision

SCHEMA=10
MAX_DB=32*1024*1024
MAX_ARCHIVE=MAX_DB+16384

class OfflineRefusal(ValueError):
    pass

def check(ok,message):
    if not ok:
        raise OfflineRefusal(message)

def _ordinary(path):
    st=path.lstat()
    check(stat.S_ISREG(st.st_mode) and not getattr(st,"st_file_attributes",0)&0x400
          and st.st_nlink==1 and 0<st.st_size<=MAX_DB,"invalid offline database file")
    for parent in path.parents:
        info=parent.lstat()
        check(stat.S_ISDIR(info.st_mode) and not getattr(info,"st_file_attributes",0)&0x400,
              "nonordinary offline directory")
    for suffix in ("-wal","-shm","-journal"):
        aux=Path(str(path)+suffix)
        check(not aux.exists() and not aux.is_symlink(),"SQLite sidecar: offline access refused")

@contextmanager
def _readonly(path):
    path=Path(os.path.abspath(path))
    _ordinary(path)
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro&immutable=1",uri=True)) as db:
        db.row_factory=sqlite3.Row
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        yield db

def _schema(db):
    return tuple(tuple(r) for r in db.execute(
        "SELECT type,name,tbl_name,sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY type,name"))

def readiness(db):
    """Only non-sensitive diagnostics. Never confers permission to restore."""
    return {"schema_version":db.execute("PRAGMA user_version").fetchone()[0],
            "active_runs":db.execute("SELECT COUNT(*) FROM automation_runs WHERE state IN ('queued','running','paused')").fetchone()[0],
            "ready_schedules":db.execute("SELECT COUNT(*) FROM automation_schedules WHERE state='ready'").fetchone()[0],
            "non_disabled_schedules":db.execute("SELECT COUNT(*) FROM automation_schedules WHERE state!='disabled'").fetchone()[0],
            "unresolved_mock_operations":db.execute("SELECT COUNT(*) FROM automation_mock_operations WHERE state NOT IN ('settled','released','denied')").fetchone()[0],
            "pending_designs":db.execute("""SELECT COUNT(DISTINCT p.series_id) FROM automation_design_proposals p
                WHERE NOT EXISTS(SELECT 1 FROM automation_design_decisions d WHERE d.series_id=p.series_id)""").fetchone()[0],
            "authorization":False,"global_restore_allowed":False,"real_cost_microusd":0,
            "integration":"native_host_adapter_required"}

def _audit(db,reference,*,native=False):
    with _readonly(reference) as blank:
        check(db.execute("PRAGMA user_version").fetchone()[0]==SCHEMA and _schema(db)==_schema(blank),
              "unexpected V10 schema")
    check([tuple(r) for r in db.execute("PRAGMA integrity_check")]==[("ok",)],"SQLite integrity failure")
    check(db.execute("PRAGMA foreign_key_check").fetchone() is None,"foreign key integrity failure")
    state=readiness(db)
    check(not any(state[k] for k in ("active_runs","ready_schedules","unresolved_mock_operations","pending_designs")),
          "nonterminal or pending fixture state")
    if native:
        # Hôte (05/12/2026) : une planification en pause ne se réveille que par une reprise explicite du
        # propriétaire (aucun planificateur automatique dans l'hôte) ; seules les planifications prêtes,
        # déjà refusées ci-dessus, bloquent la coordination.
        check(db.execute("SELECT COUNT(*) FROM automation_schedules WHERE state NOT IN ('disabled','paused')").fetchone()[0]==0,
              "native coordination requires paused or disabled schedules")
    repo=Repository(reference)
    for row in db.execute("SELECT id FROM automation_workflows"):
        repo._head(db,row["id"])
    for row in db.execute("SELECT workflow_id,version FROM automation_versions"):
        repo._revision(db,row["workflow_id"],row["version"])
    for row in db.execute("SELECT * FROM automation_runs"):
        rev=repo._revision(db,row["workflow_id"],row["version"])
        check(row["mode"]=="simulation" and row["version_digest"]==rev["digest"],"run version mismatch")
        order,_=validate(rev["document"])
        nodes={n["id"]:n for n in rev["document"]["nodes"]}
        steps=Engine._steps(db,row["id"])
        check(tuple(s["node_id"] for s in steps)==order and
              [s["ordinal"] for s in steps]==list(range(len(order))),"run plan mismatch")
        event_revision(db,row["id"])
        last=db.execute("""SELECT state FROM automation_run_events WHERE run_id=?
            AND node_id IS NULL ORDER BY seq DESC LIMIT 1""",(row["id"],)).fetchone()
        check(last is not None and last["state"]==row["state"],"run journal mismatch")
        for step in steps:
            check(step["state"]!="pending","pending step in terminal run")
            last=db.execute("""SELECT state,reason FROM automation_run_events WHERE run_id=?
                AND node_id=? ORDER BY seq DESC LIMIT 1""",(row["id"],step["node_id"])).fetchone()
            check(last is not None and tuple(last)==(step["state"],step["reason"]),"step journal mismatch")
            if step["state"]=="succeeded":
                output=parse(step["output"])
                validate_output(nodes[step["node_id"]],output)
                check(canonical(output)==step["output"],"step output mismatch")
    mock=MockGovernance(reference,actor="owner",role="owner")
    if db.execute("SELECT 1 FROM automation_mock_policy").fetchone():
        mock._policy(db)
    for row in db.execute("SELECT * FROM automation_mock_operations"):
        mock._read(db,row["id"],row["digest"])
        last=db.execute("SELECT state FROM automation_mock_events WHERE operation_id=? ORDER BY seq DESC LIMIT 1",(row["id"],)).fetchone()
        check(last is not None and last["state"]==row["state"],"mock history mismatch")
    scheduler=Scheduler(reference)
    for row in db.execute("SELECT * FROM automation_schedules"):
        scheduler._definition(db,row)
    load_directory(db)
    for row in db.execute("SELECT revision FROM automation_directory_versions"):
        load_directory(db,row["revision"])
    for row in db.execute("SELECT * FROM automation_directory_reviews"):
        Directory._receipt(row)
    exchange=BusinessExchange(reference)
    for row in db.execute("SELECT * FROM automation_business_exchanges"):
        exchange._receipt(db,row)
    design=Design(reference)
    for row in db.execute("SELECT * FROM automation_design_proposals"):
        design._read(db,row)
    library=Library(reference)
    for row in db.execute("SELECT template_id,revision FROM automation_template_versions"):
        library._get(db,row["template_id"],row["revision"])
    for row in db.execute("SELECT * FROM automation_template_instances"):
        request=parse(row["request"])
        fields(request,"mode request_key parameters preview_digest confirmed template_id revision")
        check(request["mode"]=="simulation" and request["confirmed"] is True and
              request["request_key"]==row["request_key"] and request["template_id"]==row["template_id"] and
              request["revision"]==row["revision"] and row["workflow_version"]==1 and
              canonical(request)==row["request"] and sha(row["request"])==row["digest"],"instance binding mismatch")
        parameters(request["parameters"])
        preview=library._preview(db,row["template_id"],row["revision"],request["parameters"])
        check(preview["preview_digest"]==request["preview_digest"] and
              repo._revision(db,row["workflow_id"],1)["document"]==preview["document"],"instance content mismatch")
    connector=Connectors(reference)
    for row in db.execute("SELECT * FROM automation_connector_receipts"):
        connector._receipt(db,row)
    return dict(state,preflight="offline_integrity_checked",
                workflows=db.execute("SELECT COUNT(*) FROM automation_workflows").fetchone()[0],
                connector_receipts=db.execute("SELECT COUNT(*) FROM automation_connector_receipts").fetchone()[0])

def inspect_offline(path,*,native=False):
    """Read-only preflight on an existing, stopped V10 store; host lock is a precondition.

    No native service opens the source. Its schema and semantic checks are
    compared using an independently initialized temporary reference database.
    This is not a proof of P0 coordination or a production restore grant.
    """
    try:
        with tempfile.TemporaryDirectory(prefix="automation-reference-") as tmp:
            reference=Path(tmp)/"automation.db"
            Repository(reference)
            with _readonly(path) as db:
                if native:
                    with Path(path).open('rb') as stream:
                        header=stream.read(100)
                    check(header[:16]==b'SQLite format 3\x00' and header[18:20]==b'\x01\x01',
                          'native coordination requires rollback-journal SQLite')
                return _audit(db,reference,native=native)
    except OfflineRefusal:
        raise
    except (OSError,sqlite3.Error,ValueError,RuntimeError,LookupError,PermissionError,TypeError,KeyError,AttributeError) as exc:
        raise OfflineRefusal("offline integrity preflight refused") from exc

def _logical_digest(path):
    # Compare complete logical SQLite content, not mutable page header counters.
    digest=hashlib.sha256()
    with _readonly(path) as db:
        for line in db.iterdump():
            digest.update(line.encode("utf-8"))
            digest.update(b"\n")
    return digest.hexdigest()

def _manifest(raw):
    return {"format":"automation-fixture-v1","schema_version":SCHEMA,"mode":"simulation",
            "files":[{"name":"automation.db","size":len(raw),"sha256":sha(raw)}],
            "authorization":False,"global_restore_allowed":False}

def _pack(raw):
    check(0<len(raw)<=MAX_DB,"fixture archive size")
    buffer=io.BytesIO()
    with zipfile.ZipFile(buffer,"w",compression=zipfile.ZIP_STORED) as z:
        z.writestr("manifest.json",canonical(_manifest(raw)))
        z.writestr("automation.db",raw)
    return buffer.getvalue()

def _unpack(archive,expected_digest):
    check(type(archive) is bytes and 0<len(archive)<=MAX_ARCHIVE and is_digest(expected_digest)
          and sha(archive)==expected_digest,"independent archive digest required")
    try:
        with zipfile.ZipFile(io.BytesIO(archive)) as z:
            items=z.infolist()
            check(len(items)==2 and {i.filename for i in items}=={"manifest.json","automation.db"},
                  "unexpected or duplicate archive entries")
            for item in items:
                mode=(item.external_attr>>16)&0o170000
                maximum=8192 if item.filename=="manifest.json" else MAX_DB
                check(item.compress_type==zipfile.ZIP_STORED and not item.flag_bits&1 and
                      mode in (0,stat.S_IFREG) and 0<item.file_size<=maximum and
                      item.compress_size==item.file_size,"unsafe archive member")
            manifest=z.read("manifest.json")
            raw=z.read("automation.db")
            check(manifest==canonical(_manifest(raw)),"manifest mismatch")
            return raw
    except (zipfile.BadZipFile,OSError,RuntimeError,ValueError,NotImplementedError) as exc:
        raise OfflineRefusal("invalid fixture archive") from exc

class FixtureArchive:
    """Owns a new disposable profile; never accepts a real store or output path."""
    def __init__(self):
        self._tmp=tempfile.TemporaryDirectory(prefix="automation-recovery-fixture-")
        self.root=Path(self._tmp.name)
        self.path=self.root/"automation.db"
        Repository(self.path)

    def __enter__(self):
        return self

    def __exit__(self,*args):
        self._tmp.cleanup()

    def capture(self):
        # SQLite consistent backup under a writer reservation; no filesystem
        # copy of a live DB and no attempt to erase hot journals.
        _ordinary(self.path)
        with tempfile.TemporaryDirectory(dir=self.root) as tmp:
            snap=Path(tmp)/"automation.db"
            with closing(sqlite3.connect(str(self.path),timeout=1,isolation_level=None)) as gate:
                gate.execute("BEGIN IMMEDIATE")
                try:
                    with closing(sqlite3.connect(str(self.path))) as source,closing(sqlite3.connect(str(snap))) as target:
                        source.backup(target)
                finally:
                    gate.rollback()
            inspect_offline(snap)
            _ordinary(snap)
            archive=_pack(snap.read_bytes())
        return archive,sha(archive)

    def restore(self,archive,*,expected_digest,confirmed):
        if confirmed is not True:
            raise PermissionError("explicit fixture restoration confirmation required")
        raw=_unpack(archive,expected_digest)
        # The destination is exclusively created; never replace any existing
        # database. Publication is only inside this disposable profile.
        dest=self.root/"restored"
        dest.mkdir()
        staging=dest/"staged.sqlite3"
        with staging.open("xb") as out:
            out.write(raw)
            out.flush()
            os.fsync(out.fileno())
        inspect_offline(staging)
        if self.path.exists() or self.path.is_symlink():
            # A different surviving fixture history is never rolled back, even
            # into an isolated demonstration. Capture rechecks terminal state.
            latest,_=self.capture()
            with tempfile.TemporaryDirectory(dir=self.root) as tmp:
                current=Path(tmp)/"automation.db"
                current.write_bytes(_unpack(latest,sha(latest)))
                check(_logical_digest(current)==_logical_digest(staging),
                      "divergent surviving fixture history")
        else:
            for suffix in ("-wal","-shm","-journal"):
                aux=Path(str(self.path)+suffix)
                check(not aux.exists() and not aux.is_symlink(),"missing store with SQLite sidecar")
        final=dest/"automation.db"
        check(not final.exists(),"destination already exists")
        os.replace(staging,final)
        return final
