"""Versioned SQLite job queue. Each mutation uses BEGIN IMMEDIATE and state CAS."""
from contextlib import contextmanager
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import sqlite3
import time
import uuid

from .catalog import SAFE_ID, VERSION, IMAGE_VERSION, AUDIO_VERSION, TRANSCRIPT_VERSION, is_image, is_audio, is_transcript, is_local_fixture, estimate_local
from .contracts import Conflict, InvalidRequest, Request, State
from .locking import operation_lock

_SCHEMA = (
    """CREATE TABLE jobs (
        id TEXT PRIMARY KEY, request_key TEXT NOT NULL UNIQUE,
        request_json TEXT NOT NULL, request_hash TEXT NOT NULL,
        catalog_version TEXT NOT NULL, upper_microusd INTEGER NOT NULL CHECK(upper_microusd=0),
        state TEXT NOT NULL, approval_id TEXT UNIQUE,
        remote_id TEXT UNIQUE, claim_token TEXT, polls INTEGER NOT NULL DEFAULT 0,
        error_code TEXT, created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL,
        revision INTEGER NOT NULL DEFAULT 0
    )""",
    """CREATE TABLE events (
        seq INTEGER PRIMARY KEY, job_id TEXT NOT NULL REFERENCES jobs(id),
        state TEXT NOT NULL, code TEXT, at INTEGER NOT NULL
    )""",
    "CREATE INDEX jobs_state ON jobs(state, created_at, id)",
)


_MEDIA_SCHEMA = (
    """CREATE TABLE media_attempts (
        job_id TEXT NOT NULL REFERENCES jobs(id), attempt INTEGER NOT NULL,
        token TEXT NOT NULL UNIQUE, state TEXT NOT NULL, error_code TEXT,
        sha256 TEXT, size_bytes INTEGER, width INTEGER, height INTEGER, duration_ms INTEGER,
        created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL,
        PRIMARY KEY(job_id, attempt)
    )""",
)


_RUNWAY_SCHEMA = """CREATE TABLE runway_simulations (
    job_id TEXT PRIMARY KEY REFERENCES jobs(id), price_version TEXT NOT NULL,
    estimated_microusd INTEGER NOT NULL CHECK(estimated_microusd>0),
    last_poll_ms INTEGER, progress REAL,
    cancel_started INTEGER NOT NULL DEFAULT 0 CHECK(cancel_started IN (0,1)),
    cancel_acknowledged INTEGER CHECK(cancel_acknowledged IN (0,1))
)"""


def _now():
    return time.time_ns() // 1_000_000


def _identifier(value):
    if type(value) is not str or not SAFE_ID.fullmatch(value):
        raise InvalidRequest("invalid_identifier")


