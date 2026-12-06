"""Versioned offline SQLite definitions; no execution or activation API."""
import hashlib
import sqlite3
import uuid
from contextlib import contextmanager, closing
from datetime import datetime, timezone
from pathlib import Path
from .execution_schema import migrate_execution
from .governance_schema import migrate_mock_governance
from .supervision_schema import migrate_supervision
from .scheduler_schema import migrate_scheduler
from .directory_schema import migrate_directory
from .exchange_schema import migrate_exchange
from .design_schema import migrate_design
from .library_schema import migrate_library
from .native_contract import access
from .validation import (canonical, parse, validate, require, identifier, integer, fields,
                         MAX_EXCHANGE_BYTES)

class Conflict(RuntimeError):
    pass

class NotFound(LookupError):
    pass

class ExchangeDisabled(PermissionError):
    pass

def now():
    return datetime.now(timezone.utc).isoformat()

WRITE_WAIT_SECONDS = 30

class Repository:
    def __init__(self, path, *, exchange_enabled=False):
        # Caller must supply a private, trusted filesystem path, never user input.
        self.path = Path(path)
        if type(exchange_enabled) is not bool:
            raise TypeError("exchange_enabled must be boolean")
        self._exchange = exchange_enabled
        with self._transaction() as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                existing = db.execute("SELECT name FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'").fetchall()
                if existing:
                    raise RuntimeError("not an empty automation database")
                db.execute("CREATE TABLE automation_workflows (id TEXT PRIMARY KEY, author TEXT NOT NULL, created_at TEXT NOT NULL, head INTEGER NOT NULL CHECK(head > 0))")
                db.execute("CREATE TABLE automation_versions (workflow_id TEXT NOT NULL REFERENCES automation_workflows(id), version INTEGER NOT NULL CHECK(version > 0), document BLOB NOT NULL, digest TEXT NOT NULL, author TEXT NOT NULL, created_at TEXT NOT NULL, PRIMARY KEY(workflow_id, version))")
                db.execute("CREATE TRIGGER automation_versions_no_update BEFORE UPDATE ON automation_versions BEGIN SELECT RAISE(ABORT, 'immutable version'); END")
                db.execute("CREATE TRIGGER automation_versions_no_delete BEFORE DELETE ON automation_versions BEGIN SELECT RAISE(ABORT, 'immutable version'); END")
                db.execute("PRAGMA user_version=1")
                version = 1
            if version == 1:
                # BEFORE INSERT catches REPLACE even when recursive_triggers is OFF.
                db.execute("""CREATE TRIGGER automation_versions_no_replace
                    BEFORE INSERT ON automation_versions
                    WHEN EXISTS(SELECT 1 FROM automation_versions
                                WHERE workflow_id=NEW.workflow_id AND version=NEW.version)
                    BEGIN SELECT RAISE(ABORT, 'immutable version'); END""")
                db.execute("PRAGMA user_version=2")
                version = 2
            if version == 2:
                migrate_execution(db)
                db.execute("PRAGMA user_version=3")
                version = 3
            if version == 3:
                migrate_mock_governance(db)
                db.execute("PRAGMA user_version=4")
                version = 4
            if version == 4:
                migrate_supervision(db)
                db.execute("PRAGMA user_version=5")
                version = 5
            if version == 5:
                migrate_scheduler(db)
                db.execute("PRAGMA user_version=6")
                version = 6
            if version == 6:
                migrate_directory(db)
                db.execute("PRAGMA user_version=7")
                version = 7
            if version == 7:
                migrate_exchange(db)
                db.execute("PRAGMA user_version=8")
                version = 8
            if version == 8:
                migrate_design(db)
                db.execute("PRAGMA user_version=9")
                version = 9
            if version == 9:
                migrate_library(db)
                db.execute("PRAGMA user_version=10")
            elif version != 10:
                raise RuntimeError("unsupported automation database schema")

    @contextmanager
    def _transaction(self):
        # Écritures concurrentes (plusieurs processus, fsync complet) : sous Windows, 5 s ne suffisaient
        # pas toujours en CI (« database is locked ») ; l'attente reste bornée.
        with access(self.path), closing(sqlite3.connect(str(self.path), timeout=WRITE_WAIT_SECONDS, isolation_level=None)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA synchronous=FULL")
            db.execute("BEGIN IMMEDIATE")
            try:
                yield db
                db.commit()
            except BaseException:
                db.rollback()
                raise

    @staticmethod
    def _prepare(doc):
        # Reject Python-only types before JSON can coerce tuples into lists.
        # Validate the persisted snapshot too; callers must not mutate inputs concurrently.
        validate(doc)
        raw = canonical(doc)
        clean = parse(raw)
        validate(clean)
        return raw, hashlib.sha256(raw).hexdigest()

    @staticmethod
    def _actor(author):
        require(identifier(author), "invalid author identifier")

    @staticmethod
    def _append(db, wid, revision, raw, digest, author, timestamp):
        db.execute("INSERT INTO automation_versions VALUES (?, ?, ?, ?, ?, ?)",
                   (wid, revision, raw, digest, author, timestamp))

    def _create(self, db, raw, digest, author):
        wid, timestamp = uuid.uuid4().hex, now()
        db.execute("INSERT INTO automation_workflows VALUES (?, ?, ?, 1)", (wid, author, timestamp))
        self._append(db, wid, 1, raw, digest, author, timestamp)
        return wid

    def create(self, document, *, author):
        self._actor(author)
        raw, digest = self._prepare(document)
        with self._transaction() as db:
            return self._create(db, raw, digest, author)

    @staticmethod
    def _head(db, wid):
        require(identifier(wid), "invalid workflow id")
        row = db.execute("SELECT * FROM automation_workflows WHERE id=?", (wid,)).fetchone()
        if row is None:
            raise NotFound(wid)
        revisions = db.execute("SELECT COUNT(*), MIN(version), MAX(version) FROM automation_versions WHERE workflow_id=?", (wid,)).fetchone()
        if (revisions[0], revisions[1], revisions[2]) != (row["head"], 1, row["head"]):
            raise RuntimeError("workflow history integrity failure")
        return row

    @staticmethod
    def _revision(db, wid, version):
        require(integer(version, 1, 2**63-1), "invalid revision")
        row = db.execute("SELECT * FROM automation_versions WHERE workflow_id=? AND version=?", (wid, version)).fetchone()
        if row is None:
            raise NotFound("revision")
        raw = row["document"]
        if type(raw) is not bytes or hashlib.sha256(raw).hexdigest() != row["digest"]:
            raise RuntimeError("version integrity failure")
        doc = parse(raw)
        _, permissions = validate(doc)
        if canonical(doc) != raw:
            raise RuntimeError("noncanonical stored version")
        return {"workflow_id": wid, "version": version, "document": doc,
                "digest": row["digest"], "author": row["author"], "created_at": row["created_at"],
                "status": "draft", "required_permissions": list(permissions)}

    def get(self, wid, version=None):
        with self._transaction() as db:
            head = self._head(db, wid)
            result = self._revision(db, wid, head["head"] if version is None else version)
            result["workflow_created_at"] = head["created_at"]
            result["workflow_author"] = head["author"]
            result["head"] = head["head"]
            return result

    def history(self, wid):
        with self._transaction() as db:
            self._head(db, wid)
            return [dict(row) for row in db.execute(
                "SELECT version,digest,author,created_at FROM automation_versions WHERE workflow_id=? ORDER BY version", (wid,))]

    def save(self, wid, document, *, expected_version, author):
        self._actor(author)
        require(integer(expected_version, 1, 2**63-2), "invalid expected version")
        raw, digest = self._prepare(document)
        with self._transaction() as db:
            return self._save_tx(db, wid, raw, digest, expected_version, author)

    def _save_tx(self, db, wid, raw, digest, expected_version, author):
        """Shared CAS write; caller holds the repository transaction and validated bytes."""
        head = self._head(db, wid)
        if head["head"] != expected_version:
            raise Conflict("stale revision")
        self._revision(db, wid, expected_version)
        revision = expected_version + 1
        result = db.execute("UPDATE automation_workflows SET head=? WHERE id=? AND head=?", (revision, wid, expected_version))
        if result.rowcount != 1:
            raise Conflict("stale revision")
        self._append(db, wid, revision, raw, digest, author, now())
        return revision

    def duplicate(self, wid, *, expected_version, name, author):
        self._actor(author)
        require(integer(expected_version, 1, 2**63-1), "invalid expected version")
        with self._transaction() as db:
            head = self._head(db, wid)
            if head["head"] != expected_version:
                raise Conflict("stale revision")
            doc = self._revision(db, wid, expected_version)["document"]
            doc["name"] = name
            raw, digest = self._prepare(doc)
            return self._create(db, raw, digest, author)

    def export_json(self, wid, version=None):
        if not self._exchange:
            raise ExchangeDisabled("exchange disabled")
        # No identity, approval, execution, paths or effective permissions exported.
        return canonical({"exchange_version": 1, "document": self.get(wid, version)["document"]},
                         max_bytes=MAX_EXCHANGE_BYTES)

    def import_json(self, raw, *, author):
        if not self._exchange:
            raise ExchangeDisabled("exchange disabled")
        payload = parse(raw, max_bytes=MAX_EXCHANGE_BYTES)
        fields(payload, "exchange_version document")
        require(integer(payload["exchange_version"], 1, 1), "unsupported exchange")
        doc = payload["document"]
        require(type(doc) is dict and type(doc.get("enabled")) is bool, "invalid activation field")
        doc["enabled"] = False
        return self.create(doc, author=author)
