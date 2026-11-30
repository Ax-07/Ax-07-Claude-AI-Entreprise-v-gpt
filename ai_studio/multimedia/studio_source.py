"""H: closed read-only Creative media reference for trusted host composition.

A reference is evidence of a verified fixture, not a transfer permission,
license, mission grant or capability. No paths, prompts, bytes or secrets
cross this boundary. Do not expose it as an agent tool or HTTP route.
"""
from contextlib import closing
from dataclasses import asdict
from pathlib import Path
import hashlib
import json
import re
import sqlite3
import subprocess

from .backup_bridge import _open, _regular
from .catalog import AUDIO_VERSION, IMAGE_VERSION, VERSION, estimate_local, is_local_fixture, is_transcript
from .contracts import Conflict, InvalidRequest, Request
from .media import MAX_FILE, TOKEN, MediaError, _digest, _inspect, media_content_type, media_filename
from .repository import Repository

REFERENCE_VERSION = 1
KIND = "creative_verified_media"
SHA = re.compile(r"[0-9a-f]{64}\Z")
VERSIONS = {"video/mp4": VERSION, "image/png": IMAGE_VERSION, "audio/wav": AUDIO_VERSION}
FIELDS = frozenset(("version", "kind", "id", "revision", "request_sha256",
                    "catalog_version", "attempt", "token", "sha256", "mime",
                    "size_bytes", "width", "height", "duration_ms", "simulated",
                    "rights_granted"))


def _match(pattern, value):
    return type(value) is str and pattern.fullmatch(value) is not None


def _int(value, lower, upper):
    return type(value) is int and lower <= value <= upper


def validate_reference(ref):
    """Validate a closed document, never resolve a user path or grant access."""
    if type(ref) is not dict or set(ref) != FIELDS:
        raise InvalidRequest("invalid_creative_reference")
    mime = ref["mime"]
    if not (
        type(ref["version"]) is int and ref["version"] == REFERENCE_VERSION
        and ref["kind"] == KIND
        and _match(TOKEN, ref["id"]) and _match(TOKEN, ref["token"])
        and _match(SHA, ref["request_sha256"]) and _match(SHA, ref["sha256"])
        and _int(ref["revision"], 0, 2**63 - 1) and _int(ref["attempt"], 1, 3)
        and type(mime) is str and mime in VERSIONS
        and ref["catalog_version"] == VERSIONS[mime]
        and _int(ref["size_bytes"], 1, MAX_FILE)
        and _int(ref["width"], 0, 640) and _int(ref["height"], 0, 640)
        and _int(ref["duration_ms"], 0, 10100)
        and ref["simulated"] is True and ref["rights_granted"] is False
    ):
        raise InvalidRequest("invalid_creative_reference")
    w, h, duration = ref["width"], ref["height"], ref["duration_ms"]
    if not (
        (mime == "video/mp4" and (w, h) in ((160, 90), (90, 160), (128, 128))
         and any(abs(duration - d) <= 100 for d in (2000, 5000, 10000)))
        or (mime == "image/png" and (w, h) in ((640, 360), (360, 640), (512, 512))
            and duration == 0)
        or (mime == "audio/wav" and (w, h) == (0, 0) and duration in (2000, 5000, 10000))
    ):
        raise InvalidRequest("invalid_creative_reference")
    return dict(ref)


def _identity(path):
    st = _regular(path)
    return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)


def _read_locked(repository, job_id):
    """Caller holds the repository's existing operation/P0 gate."""
    return _read_source(repository.path, job_id)


