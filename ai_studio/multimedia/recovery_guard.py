"""Fail-closed profile binding, not a financial ledger or a backup of receipts.

The external marker contains only a random profile identifier. It is intentionally
not restored from a backup. A missing/mismatched identifier requires manual audit.
Supported recovery never replaces the common database.
"""
from pathlib import Path
import os
import re
import sqlite3
import stat
import tempfile
import uuid

from .contracts import Conflict

KEY = "creative:profile-id"
MARKER = "creative-finance.bound"
ID = re.compile(r"[0-9a-f]{32}\Z")


def marker_path(cfg):
    return Path(cfg.data_dir)/MARKER


def exists(path):
    return path.exists() or path.is_symlink()


def evidence(cfg):
    """Known Creative data, including after media loss."""
    data=Path(cfg.data_dir)
    return any(exists(data/name) for name in (MARKER,"multimedia","creative-snapshots"))


def _marker(cfg):
    p=marker_path(cfg)
    if not exists(p):
        return None
    try:
        info=p.lstat()
        if not stat.S_ISREG(info.st_mode) or getattr(info,"st_file_attributes",0)&0x400 or info.st_size!=33:
            raise ValueError()
        value=p.read_text(encoding="ascii")
        if not value.endswith("\n") or not ID.fullmatch(value[:-1]):
            raise ValueError()
        return value[:-1]
    except (OSError,ValueError,UnicodeError):
        raise Conflict("creative_financial_recovery_required") from None


def _db_id(conn):
    row=conn.execute("SELECT v FROM kv WHERE k=?",(KEY,)).fetchone()
    if row is None:
        return None
    value=row[0]
    if type(value) is not str or not ID.fullmatch(value):
        raise Conflict("creative_financial_recovery_required")
    return value


def _has_history(conn):
    return bool(conn.execute("SELECT 1 FROM kv WHERE k GLOB 'creative:r05:*' OR k GLOB 'creative:source:v1:*' OR k GLOB 'creative:render-review:v1:*' LIMIT 1").fetchone()
                or conn.execute("SELECT 1 FROM budget_operations WHERE operation_key GLOB 'creative:r05:*' LIMIT 1").fetchone())


def check_binding(cfg,conn,*,allow_unbound=False):
    a,b=_marker(cfg),_db_id(conn)
    if a is None and b is None and allow_unbound and not _has_history(conn):
        return None
    if a is None or b is None or a!=b:
        raise Conflict("creative_financial_recovery_required")
    return a


def bind_profile(cfg,conn):
    """First use only. An interrupted initialization stays locked, not reset."""
    if conn.in_transaction:
        raise Conflict("finance_transaction_open")
    conn.execute("BEGIN IMMEDIATE")
    try:
        identity=check_binding(cfg,conn,allow_unbound=True)
        if identity is None:
            # Do not silently rebind an old profile after loss of its marker/ledger.
            if exists(Path(cfg.data_dir)/"creative-snapshots"):
                raise Conflict("creative_financial_recovery_required")
            identity=uuid.uuid4().hex
            path=marker_path(cfg)
            fd,name=tempfile.mkstemp(prefix=".creative-binding-",dir=path.parent)
            staged=Path(name)
            try:
                with os.fdopen(fd,"wb") as stream:
                    stream.write((identity+"\n").encode("ascii"))
                    stream.flush()
                    os.fsync(stream.fileno())
                os.link(staged,path)
            finally:
                staged.unlink(missing_ok=True)
            conn.execute("INSERT INTO kv(k,v) VALUES (?,?)",(KEY,identity))
        conn.commit()
        return identity
    except BaseException:
        conn.rollback()
        raise


def _contains_creative(path):
    if not exists(path):
        return False
    if path.is_symlink() or not path.is_file():
        raise Conflict("creative_financial_recovery_required")
    try:
        # Never inspect an SQLite snapshot with pending sidecars as immutable.
        if any(exists(Path(str(path)+suffix)) for suffix in ("-wal","-shm","-journal")):
            uri=path.resolve().as_uri()+"?mode=ro"
        else:
            uri=path.resolve().as_uri()+"?mode=ro&immutable=1"
        conn=sqlite3.connect(uri,uri=True)
        try:
            if conn.execute("SELECT 1 FROM kv WHERE k=? OR k GLOB 'creative:r05:*' OR k GLOB 'creative:source:v1:*' OR k GLOB 'creative:render-review:v1:*' LIMIT 1",(KEY,)).fetchone():
                return True
            if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='budget_operations'").fetchone():
                return bool(conn.execute("SELECT 1 FROM budget_operations WHERE operation_key GLOB 'creative:r05:*' LIMIT 1").fetchone())
            return False
        finally:
            conn.close()
    except sqlite3.Error:
        raise Conflict("creative_financial_recovery_required") from None


def assert_legacy_restore_allowed(cfg,source=None):
    if evidence(cfg) or _contains_creative(Path(cfg.db_path)):
        raise Conflict("creative_common_restore_forbidden")
    # Also refuse importing a bound or historical Creative ledger into a fresh profile.
    if source is not None and _contains_creative(Path(source)):
        raise Conflict("creative_common_restore_forbidden")


def assert_before_db_open(cfg):
    if evidence(cfg) and not Path(cfg.db_path).is_file():
        raise Conflict("creative_financial_recovery_required")
    if not exists(marker_path(cfg)) and _contains_creative(Path(cfg.db_path)):
        raise Conflict("creative_financial_recovery_required")
    if exists(marker_path(cfg)):
        path=Path(cfg.db_path)
        if not path.is_file() or path.is_symlink():
            raise Conflict("creative_financial_recovery_required")
        try:
            with sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True) as conn:
                check_binding(cfg,conn)
        except sqlite3.Error:
            raise Conflict("creative_financial_recovery_required") from None
        finally:
            if "conn" in locals():
                conn.close()