class Repository:
    def __init__(self, path: Path):
        self.path = Path(path).resolve()
        # Caller selects a private data directory; never accept paths over HTTP.
        # Keep the maintenance gate across initialization, including the
        # absence check. Only this constructor may initialize an empty store.
        with self._maintenance(), self._transaction_locked(initialize=True) as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                for sql in _SCHEMA:
                    db.execute(sql)
                version = 1
            if version == 1:
                for sql in _MEDIA_SCHEMA:
                    db.execute(sql)
                version = 2
            if version == 2:
                db.execute(_RUNWAY_SCHEMA)
                db.execute("PRAGMA user_version=3")
            elif version != 3:
                raise Conflict("unsupported_schema")

    @staticmethod
    def _exists(path):
        return path.exists() or path.is_symlink()

    def _canonical(self):
        return self.path.name == "jobs.sqlite3" and self.path.parent.name == "multimedia"

    def _require_existing(self):
        if not self.path.is_file():
            raise Conflict("cloud_storage_recovery_required")

    def _allow_initialization(self):
        """Refuse to replace a lost store or consume its remaining evidence."""
        path = self.path
        evidence = ("-journal", "-wal", "-shm", ".media", ".operation.lock",
                    ".creative-render.lock", ".media.runway.lock")
        if any(self._exists(path.with_name(path.name + suffix)) for suffix in evidence):
            raise Conflict("cloud_storage_recovery_required")
        if not self._canonical():
            return
        profile = path.parent.parent
        # A previous binding or a Cloud-only archive cannot authorize a fresh
        # jobs database. Neither receipts nor archive files are opened here.
        if any(self._exists(profile / name) for name in
               ("creative-finance.bound", "creative-snapshots")):
            raise Conflict("cloud_storage_recovery_required")
        # The marker can be missing while the common KV still contains
        # financial or source evidence. Reuse the read-only recovery guard;
        # never construct a common DB or treat an unreadable DB as empty.
        from .recovery_guard import _contains_creative
        try:
            if _contains_creative(profile / "studio.db"):
                raise Conflict("cloud_storage_recovery_required")
        except (Conflict, OSError):
            raise Conflict("cloud_storage_recovery_required") from None
        # A native P2 bundle may contain only Studio or Automation. Do not
        # block genuine first use of Cloud in such a profile.
        bundles = profile / "coordination-snapshots"
        if self._exists(bundles):
            try:
                if bundles.is_symlink() or not bundles.is_dir():
                    raise Conflict("cloud_storage_recovery_required")
                for bundle in bundles.iterdir():
                    if bundle.is_symlink() or self._exists(bundle / "multimedia"):
                        raise Conflict("cloud_storage_recovery_required")
            except OSError:
                raise Conflict("cloud_storage_recovery_required") from None

    @contextmanager
    def _maintenance(self):
        # The canonical production directory participates in common R05 maintenance.
        # The pre-socle branch still supports the existing simulation without that module.
        if not self._canonical():
            yield
            return
        try:
            from ai_studio.process_lock import acquire, MaintenanceBusy
        except ModuleNotFoundError as e:
            if e.name!="ai_studio.process_lock":
                raise
            yield
            return
        try:
            with acquire(self.path.parent.parent/"studio.db"):
                yield
        except MaintenanceBusy:
            raise Conflict("common_maintenance_busy") from None

    @contextmanager
    def operation_lock(self):
        with self._maintenance():
            self._require_existing()
            with operation_lock(self.path.with_name(self.path.name + ".operation.lock")):
                yield

    @contextmanager
    def _transaction(self):
        with self._maintenance():
            with self._transaction_locked() as db:
                yield db

    @contextmanager
    def _transaction_locked(self, *, initialize=False):
        if initialize and not self._exists(self.path):
            self._allow_initialization()
            self.path.parent.mkdir(parents=True, exist_ok=True)
            mode = "rwc"
        else:
            self._require_existing()
            mode = "rw"
        # Ordinary operations must never recreate a database after loss.
        db = sqlite3.connect(self.path.as_uri() + "?mode=" + mode, uri=True,
                             timeout=5, isolation_level=None)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA synchronous=FULL")
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    @staticmethod
    def _get(db, job_id):
        row = db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        if row is None:
            raise InvalidRequest("job_not_found")
        return dict(row)

    @staticmethod
    def _event(db, job_id, state, code=None):
        db.execute("INSERT INTO events(job_id,state,code,at) VALUES (?,?,?,?)",
                   (job_id, state.value, code, _now()))

    def get(self, job_id):
        with self._transaction() as db:
            return self._get(db, job_id)

    def history(self, job_id):
        with self._transaction() as db:
            self._get(db, job_id)
            return [dict(row) for row in db.execute(
                "SELECT state,code,at FROM events WHERE job_id=? ORDER BY seq", (job_id,))]

    def list_jobs(self):
        with self._transaction() as db:
            return [dict(row) for row in db.execute("SELECT * FROM jobs ORDER BY created_at,id")]

    def create(self, request_key, request: Request):
        _identifier(request_key)
        quote = estimate_local(request)
        if not is_local_fixture(request) or quote.upper_microusd != 0:
            raise InvalidRequest("demo_only")
        return self._create(request_key, request, quote.catalog_version)

    def create_runway_simulation(self, request_key, request: Request):
        """Explicit offline route; zero payable amount, separate indicative quote."""
        from .runway import estimate_runway
        _identifier(request_key)
        quote = estimate_runway(request)
        return self._create(request_key, request, quote.version, quote.microusd)

    def _create(self, request_key, request, version, estimate_microusd=None):
        payload = json.dumps(asdict(request), ensure_ascii=True, sort_keys=True, separators=(",", ":"))
        digest = hashlib.sha256(payload.encode("ascii")).hexdigest()
        with self._transaction() as db:
            old = db.execute("SELECT * FROM jobs WHERE request_key=?", (request_key,)).fetchone()
            if old is not None:
                if old["request_json"] != payload:
                    raise Conflict("request_key_reused")
                return dict(old)
            job_id = uuid.uuid4().hex
            now = _now()
            db.execute("""INSERT INTO jobs(id,request_key,request_json,request_hash,catalog_version,
                upper_microusd,state,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?)""",
                (job_id,request_key,payload,digest,version,0,State.DRAFT.value,now,now))
            if estimate_microusd is not None:
                db.execute("INSERT INTO runway_simulations(job_id,price_version,estimated_microusd) VALUES (?,?,?)",
                           (job_id,version,estimate_microusd))
            self._event(db, job_id, State.DRAFT)
            return self._get(db, job_id)

    def _move(self, db, row, state, *, code=None, approval_id=None, remote_id=None,
              claim_token=None, poll=False):
        db.execute("""UPDATE jobs SET state=?,error_code=?,approval_id=COALESCE(?,approval_id),
            remote_id=COALESCE(?,remote_id),claim_token=?,polls=polls+?,updated_at=?,revision=revision+1
            WHERE id=? AND revision=?""",
            (state.value,code,approval_id,remote_id,claim_token,int(poll),_now(),row["id"],row["revision"]))
        self._event(db,row["id"],state,code)
        return self._get(db,row["id"])

    def request_approval(self, job_id):
        with self._transaction() as db:
            row = self._get(db,job_id)
            if row["state"] == State.AWAITING_APPROVAL.value:
                return row
            if row["state"] != State.DRAFT.value:
                raise Conflict("invalid_transition")
            return self._move(db,row,State.AWAITING_APPROVAL)

    def approve_demo(self, job_id, expected_hash, approval_id):
        """Trusted local caller only. Not a real owner authentication boundary."""
        _identifier(approval_id)
        with self._transaction() as db:
            row = self._get(db,job_id)
            sim = db.execute("SELECT price_version FROM runway_simulations WHERE job_id=?", (job_id,)).fetchone()
            request = Request(**json.loads(row["request_json"]))
            version = TRANSCRIPT_VERSION if is_transcript(request) else AUDIO_VERSION if is_audio(request) else IMAGE_VERSION if is_image(request) else VERSION
            if sim:
                from .runway import PRICE_VERSION
                version = PRICE_VERSION
                if sim["price_version"] != version:
                    raise Conflict("stale_approval")
            if row["request_hash"] != expected_hash or row["catalog_version"] != version:
                raise Conflict("stale_approval")
            if row["approval_id"] == approval_id and row["state"] != State.AWAITING_APPROVAL.value:
                return row
            if row["state"] != State.AWAITING_APPROVAL.value:
                raise Conflict("invalid_transition")
            if db.execute("SELECT 1 FROM jobs WHERE approval_id=?", (approval_id,)).fetchone():
                raise Conflict("approval_reused")
            return self._move(db,row,State.READY,approval_id=approval_id)

    def claim(self, *, runway_only=False, job_id=None):
        if job_id is not None:
            _identifier(job_id)
        if type(runway_only) is not bool:
            raise InvalidRequest("invalid_worker_kind")
        with self._transaction() as db:
            # One outstanding demo generation, even across processes.
            busy = db.execute("SELECT 1 FROM jobs WHERE state IN (?,?,?,?) LIMIT 1",
                              ("submitting","accepted","running","uncertain")).fetchone()
            if busy:
                return None
            row = db.execute("""SELECT jobs.* FROM jobs LEFT JOIN runway_simulations s ON jobs.id=s.job_id
                WHERE jobs.state=? AND (s.job_id IS NOT NULL)=? AND (? IS NULL OR jobs.id=?)
                ORDER BY jobs.created_at,jobs.id LIMIT 1""",
                (State.READY.value,int(runway_only),job_id,job_id)).fetchone()
            if row is None:
                return None
            return self._move(db,row,State.SUBMITTING,claim_token=uuid.uuid4().hex)

    def finish_submission(self, job_id, token, state, *, remote_id=None, code=None):
        if state not in (State.ACCEPTED, State.FAILED, State.UNCERTAIN):
            raise Conflict("invalid_transition")
        if (state == State.ACCEPTED) != (remote_id is not None):
            raise Conflict("invalid_remote_id")
        if remote_id is not None:
            _identifier(remote_id)
        with self._transaction() as db:
            row = self._get(db,job_id)
            if row["state"] != State.SUBMITTING.value or not token or row["claim_token"] != token:
                raise Conflict("stale_claim")
            return self._move(db,row,state,code=code,remote_id=remote_id)

    def recover_submission(self, job_id, *, worker_stopped: bool):
        """Explicit recovery, mutually exclusive with the complete service submission."""
        if worker_stopped is not True:
            raise Conflict("stop_worker_first")
        with self.operation_lock(), self._transaction() as db:
            row = self._get(db,job_id)
            if row["state"] != State.SUBMITTING.value:
                raise Conflict("invalid_transition")
            return self._move(db,row,State.UNCERTAIN,code="interrupted_submission")

    def record_poll(self, job_id, expected_revision, state, code=None):
        if state not in (State.ACCEPTED,State.RUNNING,State.SUCCEEDED,State.FAILED,
                         State.CANCELLED,State.UNCERTAIN):
            raise Conflict("invalid_transition")
        with self._transaction() as db:
            row = self._get(db,job_id)
            if row["revision"] != expected_revision or row["state"] not in ("accepted","running"):
                raise Conflict("stale_poll")
            if row["state"] == "running" and state == State.ACCEPTED:
                raise Conflict("invalid_transition")
            return self._move(db,row,state,code=code,poll=True)

    def cancel_local(self, job_id):
        with self._transaction() as db:
            row = self._get(db,job_id)
            if row["state"] == State.CANCELLED.value:
                return row
            if row["state"] not in ("draft","awaiting_approval","ready"):
                raise Conflict("remote_cancellation_not_implemented")
            return self._move(db,row,State.CANCELLED)

    def resolve_demo_uncertain(self, job_id, *, confirmed: bool):
        """Explicit simulation-only resolution, never resubmits the old operation."""
        if confirmed is not True:
            raise Conflict("confirmation_required")
        with self.operation_lock(), self._transaction() as db:
            row = self._get(db,job_id)
            if row["state"] != State.UNCERTAIN.value:
                raise Conflict("invalid_transition")
            request = Request(**json.loads(row["request_json"]))
            sim = db.execute("SELECT 1 FROM runway_simulations WHERE job_id=?", (job_id,)).fetchone()
            if not is_local_fixture(request) and not (request.provider == "runway" and sim):
                raise Conflict("demo_only")
            return self._move(db,row,State.FAILED,code="runway_sim_reconciled" if sim else "demo_reconciled")

    def media_history(self, job_id):
        with self._transaction() as db:
            self._get(db, job_id)
            return [dict(row) for row in db.execute(
                "SELECT * FROM media_attempts WHERE job_id=? ORDER BY attempt", (job_id,))]

    def begin_media(self, job_id, *, runway_simulated=False):
        """Internal: caller must hold operation_lock throughout transfer."""
        with self._transaction() as db:
            row = self._get(db, job_id)
            request = Request(**json.loads(row["request_json"]))
            sim = db.execute("SELECT 1 FROM runway_simulations WHERE job_id=?", (job_id,)).fetchone()
            permitted = (is_local_fixture(request) and not sim and not runway_simulated
                         or request.provider == "runway" and sim and runway_simulated is True)
            if row["state"] != "succeeded" or not permitted:
                raise Conflict("media_not_available")
            old = db.execute("SELECT * FROM media_attempts WHERE job_id=? ORDER BY attempt DESC LIMIT 1",
                             (job_id,)).fetchone()
            if old and old["state"] == "verified":
                return dict(old)
            if old and old["state"] == "downloading":
                db.execute("UPDATE media_attempts SET state='failed',error_code='interrupted_download',updated_at=? WHERE token=?",
                           (_now(),old["token"]))
            attempt = old["attempt"] + 1 if old else 1
            if attempt > 3:
                # Do not roll back the preceding interruption record.
                return None
            token = uuid.uuid4().hex
            now = _now()
            db.execute("INSERT INTO media_attempts(job_id,attempt,token,state,created_at,updated_at) VALUES (?,?,?,'downloading',?,?)",
                       (job_id,attempt,token,now,now))
            return dict(db.execute("SELECT * FROM media_attempts WHERE token=?", (token,)).fetchone())

    def finish_media(self, token, *, metadata=None, code=None):
        with self._transaction() as db:
            if metadata is None:
                db.execute("UPDATE media_attempts SET state='failed',error_code=?,updated_at=? WHERE token=? AND state='downloading'",
                           (code,_now(),token))
            else:
                db.execute("""UPDATE media_attempts SET state='verified',sha256=?,size_bytes=?,width=?,height=?,
                    duration_ms=?,updated_at=? WHERE token=? AND state='downloading'""",
                    (metadata["sha256"],metadata["size_bytes"],metadata["width"],metadata["height"],
                     metadata["duration_ms"],_now(),token))
            if db.execute("SELECT changes()").fetchone()[0] != 1:
                raise Conflict("stale_media_attempt")
            return dict(db.execute("SELECT * FROM media_attempts WHERE token=?", (token,)).fetchone())

    @staticmethod
    def _simulation(db, job_id):
        row = db.execute("SELECT * FROM runway_simulations WHERE job_id=?", (job_id,)).fetchone()
        if row is None:
            raise Conflict("runway_simulation_required")
        return dict(row)

    def runway_simulation(self, job_id):
        with self._transaction() as db:
            return self._simulation(db, job_id)

    def _runway_cooldown(self, db, sim):
        now = _now()
        if sim["last_poll_ms"] is not None and now-sim["last_poll_ms"] < 5000:
            raise Conflict("poll_too_soon")
        db.execute("UPDATE runway_simulations SET last_poll_ms=? WHERE job_id=?",
                   (now,sim["job_id"]))

    def begin_runway_poll(self, job_id, *, result_refresh=False):
        """Internal: must hold operation_lock across this and the simulated GET."""
        with self._transaction() as db:
            row = self._get(db,job_id)
            sim = self._simulation(db,job_id)
            if sim["cancel_started"]:
                raise Conflict("cancellation_unreconciled")
            allowed = ("succeeded",) if result_refresh else ("accepted","running")
            if row["state"] not in allowed:
                raise Conflict("invalid_transition")
            self._runway_cooldown(db,sim)
            return row

    def record_runway_poll(self, job_id, expected_revision, task):
        with self._transaction() as db:
            row = self._get(db,job_id)
            self._simulation(db,job_id)
            if row["revision"] != expected_revision or row["state"] not in ("accepted","running"):
                raise Conflict("stale_poll")
            if task.remote_id != row["remote_id"] or task.state not in (
                    State.ACCEPTED,State.RUNNING,State.SUCCEEDED,State.FAILED,State.CANCELLED,State.UNCERTAIN):
                raise Conflict("invalid_remote_state")
            state,code = task.state,task.error_code
            if row["state"] == "running" and state == State.ACCEPTED:
                state,code = State.UNCERTAIN,"remote_state_regression"
            db.execute("UPDATE runway_simulations SET progress=? WHERE job_id=?",
                       (task.progress if state == State.RUNNING else None,job_id))
            return self._move(db,row,state,code=code,poll=True)

    def begin_runway_cancel(self, job_id):
        """Persist uncertain BEFORE DELETE; a crash cannot trigger another DELETE."""
        with self._transaction() as db:
            row = self._get(db,job_id)
            sim = self._simulation(db,job_id)
            if sim["cancel_started"] or row["state"] not in ("accepted","running"):
                raise Conflict("cancellation_not_allowed")
            self._runway_cooldown(db,sim)
            db.execute("UPDATE runway_simulations SET cancel_started=1 WHERE job_id=?", (job_id,))
            self._move(db,row,State.UNCERTAIN,code="cancellation_pending")
            return row

    def finish_runway_cancel(self, job_id, acknowledged):
        with self._transaction() as db:
            row = self._get(db,job_id)
            sim = self._simulation(db,job_id)
            if row["state"] != "uncertain" or not sim["cancel_started"] or sim["cancel_acknowledged"] is not None:
                raise Conflict("stale_cancellation")
            db.execute("UPDATE runway_simulations SET cancel_acknowledged=? WHERE job_id=?",
                       (int(acknowledged is True),job_id))
            return self._move(db,row,State.UNCERTAIN,code="cancellation_unreconciled")

    def list_recent(self, limit=50, offset=0):
        if type(limit) is not int or not 1<=limit<=50 or type(offset) is not int or not 0<=offset<=100000:
            raise InvalidRequest("invalid_pagination")
        with self._transaction() as db:
            return [dict(row) for row in db.execute(
                "SELECT * FROM jobs ORDER BY created_at DESC,id DESC LIMIT ? OFFSET ?",(limit,offset))]

    def cancel_active_demo(self, job_id):
        """Only local deterministic demo: no outstanding external work exists."""
        with self.operation_lock(), self._transaction() as db:
            row=self._get(db,job_id)
            if row["state"] not in ("accepted","running") or not is_local_fixture(Request(**json.loads(row["request_json"]))) :
                raise Conflict("invalid_transition")
            return self._move(db,row,State.CANCELLED,code="demo_cancelled")
