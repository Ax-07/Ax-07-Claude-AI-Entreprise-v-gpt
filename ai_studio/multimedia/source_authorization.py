"""Owner-authorized Creative source for native Studio import.

Depuis le 08/12/2026, un projet de montage sans rattachement reçoit le périmètre libre FREE_SCOPE
({"version": 3}) : un clip Creative peut y être importé sans mission ni commande. Un projet rattaché
(mission v1, commande v2) garde son périmètre et ses refus à la clôture. Les droits, la révocation et la
validation avant publication ne changent pas.

The common KV is the sole persistent authority. No provider, agent/HTTP route,
positive licence, destination import or independent rights ledger. The caller
must use the native Studio provenance/import contract; this port does not
override its veto. Exact repeat reads for one scope are not transfer receipts.
"""
from contextlib import contextmanager, closing
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess

from .backup_bridge import _regular, _open
from .contracts import Conflict, InvalidRequest
from .media import TOKEN, MAX_FILE, MediaError
from .recovery_guard import bind_profile, check_binding
from .studio_source import validate_reference, _read_source, _read_locked, _identity

PREFIX = "creative:source:v1:"
LIMIT = 5000
EXTENSIONS = {"video/mp4": "mp4", "image/png": "png", "audio/wav": "wav"}


def _id(value):
    return type(value) is str and TOKEN.fullmatch(value) is not None


def _positive(value):
    return type(value) is int and 0 < value < 2**63-1


def _json(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False)


FREE_SCOPE = {"version": 3}


def _binding_shape(binding):
    if type(binding) is not dict or type(binding.get("version")) is not int:
        return False
    if binding["version"] == 1:
        return set(binding) == {"version", "objective_id"} and _positive(binding["objective_id"])
    if binding["version"] == 3:
        return binding == FREE_SCOPE
    if binding["version"] == 2:
        return (set(binding) == {"version", "order_ref", "sale_id"} and _positive(binding["order_ref"])
                and type(binding["sale_id"]) is str and 0 < len(binding["sale_id"]) <= 256)
    return False


def validate_authorization(record):
    """Closed persisted record; version 2 is terminal and cannot be regranted."""
    if (type(record) is not dict or set(record) !=
            {"contract_version", "version", "state", "reference", "project_id", "binding",
             "simulated", "rights_granted"}
            or type(record["contract_version"]) is not int or record["contract_version"] != 1
            or type(record["version"]) is not int
            or (record["version"], record["state"]) not in ((1, "authorized"), (2, "revoked"))
            or not _id(record["project_id"]) or not _binding_shape(record["binding"])
            or record["simulated"] is not True or record["rights_granted"] is not False):
        raise InvalidRequest("invalid_source_authorization")
    return dict(record, reference=validate_reference(record["reference"]), binding=dict(record["binding"]))


def _read(conn, job_id):
    row = conn.execute("SELECT v FROM kv WHERE k=?", (PREFIX + job_id,)).fetchone()
    if row is None:
        return None
    try:
        record = validate_authorization(json.loads(row[0]))
        if record["reference"]["id"] != job_id or _json(record) != row[0]:
            raise ValueError()
        return record
    except (ValueError, TypeError, KeyError, InvalidRequest):
        raise Conflict("source_authorization_integrity") from None


def _owner(cfg, session, confirmed):
    from .. import auth
    if confirmed is not True or type(session) is not str or not auth.valid(cfg, session):
        raise Conflict("source_owner_confirmation_required")


@contextmanager
def _host(cfg, db):
    # No constructor, migration or fallback to a standalone profile.
    from ..module_maintenance import module_access
    from .. import schema_migrations, module_witness
    if Path(db.path).resolve() != Path(cfg.db_path).resolve() or db.conn.in_transaction:
        raise Conflict("source_common_context_required")
    handle = getattr(db.conn, "_maintenance_handle", None)
    if handle is None or handle.closed:
        raise Conflict("source_common_context_required")
    with module_access(cfg):
        _regular(Path(cfg.db_path))
        yield schema_migrations, module_witness


@contextmanager
def _transaction(cfg, db, contracts):
    schema, witness = contracts
    conn = db.conn
    if conn.in_transaction:
        raise Conflict("source_common_context_required")
    conn.execute("BEGIN IMMEDIATE")
    try:
        schema.check_version(conn, schema.STUDIO_MIGRATIONS)
        witness.check(cfg.db_path, conn)
        check_binding(cfg, conn, allow_unbound=True)
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise


def _scope(cfg, store, db, project_id):
    from ..studio.integration import _same_store
    from ..studio.mission import PREFIX as STUDIO_PREFIX, _decode
    from ..studio.models import StudioError
    try:
        _same_store(cfg, store)
        if not _id(project_id):
            raise ValueError()
        _regular(Path(store.path))
        with closing(_open(Path(store.path))) as conn:
            if conn.execute("PRAGMA user_version").fetchone()[0] != 2:
                raise ValueError()
        if store.get(project_id)["document"]["archived"]:
            raise ValueError()
        raw = db.kv_get(STUDIO_PREFIX + project_id)
        binding = dict(FREE_SCOPE) if raw is None else _decode(db, raw)
        if not _binding_shape(binding):
            raise ValueError()
        return binding
    except (ValueError, TypeError, KeyError, IndexError, StudioError, OSError):
        raise Conflict("source_mission_scope_required") from None


def _repo(cfg, repository):
    if repository.path != (Path(cfg.data_dir) / "multimedia" / "jobs.sqlite3").resolve():
        raise Conflict("source_profile_mismatch")


