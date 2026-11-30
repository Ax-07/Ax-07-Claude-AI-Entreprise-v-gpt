"""Development-only Ed25519 licence reader. No entitlement is an authorization."""
import json
import re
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


def read_status(root, regular_file):
    path = root / LICENSE_FILE
    try:
        path.lstat()
    except FileNotFoundError:
        return _result("missing")
    except OSError:
        return _result("unavailable")
    try:
        regular_file(path)
        import os
        if os.name == "nt":
            from .distribution_acl import verify_private, current_sid
            verify_private(path, current_sid())
        with path.open("rb") as stream:
            raw = stream.read(MAX_LICENSE_BYTES + 1)
    except (OSError, ValueError):
        return _result("invalid")
    return evaluate(raw)