def _read_source(path, job_id, *, immutable=False):
    """Same native verification for live evidence or an independently verified archive."""
    _regular(path.parent, True)
    _regular(path)
    if immutable and any(Path(str(path) + suffix).exists() or Path(str(path) + suffix).is_symlink()
                         for suffix in ("-wal", "-shm", "-journal")):
        raise Conflict("creative_source_integrity")
    with closing(_open(path, immutable=immutable)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        if db.execute("PRAGMA user_version").fetchone()[0] != 3:
            raise Conflict("unsupported_schema")
        job = Repository._get(db, job_id)
        if job["state"] != "succeeded" or not job["approval_id"]:
            raise Conflict("creative_source_not_verified")
        if db.execute("SELECT 1 FROM runway_simulations WHERE job_id=?", (job_id,)).fetchone():
            raise Conflict("creative_source_not_transferable")
        request = Request(**json.loads(job["request_json"]))
        if not is_local_fixture(request) or is_transcript(request):
            raise Conflict("creative_source_not_transferable")
        quote = estimate_local(request)
        canonical = json.dumps(asdict(request), ensure_ascii=True, sort_keys=True, separators=(",", ":"))
        if (job["request_json"] != canonical
                or job["request_hash"] != hashlib.sha256(canonical.encode("ascii")).hexdigest()
                or quote.upper_microusd != 0 or job["upper_microusd"] != 0
                or quote.catalog_version != job["catalog_version"]):
            raise Conflict("creative_source_integrity")
        rows = [dict(row) for row in db.execute(
            "SELECT * FROM media_attempts WHERE job_id=? ORDER BY attempt LIMIT 4", (job_id,))]
        if not rows or rows[-1]["state"] != "verified":
            raise Conflict("creative_source_not_verified")
        if (len(rows) > 3 or any(row["attempt"] != i for i, row in enumerate(rows, 1))
                or any(row["state"] != "failed" for row in rows[:-1])):
            raise Conflict("creative_source_integrity")
        media = rows[-1]
        if not _match(TOKEN, media["token"]) or media["error_code"] is not None:
            raise Conflict("creative_source_integrity")
        root = path.with_name(path.name + ".media")
        folder = root / media["token"]
        _regular(root, True)
        _regular(folder, True)
        final = folder / media_filename(request)
        before = _identity(final)
        if not 0 < before[2] <= MAX_FILE:
            raise Conflict("creative_source_integrity")
        metadata = _inspect(final, request)
        if (any(media[k] != metadata[k] for k in metadata)
                or _digest(final) != (metadata["sha256"], metadata["size_bytes"])
                or _identity(final) != before):
            raise Conflict("creative_source_integrity")
        return validate_reference({
            "version": REFERENCE_VERSION, "kind": KIND, "id": job_id,
            "revision": job["revision"], "request_sha256": job["request_hash"],
            "catalog_version": job["catalog_version"], "attempt": media["attempt"],
            "token": media["token"], "mime": media_content_type(request),
            "simulated": True, "rights_granted": False, **metadata,
        })


def verified_media_reference(repository, job_id):
    """Read an existing verified fixture; never generate, retry or adopt a file."""
    if not _match(TOKEN, job_id):
        raise InvalidRequest("invalid_creative_reference")
    try:
        # Refuse a missing/replaced source before taking any lock; do not create
        # a Repository or a new media directory as a side effect of inspection.
        _regular(repository.path.parent, True)
        _regular(repository.path)
        with repository.operation_lock():
            return _read_locked(repository, job_id)
    except (OSError, sqlite3.Error, MediaError, subprocess.SubprocessError,
            ValueError, TypeError, KeyError, OverflowError):
        raise Conflict("creative_source_integrity") from None


def revalidate_reference(repository, ref):
    """Exact comparison to current evidence, not an authorization or replay token."""
    expected = validate_reference(ref)
    current = verified_media_reference(repository, expected["id"])
    if current != expected:
        raise Conflict("stale_creative_reference")
    return current


def verify_native_bundle_reference(cfg, name, expected_digest, ref):
    """Inspect one reference using the same closed, native batch contract."""
    return verify_native_bundle_references(cfg, name, expected_digest, [ref])[0]


def verify_native_bundle_references(cfg, name, expected_digest, refs):
    """Inspect one group of source references in the same real P2 bundle.

    Bounded and all-or-nothing: no partially validated group is returned.
    No transfer authorization, no fallback to historical backup, no Repository
    construction against an archive, no acquisition of its operation mutex.
    The native host alone verifies and restores bundles.
    """
    if type(refs) is not list or not 1 <= len(refs) <= 32:
        raise InvalidRequest("invalid_creative_reference_group")
    expected = [validate_reference(ref) for ref in refs]
    if len({ref["id"] for ref in expected}) != len(expected):
        raise InvalidRequest("invalid_creative_reference_group")
    try:
        from .. import module_native_backup as native
        from ..module_maintenance import module_access
    except ImportError as exc:
        # A missing host is not permission to use a different archive format.
        if getattr(exc, "name", None) not in (
                "ai_studio", "ai_studio.module_native_backup", "ai_studio.module_maintenance"):
            raise
        raise Conflict("native_p2_contract_required") from None
    if type(name) is not str or not native.NAME.fullmatch(name):
        raise InvalidRequest("invalid_native_bundle")
    if not _match(SHA, expected_digest):
        raise InvalidRequest("invalid_native_bundle")
    root = Path(cfg.data_dir) / native.ROOT / name
    # Do not let a read-only request create a snapshot directory.
    try:
        _regular(Path(cfg.db_path))
        _regular(root.parent, True)
        _regular(root, True)
    except OSError:
        raise Conflict("creative_source_integrity") from None
    with module_access(cfg):
        manifest = native.verify(cfg, name, expected_digest)
        if "multimedia" not in manifest["stores"]:
            raise Conflict("creative_source_not_verified")
        result = []
        for ref in expected:
            try:
                actual = _read_source(root / "multimedia" / "jobs.sqlite3", ref["id"], immutable=True)
            except (OSError, sqlite3.Error, MediaError, subprocess.SubprocessError,
                    ValueError, TypeError, KeyError, OverflowError):
                raise Conflict("creative_source_integrity") from None
            if actual != ref:
                raise Conflict("stale_creative_reference")
            result.append(actual)
        # Recheck the whole bundle, not just the requested media. This is
        # inspection on trusted local storage, not a hostile-OS guarantee.
        native.verify(cfg, name, expected_digest)
        return result