def _exact(repository, ref):
    # The low-level probe can raise MediaError or a subprocess exception.
    # This host port must report a refusal, not leak a technical exception.
    try:
        actual = _read_locked(repository, ref["id"])
    except (OSError, sqlite3.Error, MediaError, subprocess.SubprocessError,
            ValueError, TypeError, KeyError, OverflowError, InvalidRequest):
        raise Conflict("creative_source_integrity") from None
    if actual != ref:
        raise Conflict("stale_creative_reference")


def authorize_source(cfg, store, db, repository, project_id, ref, *, expected_version, session, confirmed):
    """One explicit owner consent per exact job and destination scope.

    Reuse the existing Cloud profile binding to prevent common legacy restore.
    Binding creates no financial operation, cost or provider authorization.
    """
    _owner(cfg, session, confirmed)
    ref = validate_reference(ref)
    if type(expected_version) is not int or expected_version != 0:
        raise Conflict("stale_source_authorization")
    _repo(cfg, repository)
    with _host(cfg, db) as contracts, store.access():
        # Verify before binding a first-use profile; repeat under the actual write
        # transaction. Common reservation precedes the native Cloud mutex.
        with _transaction(cfg, db, contracts) as conn, repository.operation_lock():
            binding = _scope(cfg, store, db, project_id)
            _exact(repository, ref)
            if _read(conn, ref["id"]) is not None:
                raise Conflict("source_authorization_already_exists")
        bind_profile(cfg, db.conn)
        with _transaction(cfg, db, contracts) as conn, repository.operation_lock():
            _owner(cfg, session, confirmed)
            if _scope(cfg, store, db, project_id) != binding:
                raise Conflict("source_mission_scope_required")
            _exact(repository, ref)
            if _read(conn, ref["id"]) is not None:
                raise Conflict("source_authorization_already_exists")
            if conn.execute("SELECT COUNT(*) FROM kv WHERE k GLOB 'creative:source:v1:*'").fetchone()[0] >= LIMIT:
                raise Conflict("source_authorization_limit")
            record = validate_authorization({"contract_version": 1, "version": 1,
                "state": "authorized", "reference": ref, "project_id": project_id,
                "binding": binding, "simulated": True, "rights_granted": False})
            conn.execute("INSERT INTO kv(k,v) VALUES (?,?)", (PREFIX + ref["id"], _json(record)))
            return record


def revoke_source(cfg, db, ref, *, expected_version, session, confirmed):
    """Restrict even when media is missing or the mission has been closed."""
    _owner(cfg, session, confirmed)
    ref = validate_reference(ref)
    with _host(cfg, db) as contracts, _transaction(cfg, db, contracts) as conn:
        old = _read(conn, ref["id"])
        if (type(expected_version) is not int or expected_version != 1 or old is None
                or old["version"] != expected_version or old["reference"] != ref):
            raise Conflict("stale_source_authorization")
        record = dict(old, version=2, state="revoked")
        changed = conn.execute("UPDATE kv SET v=? WHERE k=? AND v=?",
                               (_json(record), PREFIX + ref["id"], _json(old))).rowcount
        if changed != 1:
            raise Conflict("stale_source_authorization")
        return record


@contextmanager
def authorized_source(cfg, store, db, repository, project_id, ref, *, expected_version, session):
    """Bounded immutable bytes under the current common reservation and Cloud mutex.

    No destination operation is performed. The native destination must commit
    its own provenance/idempotence before it can claim a transfer. Never use
    this as a bypass of transfer_media, nor return these bytes through HTTP.
    """
    _owner(cfg, session, True)
    ref = validate_reference(ref)
    _repo(cfg, repository)
    with _host(cfg, db) as contracts, store.access(), _transaction(cfg, db, contracts) as conn:
        record = _read(conn, ref["id"])
        if (type(expected_version) is not int or expected_version != 1 or record is None
                or record["version"] != expected_version or record["reference"] != ref
                or record["project_id"] != project_id):
            raise Conflict("stale_source_authorization")
        if _scope(cfg, store, db, project_id) != record["binding"]:
            raise Conflict("source_mission_scope_required")
        with repository.operation_lock():
            _exact(repository, ref)
            folder = repository.path.with_name(repository.path.name + ".media") / ref["token"]
            path = folder / ("result." + EXTENSIONS[ref["mime"]])
            try:
                _regular(folder, True)
                before = _identity(path)
                with path.open("rb") as stream:
                    data = stream.read(MAX_FILE + 1)
                if (len(data) != ref["size_bytes"] or hashlib.sha256(data).hexdigest() != ref["sha256"]
                        or _identity(path) != before):
                    raise Conflict("creative_source_integrity")
            except OSError:
                raise Conflict("creative_source_integrity") from None
            # Keep destination errors outside the source integrity handler.
            yield record, data


def validate_archived_authorizations(root, common):
    """Called only by the existing offline Cloud validator, no live Store opened.

    Active consent requires the exact source in the archived Cloud store.
    Revoked consent is historical evidence, never authority to access bytes.
    Native P2 compares the entire common logical state on restore; the old
    Cloud-only bridge also uses the current common state to validate its stage.
    """
    rows = common.execute("SELECT k,v FROM kv WHERE k GLOB 'creative:source:v1:*' ORDER BY k LIMIT ?", (LIMIT+1,)).fetchall()
    if len(rows) > LIMIT:
        raise Conflict("source_authorization_limit")
    for key, raw in rows:
        try:
            record = validate_authorization(json.loads(raw))
            ref = record["reference"]
            if key != PREFIX + ref["id"] or _json(record) != raw:
                raise ValueError()
            if record["state"] == "authorized" and _read_source(root / "jobs.sqlite3", ref["id"], immutable=True) != ref:
                raise ValueError()
        except (ValueError, TypeError, KeyError, InvalidRequest, Conflict, OSError,
                sqlite3.Error, MediaError, subprocess.SubprocessError, OverflowError):
            raise Conflict("source_authorization_archive_integrity") from None
