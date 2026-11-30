"""Sealed fixture database for the read-only development distribution only.

The receipt detects changes, not a hostile owner with write access to both files.
Never auto-adopt or migrate an existing unsealed database; preserve its bytes.
"""
import hashlib
import hmac
import os
import re
import sqlite3
from pathlib import Path
from .db import DB

MAX_FIXTURE_BYTES = 16 * 1024 * 1024
TABLES = frozenset({"tasks", "objectives", "costs", "approvals", "sales", "events", "kv", "activities"})
FUNCTIONS = frozenset({"count", "sum", "coalesce", "substr", "lower", "trim",
                       "round", "max", "min", "ifnull", "total", "upper",
                       "length", "abs", "group_concat", "avg"})


def receipt_path(path):
    return path.with_name(path.name + ".development.sha256")


def sidecars(path):
    return [path.with_name(path.name + suffix) for suffix in ("-wal", "-shm", "-journal")]


def fingerprint(path):
    if not path.is_file() or path.is_symlink() or path.stat().st_nlink != 1:
        raise ValueError("Invalid fixture file")
    h = hashlib.sha256()
    total = 0
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            total += len(chunk)
            if total > MAX_FIXTURE_BYTES:
                raise ValueError("Fixture size limit")
            h.update(chunk)
    return h.hexdigest()


def verify_fixture(path):
    path = Path(path)
    receipt = receipt_path(path)
    if any(p.exists() or p.is_symlink() for p in sidecars(path)):
        raise ValueError("Development database sidecar refused; data retained")
    if not receipt.is_file() or receipt.is_symlink() or receipt.stat().st_nlink != 1 or receipt.stat().st_size != 65:
        raise ValueError("Unsealed development database; data retained; use a new data directory")
    expected = receipt.read_text(encoding="ascii").strip()
    if not re.fullmatch("[0-9a-f]{64}", expected) or not hmac.compare_digest(expected, fingerprint(path)):
        raise ValueError("Development database changed; data retained")


def initialize_fixture(path):
    path = Path(path)
    receipt = receipt_path(path)
    if path.exists() or receipt.exists() or any(p.exists() or p.is_symlink() for p in sidecars(path)):
        verify_fixture(path)
        return
    # Called under the launcher's existing interprocess lock.
    # DB only ever initializes a new, application-created fixture.
    with path.open("xb"):
        pass
    db = DB(path)
    db.conn.close()
    if any(p.exists() for p in sidecars(path)):
        raise ValueError("Unexpected SQLite sidecar after initialization")
    digest = fingerprint(path)
    with receipt.open("x", encoding="ascii", newline="\n") as f:
        f.write(digest + "\n")
        f.flush()
        os.fsync(f.fileno())
    verify_fixture(path)


def authorize(action, a, b, database, source):
    # No DDL/DML, ATTACH, PRAGMA, virtual table creation, extension loading,
    # views/triggers or arbitrary functions in the HTTP connection.
    if source is not None:
        return sqlite3.SQLITE_DENY
    if action == sqlite3.SQLITE_SELECT:
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_READ and a in TABLES:
        # SQLite reports database=None, column="" for COUNT(*) with no column read.
        if database == "main" or (database is None and b == ""):
            return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_FUNCTION and (b or "").lower() in FUNCTIONS:
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


class QueryDB(DB):
    """Reuse read helpers, never invoke the inherited migration constructor."""
    def __init__(self, path):
        path = Path(path)
        verify_fixture(path)
        self.path = str(path)
        self.conn = sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1",
                                    uri=True, timeout=5)
        try:
            self.conn.row_factory = sqlite3.Row
            self.conn.execute("PRAGMA trusted_schema=OFF")
            self.conn.execute("PRAGMA query_only=ON")
            if hasattr(self.conn, "setconfig"):
                self.conn.setconfig(sqlite3.SQLITE_DBCONFIG_DEFENSIVE, True)
                self.conn.setconfig(sqlite3.SQLITE_DBCONFIG_ENABLE_LOAD_EXTENSION, False)
            self.conn.set_authorizer(authorize)
        except Exception:
            self.conn.close()
            raise
