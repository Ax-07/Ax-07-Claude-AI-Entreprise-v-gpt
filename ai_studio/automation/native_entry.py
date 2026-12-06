"""Explicit native host entry points. Pure, bounded simulations only.

The host installs the HTTP hook after its owner/Host/Origin checks, before
the common DB constructor. No automatic registration, provider, scheduler
loop, grant, migration or recovery operation is exposed here.
"""
from contextlib import closing, contextmanager
import sqlite3
from pathlib import Path
from .native_contract import profile_access, HostMaintenance, _host, _ordinary, SCHEMA_VERSION

COMMON_WAIT_SECONDS = 15

@contextmanager
def native_profile(cfg, *, create=False):
    """Existing native stores, common R09 and P2 checks under actual P0.

    create=True (owner HTTP session only, host adoption of 05/12/2026): a store that never existed
    is initialized at V10 under the shared P0 gate. profile_access already refuses orphan SQLite
    sidecars, a restoration journal and a store held by a coordinated capture (lost: restore it).

    Hold the common writer reservation from witness validation through the
    bounded Automation operation. It is rolled back, never used for writes.
    No DB constructor, migration, witness repair or common ledger update.
    """
    if _host() is None:
        raise HostMaintenance("native host required")
    from .. import schema_migrations as schema, module_witness as witness
    with profile_access(cfg):
        common=Path(cfg.db_path).absolute()
        store=common.with_name("automation.db")
        inside=False
        try:
            if create and not (store.exists() or store.is_symlink()):
                from .workflows import Repository
                Repository(store)
            _ordinary(store)
            with closing(sqlite3.connect(store.as_uri()+"?mode=ro",uri=True,timeout=COMMON_WAIT_SECONDS)) as probe:
                if probe.execute("PRAGMA user_version").fetchone()[0]!=SCHEMA_VERSION:
                    raise HostMaintenance("native V10 store required")
            # Les opérations Automation concurrentes se succèdent sur cette réservation : attendre
            # la précédente (bornée) plutôt que d'abandonner après 1 s sur un poste lent (503 vus en CI).
            with closing(sqlite3.connect(common.as_uri()+"?mode=rw",uri=True,timeout=COMMON_WAIT_SECONDS,
                                         isolation_level=None)) as db:
                db.execute("BEGIN IMMEDIATE")
                try:
                    if schema.check_version(db,schema.STUDIO_MIGRATIONS)!=len(schema.STUDIO_MIGRATIONS):
                        raise HostMaintenance("common R09 migration required")
                    witness.check(common,db)
                    inside=True
                    yield
                finally:
                    db.rollback()
        except (sqlite3.Error,OSError,witness.WitnessError) as exc:
            if inside:
                # Erreur de l'opération elle-même (ex. PermissionError → 403) : pas une panne du profil.
                raise
            raise HostMaintenance("common profile unavailable or P2 witness divergent") from exc

def http_hook(cfg,handler,method,path,qs):
    """Called ONLY at the authenticated dispatch point of the common server."""
    if path!="/api/automation" and not path.startswith("/api/automation/"):
        return None
    from .http_api import handle
    return handle(cfg,handler,method,path,qs,native=True)

def step(cfg,rid,expected_event,*,mode):
    """A single existing pure simulation step, never a worker loop or a claim."""
    if type(mode) is not str or mode!="simulation":
        raise PermissionError("simulation only")
    from .http_api import dispatch
    from .validation import require, identifier
    require(identifier(rid),"invalid run id")
    with native_profile(cfg):
        return dispatch(cfg,"POST",["runs",rid,"advance"],{},{"expected_event":expected_event})

def status(cfg,rid,*,mode):
    if type(mode) is not str or mode!="simulation":
        raise PermissionError("simulation only")
    from .http_api import pure_run
    from .engine import Engine
    from .validation import require, identifier
    require(identifier(rid),"invalid run id")
    with native_profile(cfg):
        return pure_run(Engine(Path(cfg.data_dir)/"automation.db"),rid)

def work(cfg,rid,expected_event,*,mode,max_steps):
    """Bounded explicit worker invocation of the existing atomic step.

    Each step uses the exact previous committed revision and independently
    rechecks P0/R09/P2. No scheduler, background loop, automatic retry or
    provider dispatch. A conflict or crash requires a fresh owner snapshot.
    """
    from .validation import require, integer
    from .engine import ACTIVE
    require(integer(max_steps,1,50),"worker step bound required")
    result=None
    for _ in range(max_steps):
        result=step(cfg,rid,expected_event,mode=mode)
        if result["state"] not in ACTIVE or result["event_revision"]==expected_event:
            break
        expected_event=result["event_revision"]
    return result
