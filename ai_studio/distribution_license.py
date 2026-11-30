"""Development-only Ed25519 licence reader. No entitlement is an authorization."""
import hashlib
import hmac
import json
import os
import re
import secrets
import time
from types import MappingProxyType

LICENSE_FILE = "license-development.json"
MAX_LICENSE_BYTES = 4096
DOMAIN = b"CommandHQ:F:development-license:v1\0"
# Public key of the ephemeral fixture signer, generated and discarded off-client.
# Not a commercial trust root. No private key or signing operation in the client.
FIXTURE_PUBLIC_KEY = bytes.fromhex("f198f454c6df59667490913d2fb39ce9498f95b1f42c9449fc41738b78bd305f")
EDITIONS = MappingProxyType({
    "demo-essential": ("socle",),
    "demo-studio": ("socle", "studio"),
    "demo-complete": ("socle", "studio", "creative", "automation", "business"),
})
_FIELDS = frozenset({"version", "kind", "key_id", "license_id", "edition", "modules", "not_before", "expires_at"})


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False).encode("ascii")


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate licence key")
        result[key] = value
    return result


def _result(state, edition=None, expires_at=None, modules=()):
    # No grant or authorization API; never treat an entitlement as an effect.
    return {"version": 1, "state": state, "edition": edition,
            "expires_at": expires_at, "declared_modules": list(modules),
            "effective_modules": [], "commercial_activation": False,
            "authorizations_granted": False, "export_license_gate": False,
            "mode": "development-read-only"}


def crypto_versions():
    try:
        import cryptography
        from cryptography.hazmat.backends.openssl.backend import backend
        return {"license_crypto": cryptography.__version__,
                "license_openssl": backend.openssl_version_text()}
    except (ImportError, OSError):
        return {"license_crypto": None, "license_openssl": None}


def evaluate(raw, now=None):
    """Validate a bounded canonical envelope and exact schema, signature, then time."""
    try:
        if not isinstance(raw, bytes) or not 1 <= len(raw) <= MAX_LICENSE_BYTES:
            raise ValueError("Invalid licence size")
        envelope = json.loads(raw.decode("ascii"), object_pairs_hook=_unique_pairs)
        if type(envelope) is not dict or set(envelope) != {"payload", "signature"}:
            raise ValueError("Invalid licence envelope")
        if raw not in (canonical(envelope), canonical(envelope) + b"\n"):
            raise ValueError("Noncanonical licence envelope")
        p, sig = envelope["payload"], envelope["signature"]
        if type(p) is not dict or set(p) != _FIELDS:
            raise ValueError("Invalid licence schema")
        if (type(p["version"]) is not int or p["version"] != 1
                or p["kind"] != "commandhq-development-license"
                or p["key_id"] != "fixture-v1"
                or not isinstance(p["license_id"], str)
                or not re.fullmatch(r"fixture-[a-z0-9-]{1,48}", p["license_id"])
                or not isinstance(p["edition"], str) or p["edition"] not in EDITIONS
                or type(p["modules"]) is not list
                or p["modules"] != list(EDITIONS[p["edition"]])
                or type(p["not_before"]) is not int or type(p["expires_at"]) is not int
                or not 0 <= p["not_before"] < p["expires_at"] <= 4102444800
                or not isinstance(sig, str) or not re.fullmatch(r"[0-9a-f]{128}", sig)):
            raise ValueError("Unknown or invalid licence claims")
    except (ValueError, TypeError, UnicodeError, RecursionError):
        return _result("invalid")
    try:
        from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    except (ImportError, OSError):
        return _result("unavailable")
    try:
        Ed25519PublicKey.from_public_bytes(FIXTURE_PUBLIC_KEY).verify(
            bytes.fromhex(sig), DOMAIN + canonical(p))
    except (InvalidSignature, ValueError):
        return _result("invalid")
    except (UnsupportedAlgorithm, OSError):
        return _result("unavailable")
    instant = int(time.time()) if now is None else now
    if type(instant) is not int or instant < 0:
        return _result("unavailable")
    if instant < p["not_before"]:
        return _result("not_yet_valid", p["edition"], p["expires_at"])
    if instant >= p["expires_at"]:
        return _result("expired", p["edition"], p["expires_at"])
    return _result("active_fixture", p["edition"], p["expires_at"], p["modules"])


def _private_regular(path, regular_file):
    regular_file(path)
    if os.name == "nt":
        from .distribution_acl import verify_private, current_sid
        verify_private(path, current_sid())


def _read_record(root, regular_file):
    path = root / LICENSE_FILE
    try:
        path.lstat()
    except FileNotFoundError:
        return None
    _private_regular(path, regular_file)
    with path.open("rb") as stream:
        return stream.read(MAX_LICENSE_BYTES + 1)


def read_status(root, regular_file):
    try:
        raw = _read_record(root, regular_file)
    except (OSError, ValueError):
        return _result("invalid")
    return _result("missing") if raw is None else evaluate(raw)


_SIGNED_STATES = frozenset({"active_fixture", "expired", "not_yet_valid"})


def _fingerprint(raw):
    return "absent" if raw is None else hashlib.sha256(raw).hexdigest()


def manage_fixture(root, regular_file, action, expected=None, candidate=None):
    """Offline fixture lifecycle. Caller holds the existing profile instance lock.

    No activation, network, signing, recovery of unknown records or arbitrary
    destination. Explicit CAS is cooperative, not protection from a hostile owner.
    """
    if action not in ("inspect", "install", "remove"):
        raise ValueError("Unknown fixture operation")
    raw = _read_record(root, regular_file)
    current = _result("missing") if raw is None else evaluate(raw)
    digest = _fingerprint(raw) if raw is None or len(raw) <= MAX_LICENSE_BYTES else None

    def report(status, fingerprint, changed):
        return {**status, "record_sha256": fingerprint, "changed": changed}

    if action == "inspect":
        if expected is not None or candidate is not None:
            raise ValueError("Unexpected inspection arguments")
        return report(current, digest, False)
    if not isinstance(expected, str) or not re.fullmatch(r"absent|[0-9a-f]{64}", expected):
        raise ValueError("Expected fixture fingerprint required")
    if digest is None or not hmac.compare_digest(digest, expected):
        raise ValueError("Fixture changed; inspect again")
    if raw is not None and current["state"] not in _SIGNED_STATES:
        raise ValueError("Unknown fixture retained")
    path = root / LICENSE_FILE
    if action == "remove":
        if candidate is not None or raw is None:
            raise ValueError("No signed fixture to remove")
        if _read_record(root, regular_file) != raw:
            raise ValueError("Fixture changed; inspect again")
        path.unlink()
        return report(_result("missing"), "absent", True)
    replacement = evaluate(candidate)
    if replacement["state"] not in _SIGNED_STATES:
        raise ValueError("Unverified fixture refused")
    if raw == candidate:
        return report(replacement, digest, False)
    temp = root / (".license-fixture-" + secrets.token_hex(16) + ".tmp")
    fd = os.open(temp, os.O_CREAT | os.O_EXCL | os.O_WRONLY |
                 getattr(os, "O_BINARY", 0), 0o600)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(candidate)
            stream.flush()
            os.fsync(stream.fileno())
        _private_regular(temp, regular_file)
        if _read_record(root, regular_file) != raw:
            raise ValueError("Fixture changed; inspect again")
        os.replace(temp, path)
    finally:
        if temp.exists():
            temp.unlink()
    return report(replacement, _fingerprint(candidate), True)
