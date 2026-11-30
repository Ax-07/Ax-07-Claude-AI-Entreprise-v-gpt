"""Offline verification of signed inert development update fixtures.

No download, unpacking, install, migration, execution, or update state.
Independent update trust root; never a licence or an authorization.
"""
import hashlib
import hmac
import json
import os
import platform
import re
import stat
import time

from .distribution_license import canonical, _unique_pairs

UPDATE_PUBLIC_KEY = bytes.fromhex("d5f969ec6700e19ebd57ad213b49689064e43d8136fb677d71062db001bcc736")
DOMAIN = b"CommandHQ:G:development-update:v1\0"
CURRENT_SEQUENCE = 1  # Fixture protocol baseline, NOT a production version.
MAX_MANIFEST = 4096
MAX_PAYLOAD = 1024 * 1024
TARGETS = frozenset({"windows-x86_64", "linux-x86_64"})
FIELDS = frozenset({"version", "kind", "key_id", "channel", "sequence", "target",
                    "payload_kind", "payload_size", "payload_sha256", "not_before", "expires_at"})


def local_target():
    system = platform.system().lower()
    machine = platform.machine().lower()
    if machine not in ("amd64", "x86_64"):
        raise ValueError("Unsupported fixture architecture")
    target = system + "-x86_64"
    if target not in TARGETS:
        raise ValueError("Unsupported fixture platform")
    return target


def verify_update(raw, payload, target, now=None):
    """Raise on any ambiguity. Return evidence only, never permission to apply."""
    if type(raw) is not bytes or not 1 <= len(raw) <= MAX_MANIFEST:
        raise ValueError("Invalid manifest size")
    if type(payload) is not bytes or not 1 <= len(payload) <= MAX_PAYLOAD:
        raise ValueError("Invalid payload size")
    try:
        envelope = json.loads(raw.decode("ascii"), object_pairs_hook=_unique_pairs)
        if type(envelope) is not dict or set(envelope) != {"payload", "signature"}:
            raise ValueError("Invalid envelope")
        if raw != canonical(envelope):
            raise ValueError("Noncanonical envelope")
        p, sig = envelope["payload"], envelope["signature"]
        if (type(p) is not dict or set(p) != FIELDS
                or type(p["version"]) is not int or p["version"] != 1
                or p["kind"] != "commandhq-development-update"
                or p["key_id"] != "update-fixture-v1" or p["channel"] != "development"
                or p["payload_kind"] != "inert-fixture"
                or type(p["sequence"]) is not int or not 1 <= p["sequence"] <= 1000
                or type(p["payload_size"]) is not int or not 1 <= p["payload_size"] <= MAX_PAYLOAD
                or not isinstance(p["payload_sha256"], str)
                or not re.fullmatch(r"[0-9a-f]{64}", p["payload_sha256"])
                or not isinstance(p["target"], str) or p["target"] not in TARGETS
                or type(p["not_before"]) is not int or type(p["expires_at"]) is not int
                or not 0 <= p["not_before"] < p["expires_at"] <= 4102444800
                or not isinstance(sig, str) or not re.fullmatch(r"[0-9a-f]{128}", sig)):
            raise ValueError("Invalid update claims")
    except (TypeError, UnicodeError, RecursionError) as exc:
        raise ValueError("Invalid update manifest") from exc
    try:
        from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    except (ImportError, OSError) as exc:
        raise ValueError("Update verifier unavailable") from exc
    try:
        Ed25519PublicKey.from_public_bytes(UPDATE_PUBLIC_KEY).verify(
            bytes.fromhex(sig), DOMAIN + canonical(p))
    except (InvalidSignature, UnsupportedAlgorithm, OSError) as exc:
        raise ValueError("Update signature refused") from exc
    instant = int(time.time()) if now is None else now
    if type(instant) is not int or not p["not_before"] <= instant < p["expires_at"]:
        raise ValueError("Update validity refused")
    if target not in TARGETS or p["target"] != target:
        raise ValueError("Update target refused")
    if p["sequence"] <= CURRENT_SEQUENCE:
        raise ValueError("Update not newer than fixture baseline")
    digest = hashlib.sha256(payload).hexdigest()
    if len(payload) != p["payload_size"] or not hmac.compare_digest(digest, p["payload_sha256"]):
        raise ValueError("Update payload mismatch")
    return {"version": 1, "state": "verified_fixture", "sequence": p["sequence"],
            "current_sequence": CURRENT_SEQUENCE, "target": target,
            "payload_size": len(payload), "payload_sha256": digest,
            "installation_allowed": False, "applied": False, "network_used": False,
            "authorizations_granted": False, "mode": "development-read-only"}


def read_local(path, maximum, check_path, regular_file):
    if not path.is_absolute() or ".." in path.parts:
        raise ValueError("Explicit absolute local path required")
    check_path(path)
    regular_file(path)
    before = path.lstat()

    def identity(s):
        return (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns, s.st_nlink)

    if not 1 <= before.st_size <= maximum:
        raise ValueError("Update input size refused")
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        opened = os.fstat(stream.fileno())
        if not stat.S_ISREG(opened.st_mode) or identity(opened) != identity(before):
            raise ValueError("Update input changed")
        raw = stream.read(maximum + 1)
        if len(raw) != before.st_size or identity(os.fstat(stream.fileno())) != identity(before):
            raise ValueError("Update input changed")
    check_path(path)
    regular_file(path)
    if identity(path.lstat()) != identity(before):
        raise ValueError("Update input changed")
    return raw
