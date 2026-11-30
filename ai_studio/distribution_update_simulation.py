"""One isolated journal for inert update simulations; never an installer.

All simulated bytes live inside a bounded canonical JSON record. No actual
application, program file, SQLite store, migration or profile is touched.
"""
import hashlib
import hmac
import json
import os
import re
import sys
from pathlib import Path

from .distribution_license import canonical, _unique_pairs
from .distribution_update import verify_update, read_local, MAX_MANIFEST, MAX_PAYLOAD

BASE = b"Command HQ inert development baseline v1\n"
JOURNAL = "simulation.json"
NEXT = "simulation.next"
MAX_RECORD = 4 * MAX_PAYLOAD + 2 * MAX_MANIFEST + 8192
STATES = ("staged", "simulated_committed", "rolled_back")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def stamp(record):
    return "absent" if record is None else digest(canonical(record))


def make_record(raw, payload, target):
    evidence = verify_update(raw, payload, target)
    return {"version": 1, "kind": "inert-update-simulation", "target": target,
            "state": "staged", "sequence": evidence["sequence"],
            "high_water": evidence["sequence"], "manifest": raw.hex(),
            "candidate": payload.hex(), "preimage": BASE.hex(),
            "preimage_sha256": digest(BASE), "candidate_sha256": digest(payload),
            "current": BASE.hex()}


def validate(record, target):
    if (type(record) is not dict or set(record) != {
            "version", "kind", "target", "state", "sequence", "high_water",
            "manifest", "candidate", "preimage", "preimage_sha256",
            "candidate_sha256", "current"}
            or type(record["version"]) is not int or record["version"] != 1
            or record["kind"] != "inert-update-simulation" or record["target"] != target
            or record["state"] not in STATES or type(record["sequence"]) is not int
            or type(record["high_water"]) is not int
            or record["sequence"] != record["high_water"]):
        raise ValueError("Invalid simulation record")
    def decode(name, limit):
        value = record[name]
        if (not isinstance(value, str) or not 2 <= len(value) <= 2 * limit
                or len(value) % 2 or not re.fullmatch(r"[0-9a-f]+", value)):
            raise ValueError("Invalid simulation bytes")
        return bytes.fromhex(value)
    raw = decode("manifest", MAX_MANIFEST)
    candidate = decode("candidate", MAX_PAYLOAD)
    preimage = decode("preimage", len(BASE))
    current = decode("current", MAX_PAYLOAD)
    if (preimage != BASE or record["preimage_sha256"] != digest(preimage)
            or record["candidate_sha256"] != digest(candidate)
            or current != (candidate if record["state"] == "simulated_committed" else preimage)):
        raise ValueError("Simulation preimage or candidate changed")
    # Historic authenticity remains verifiable after expiration; only advancing
    # to staged/committed requires current validity. Rollback must remain possible.
    envelope = json.loads(raw.decode("ascii"), object_pairs_hook=_unique_pairs)
    try:
        instant = envelope["payload"]["not_before"]
    except (KeyError, TypeError) as exc:
        raise ValueError("Invalid stored manifest") from exc
    ev = verify_update(raw, candidate, target, instant)
    if ev["sequence"] != record["sequence"]:
        raise ValueError("Simulation sequence changed")
    return raw, candidate


def transition(previous, candidate, target):
    """Validate exact legal transitions, including a complete interrupted write."""
    raw, payload = validate(candidate, target)
    state = candidate["state"]
    if previous is None or previous["state"] == "rolled_back" and state == "staged":
        if state != "staged" or previous is not None and candidate["sequence"] <= previous["high_water"]:
            raise ValueError("Old or replayed simulation sequence")
        if candidate != make_record(raw, payload, target):
            raise ValueError("Invalid staged transition")
        return
    if previous is None:
        raise ValueError("Missing simulation preimage")
    if previous["state"] == "staged" and state == "simulated_committed":
        verify_update(raw, payload, target)
        expected = {**previous, "state": state, "current": previous["candidate"]}
    elif previous["state"] in ("staged", "simulated_committed") and state == "rolled_back":
        expected = {**previous, "state": state, "current": previous["preimage"]}
    else:
        raise ValueError("Invalid simulation transition")
    if candidate != expected:
        raise ValueError("Simulation transition preimage changed")


def load(root, name, target, check_path, regular):
    path = root / name
    try:
        path.lstat()
    except FileNotFoundError:
        return None
    raw = read_local(path, MAX_RECORD, check_path, regular)
    try:
        record = json.loads(raw.decode("ascii"), object_pairs_hook=_unique_pairs)
        if canonical(record) != raw:
            raise ValueError("Noncanonical simulation record")
        validate(record, target)
    except (TypeError, UnicodeError, RecursionError, KeyError) as exc:
        raise ValueError("Invalid simulation record") from exc
    return record


