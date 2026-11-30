"""Development-only Ed25519 licence reader. No entitlement is an authorization."""
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
from types import MappingProxyType

LICENSE_FILE = "license-development.json"
MAX_LICENSE_BYTES = 4096
DOMAIN = b"CommandHQ:F:development-license:v1\0"
# Immutable development-only policy, signed by a separate ephemeral root.
# No policy input from the local profile, HTTP or CLI. Old policy versions
# cannot be replayed against this build. No production trust or signing key.
POLICY_DOMAIN = b"CommandHQ:F:fixture-trust-policy:v1\0"
POLICY_ROOT = bytes.fromhex("755731009665bc3469c864c2e72a63a461e1d7e80784ac063ccfdce84f6ad87e")
MIN_POLICY_SEQUENCE = 2
POLICY = b'{"payload":{"keys":{"fixture-v1":"f198f454c6df59667490913d2fb39ce9498f95b1f42c9449fc41738b78bd305f","fixture-v2":"eb8232d36115fdb0ed9d1348d48e40f1630ce1c99e8322463fc756041f1b316f"},"kind":"commandhq-fixture-trust-policy","preferred_key":"fixture-v2","revoked_ids":["fixture-revoked"],"sequence":2,"version":1},"signature":"1f2bc1a30b77fa1f5b1a835fea664a37c71abfd87dd9a4e54a02acc98723c1d50efb1bf8725dc57e765b0104a3c362889a78360a5eef8850c4e01bad4251410e"}'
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


