"""Explicit V10 host validation and cooperative P0 access.

No backup implementation, grant, ledger, dynamic adapter registration or
replacement of the host's V9 validator. Only the trusted host may adopt the
V10 validation callback, with all its own maintenance/witness checks intact.
"""
from contextlib import contextmanager
from pathlib import Path
import stat

SCHEMA_VERSION = 10
STORE_NAME = "automation.db"
HOST_EVIDENCE = ("studio.maintenance.lock", "restauration-en-cours.json",
                 "studio.p2.witness.json", "coordination-snapshots")

class HostMaintenance(RuntimeError):
    pass

def _present(path):
    return path.exists() or path.is_symlink()

def _ordinary(path, *, directory=False):
    st = path.lstat()
    correct = stat.S_ISDIR(st.st_mode) if directory else stat.S_ISREG(st.st_mode)
    if not correct or getattr(st, "st_file_attributes", 0) & 0x400:
        raise HostMaintenance("nonordinary native profile path")

def _captured(snapshots):
    """A missing store that a coordinated capture already holds was lost: restore, never recreate.

    Bundles of other native stores (Studio, Cloud) alone do not prove that Automation ever existed.
    """
    if not _present(snapshots):
        return False
    try:
        _ordinary(snapshots, directory=True)
        return any(_present(bundle / STORE_NAME) for bundle in snapshots.iterdir())
    except OSError as exc:
        raise HostMaintenance("native snapshots inaccessible") from exc

def _host():
    try:
        from .. import process_lock
    except ImportError as exc:
        # Distinguish the V2 standalone branch from a broken host module.
        import importlib.util
        if importlib.util.find_spec("ai_studio.process_lock") is not None:
            raise HostMaintenance("native maintenance module unavailable") from exc
        return None
    return process_lock

@contextmanager
def access(path, *, require_common=False):
    """Use the host's actual P0 gate for a recognized common profile.

    Standalone development fixtures without a common profile remain supported.
    Missing native evidence is not an authorization to initialize a live profile.
    A trusted composition must provide the fixed path under cfg.data_dir.
    """
    path = Path(path).absolute()
    root = path.parent
    common = root / "studio.db"
    evidence = any(_present(root / name) for name in HOST_EVIDENCE)
    host = _host()
    if host is None:
        if evidence:
            raise HostMaintenance("native profile requires its maintenance gate")
        yield
        return
    if not (require_common or evidence or _present(common)):
        yield
        return
    if path.name != STORE_NAME:
        raise HostMaintenance("unexpected native automation store")
    inside = False
    try:
        _ordinary(root, directory=True)
        _ordinary(common)
        # Shared lock also checks the common P0 restoration journal.
        with host.acquire(common):
            _ordinary(common)
            if _present(path):
                _ordinary(path)
            else:
                # A missing SQLite database plus orphan sidecars must never
                # enter sqlite3.connect(): SQLite can consume the journal and
                # silently initialize a fresh database.
                if any(_present(Path(str(path) + suffix)) for suffix in ("-wal", "-shm", "-journal")):
                    raise HostMaintenance("missing native store with SQLite sidecar")
                if _captured(root / "coordination-snapshots"):
                    raise HostMaintenance("missing native store: owner recovery required")
            inside = True
            yield
    except host.MaintenanceBusy as exc:
        raise HostMaintenance("native maintenance or recovery in progress") from exc
    except OSError as exc:
        if inside:
            # Raised by the guarded operation itself (e.g. PermissionError → 403), not by the profile.
            raise
        raise HostMaintenance("native profile inaccessible") from exc

@contextmanager
def profile_access(cfg):
    """Trusted HTTP composition: never infer a missing common database."""
    path = Path(cfg.data_dir) / STORE_NAME
    if Path(cfg.db_path).absolute() != (path.parent / "studio.db").absolute():
        raise HostMaintenance("unexpected common database path")
    with access(path, require_common=True):
        yield

def validate_store(path):
    """V10 callback proposed to the host, NOT a restoration authorization.

    Host must already hold P0 exclusive and native SQLite freeze; validate
    only a stopped regular store. Never acquire a shared lock on that source.
    """
    from .offline_recovery import inspect_offline
    return inspect_offline(path, native=True)