def sync_directory(root):
    if os.name != "nt":
        fd = os.open(root, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def write_next(root, record):
    # A complete interrupted next record can be resumed explicitly. A partial
    # or unknown record is never removed or adopted automatically.
    raw = canonical(record)
    if len(raw) > MAX_RECORD:
        raise ValueError("Simulation record too large")
    fd = os.open(root / NEXT, os.O_WRONLY | os.O_CREAT | os.O_EXCL |
                 getattr(os, "O_BINARY", 0), 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    sync_directory(root)


def report(record, pending=False):
    return {"version": 1, "state": record["state"] if record else "absent",
            "record_sha256": stamp(record), "pending_recovery": pending,
            "high_water": record["high_water"] if record else 1,
            "sequence": record["sequence"] if record else 1,
            "current_sha256": digest(bytes.fromhex(record["current"])) if record else digest(BASE),
            "preimage_sha256": digest(BASE), "installation_allowed": False,
            "applied": False, "authorizations_granted": False, "network_used": False,
            "mode": "inert-simulation-only"}


def run_simulation(root, action, target, expected=None, raw=None, payload=None):
    from .distribution_runtime import (_check_path, _regular, _scan, instance_lock,
                                       resource_root, default_home, MARKER)
    root = Path(root)
    if (not root.is_absolute() or ".." in root.parts
            or not re.fullmatch(r"commandhq-update-simulation-[a-zA-Z0-9-]{1,64}", root.name)):
        raise ValueError("Dedicated simulation path required")
    _check_path(root)
    root = root.resolve()
    program = resource_root().resolve()
    exe = Path(sys.executable).resolve().parent
    for protected in (program, exe, default_home().resolve()):
        if root == protected or root in protected.parents or protected in root.parents:
            raise ValueError("Simulation cannot overlap program or profile")
    def refuse_profile_ancestors():
        # A custom development data path can be anywhere, not only default_home.
        # Also refuse a legacy profile identifiable by its main database. No
        # reading/adoption of those files and no creation before this check.
        for parent in (root, *root.parents):
            for name in (MARKER, "data/studio.db"):
                try:
                    (parent / name).lstat()
                except FileNotFoundError:
                    continue
                raise ValueError("Simulation inside a data profile refused")

    refuse_profile_ancestors()
    if action not in ("stage", "inspect", "resume", "rollback", "recover"):
        raise ValueError("Unknown simulation action")
    if action == "inspect":
        if expected is not None:
            raise ValueError("Unexpected inspection fingerprint")
    elif not isinstance(expected, str) or not re.fullmatch(r"absent|[0-9a-f]{64}", expected):
        raise ValueError("Explicit simulation preimage required")
    staged = make_record(raw, payload, target) if action == "stage" else None
    if action != "stage" and (raw is not None or payload is not None):
        raise ValueError("Unexpected simulation payload")
    if not root.exists():
        if action != "stage" or expected != "absent":
            raise ValueError("Missing simulation sandbox")
        if os.name == "nt":
            from .distribution_acl import create_private_root
            create_private_root(root)
        else:
            root.mkdir(mode=0o700)
    _check_path(root)
    if not root.is_dir():
        raise ValueError("Invalid simulation sandbox")
    if os.name != "nt" and (root.stat().st_uid != os.getuid() or root.stat().st_mode & 0o077):
        raise ValueError("Private simulation sandbox required")
    # Never adopt any other profile or directory contents.
    def scan():
        refuse_profile_ancestors()
        if {p.name for p in root.iterdir()} - {JOURNAL, NEXT, "instance.lock"}:
            raise ValueError("Unknown sandbox contents retained")
        _scan(root)
    scan()
    if action != "stage" and not (root / "instance.lock").exists():
        raise ValueError("Missing simulation lock")
    with instance_lock(root):
        scan()
        previous = load(root, JOURNAL, target, _check_path, _regular)
        pending = load(root, NEXT, target, _check_path, _regular)
        if action == "inspect":
            return report(previous, pending is not None)
        if not hmac.compare_digest(stamp(previous), expected):
            raise ValueError("Simulation journal changed")
        if action == "recover":
            if pending is None:
                raise ValueError("No complete pending transition")
            transition(previous, pending, target)
            # Re-flush a complete record which may have been interrupted before fsync.
            # Its bytes have been validated; no overwrite of journal until CAS below.
            candidate = pending
        else:
            if pending is not None:
                raise ValueError("Pending simulation recovery required")
            if action == "stage":
                candidate = staged
            elif previous is None:
                raise ValueError("Missing simulation journal")
            elif action == "resume":
                candidate = {**previous, "state": "simulated_committed", "current": previous["candidate"]}
            else:
                candidate = {**previous, "state": "rolled_back", "current": previous["preimage"]}
            transition(previous, candidate, target)
            write_next(root, candidate)
        scan()
        if (load(root, JOURNAL, target, _check_path, _regular) != previous
                or load(root, NEXT, target, _check_path, _regular) != candidate):
            raise ValueError("Simulation files changed")
        # Only the sandbox journal is replaced. No actual payload is deployed.
        # Open read/write without truncation solely to ensure durable pending bytes.
        with (root / NEXT).open("r+b") as stream:
            os.fsync(stream.fileno())
        os.replace(root / NEXT, root / JOURNAL)
        sync_directory(root)
        return report(candidate)