def verify_policy(raw, minimum=MIN_POLICY_SEQUENCE):
    """Only the fixed root may authorize fixture key rotation or revocation."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    if not isinstance(raw, bytes) or not 1 <= len(raw) <= 4096:
        raise ValueError("Invalid fixture policy size")
    envelope = json.loads(raw.decode("ascii"), object_pairs_hook=_unique_pairs)
    if type(envelope) is not dict or set(envelope) != {"payload", "signature"} or raw != canonical(envelope):
        raise ValueError("Invalid fixture policy envelope")
    p, sig = envelope["payload"], envelope["signature"]
    if (type(p) is not dict or set(p) != {"version", "kind", "sequence", "preferred_key", "keys", "revoked_ids"}
            or type(p["version"]) is not int or p["version"] != 1
            or p["kind"] != "commandhq-fixture-trust-policy"
            or type(p["sequence"]) is not int or not minimum <= p["sequence"] <= 1000
            or type(p["keys"]) is not dict or not 1 <= len(p["keys"]) <= 8
            or not isinstance(p["preferred_key"], str) or p["preferred_key"] not in p["keys"]
            or type(p["revoked_ids"]) is not list or len(p["revoked_ids"]) > 64
            or not isinstance(sig, str) or not re.fullmatch(r"[0-9a-f]{128}", sig)):
        raise ValueError("Invalid fixture policy schema")
    for kid, key in p["keys"].items():
        if not re.fullmatch(r"fixture-v[1-9][0-9]{0,2}", kid) or not isinstance(key, str) or not re.fullmatch(r"[0-9a-f]{64}", key):
            raise ValueError("Invalid fixture key")
    if any(not isinstance(i, str) or not re.fullmatch(r"fixture-[a-z0-9-]{1,48}", i) for i in p["revoked_ids"]):
        raise ValueError("Invalid fixture revocation")
    if p["revoked_ids"] != sorted(set(p["revoked_ids"])):
        raise ValueError("Noncanonical fixture revocations")
    Ed25519PublicKey.from_public_bytes(POLICY_ROOT).verify(bytes.fromhex(sig), POLICY_DOMAIN + canonical(p))
    return p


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
                or not isinstance(p["key_id"], str) or not re.fullmatch(r"fixture-v[1-9][0-9]{0,2}", p["key_id"])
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
        policy = verify_policy(POLICY)
    except (InvalidSignature, ValueError, TypeError, UnicodeError, RecursionError, UnsupportedAlgorithm, OSError):
        return _result("unavailable")
    if p["key_id"] not in policy["keys"]:
        return _result("invalid")
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(policy["keys"][p["key_id"]])).verify(
            bytes.fromhex(sig), DOMAIN + canonical(p))
    except (InvalidSignature, ValueError):
        return _result("invalid")
    except (UnsupportedAlgorithm, OSError):
        return _result("unavailable")
    if p["license_id"] in policy["revoked_ids"]:
        return _result("revoked", p["edition"], p["expires_at"])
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


def read_status(root, regular_file, clock=None):
    try:
        raw = _read_record(root, regular_file)
    except (OSError, ValueError):
        return _result("invalid")
    status = _result("missing") if raw is None else evaluate(raw)
    return _clock_status(status, clock)


_SIGNED_STATES = frozenset({"active_fixture", "expired", "not_yet_valid", "revoked"})


def _clock_status(status, clock):
    if (status["state"] in _SIGNED_STATES - {"revoked"} and clock is not None
            and not clock.check()):
        return _result("clock_untrusted", status["edition"], status["expires_at"])
    return status


CLOCK_FILE = "license-clock-development.json"
CLOCK_TOLERANCE = 5
CLOCK_INTERVAL = 30


class FixtureClock:
    """Cooperative wall-clock high-water, not a trusted time service.

    Caller owns the existing instance lock. HTTP status only checks memory;
    desktop main thread checkpoints at start, every 30s and clean stop.
    A corrupt record is retained. A local owner can delete/replace this file;
    deletion, binary downgrade and time spent offline cannot be prevented here.
    """
    def __init__(self, root, regular_file, wall=None, monotonic=None):
        self.root = root
        self.path = root / CLOCK_FILE
        self.regular_file = regular_file
        self.wall = wall or time.time
        self.monotonic = monotonic or time.monotonic
        self.lock = threading.RLock()
        self.blocked = False
        self.high = 0
        self.last = None
        self.last_checkpoint = None
        try:
            self.saved = self._read()
            if self.saved is not None:
                obj = json.loads(self.saved.decode("ascii"), object_pairs_hook=_unique_pairs)
                if (type(obj) is not dict or set(obj) != {"version", "high_water"}
                        or type(obj["version"]) is not int or obj["version"] != 1
                        or type(obj["high_water"]) is not int
                        or not 0 <= obj["high_water"] <= 4102444800
                        or self.saved != canonical(obj) + b"\n"):
                    raise ValueError("Unknown clock record")
                self.high = obj["high_water"]
        except (OSError, ValueError, UnicodeError, RecursionError):
            self.blocked = True

    def _read(self):
        try:
            self.path.lstat()
        except FileNotFoundError:
            return None
        _private_regular(self.path, self.regular_file)
        with self.path.open("rb") as stream:
            return stream.read(257)

    def check(self):
        with self.lock:
            if self.blocked:
                return False
            try:
                now, mono = int(self.wall()), self.monotonic()
                if not 0 <= now <= 4102444800 or now + CLOCK_TOLERANCE < self.high:
                    raise ValueError("Wall clock rollback")
                if self.last is not None:
                    previous_wall, previous_mono = self.last
                    if mono < previous_mono or now + CLOCK_TOLERANCE < previous_wall + mono - previous_mono:
                        raise ValueError("Wall clock diverged from monotonic")
                # Keep the original anchor so repeated small backwards changes
                # cannot reset the monotonic comparison. A forward jump raises
                # the anchor/high water conservatively.
                if self.last is None or now > self.last[0] + mono - self.last[1]:
                    self.last = (now, mono)
                self.high = max(self.high, now)
                return True
            except (ValueError, TypeError, OverflowError, OSError):
                self.blocked = True
                return False

    def checkpoint(self, force=False):
        with self.lock:
            if not self.check():
                return False
            mono = self.monotonic()
            if not force and self.last_checkpoint is not None and mono - self.last_checkpoint < CLOCK_INTERVAL:
                return True
            temp = None
            try:
                if self._read() != self.saved:
                    raise ValueError("Clock record changed")
                value = canonical({"version": 1, "high_water": self.high}) + b"\n"
                if value != self.saved:
                    temp = self.root / (".license-clock-" + secrets.token_hex(16) + ".tmp")
                    fd = os.open(temp, os.O_CREAT | os.O_EXCL | os.O_WRONLY |
                                 getattr(os, "O_BINARY", 0), 0o600)
                    with os.fdopen(fd, "wb") as stream:
                        stream.write(value)
                        stream.flush()
                        os.fsync(stream.fileno())
                    _private_regular(temp, self.regular_file)
                    if self._read() != self.saved:
                        raise ValueError("Clock record changed")
                    os.replace(temp, self.path)
                    self.saved = value
                self.last_checkpoint = mono
                return True
            except (OSError, ValueError):
                self.blocked = True
                return False
            finally:
                if temp is not None:
                    try:
                        temp.unlink(missing_ok=True)
                    except OSError:
                        self.blocked = True


def _fingerprint(raw):
    return "absent" if raw is None else hashlib.sha256(raw).hexdigest()


def manage_fixture(root, regular_file, action, expected=None, candidate=None, clock=None):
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
        return {**_clock_status(status, clock), "record_sha256": fingerprint, "changed": changed}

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
    if replacement["state"] not in _SIGNED_STATES - {"revoked"}:
        raise ValueError("Unverified or revoked fixture refused")
    if clock is not None and not clock.check():
        raise ValueError("Untrusted clock; fixture retained")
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
