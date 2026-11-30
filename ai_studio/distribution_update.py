"""Offline verification of signed inert development update fixtures.

No download, unpacking, install, migration, execution, or update state.
Independent update trust root; never a licence or an authorization.
"""
import hashlib
import hmac
import json
import os
import platform
import sysconfig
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
    if os.name == "nt":
        # CPython 3.10/3.11 platform.machine can consult environment variables
        # deliberately removed by the launcher. Use the compiled interpreter ABI.
        if sysconfig.get_platform() != "win-amd64":
            raise ValueError("Unsupported fixture architecture")
        return "windows-x86_64"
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


def _read_windows(path, maximum, check_path, regular_file):
    """Use actual NTFS file IDs, not mixed CRT/stat identities.

    Deny write/delete sharing while the input is open, reject final reparse
    points natively, and reopen the same path for a second identity check.
    This is still a cooperative local check, not an OS sandbox.
    """
    import ctypes as c
    from ctypes import wintypes as w
    import msvcrt
    from contextlib import contextmanager

    class INFO(c.Structure):
        _fields_ = [("attributes", w.DWORD), ("created", w.FILETIME),
                    ("accessed", w.FILETIME), ("written", w.FILETIME),
                    ("volume", w.DWORD), ("size_high", w.DWORD), ("size_low", w.DWORD),
                    ("links", w.DWORD), ("index_high", w.DWORD), ("index_low", w.DWORD)]

    k = c.WinDLL("kernel32", use_last_error=True)
    create = k.CreateFileW
    create.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, c.c_void_p, w.DWORD, w.DWORD, w.HANDLE]
    create.restype = w.HANDLE
    close = k.CloseHandle
    close.argtypes = [w.HANDLE]
    close.restype = w.BOOL
    info = k.GetFileInformationByHandle
    info.argtypes = [w.HANDLE, c.POINTER(INFO)]
    info.restype = w.BOOL
    kind = k.GetFileType
    kind.argtypes = [w.HANDLE]
    kind.restype = w.DWORD
    invalid = c.c_void_p(-1).value

    def snapshot(handle):
        data = INFO()
        if kind(handle) != 1 or not info(handle, c.byref(data)):
            raise ValueError("Update input is not a local disk file")
        if data.attributes & (0x10 | 0x400) or data.links != 1:
            raise ValueError("Linked or nonregular update input refused")
        size = (data.size_high << 32) | data.size_low
        if not 1 <= size <= maximum or not (data.index_high or data.index_low):
            raise ValueError("Update input size or identity refused")
        identity = (data.volume, data.index_high, data.index_low, size,
                    data.created.dwHighDateTime, data.created.dwLowDateTime,
                    data.written.dwHighDateTime, data.written.dwLowDateTime,
                    data.attributes, data.links)
        return identity, size

    @contextmanager
    def open_input():
        # GENERIC_READ, FILE_SHARE_READ only, OPEN_EXISTING,
        # FILE_FLAG_OPEN_REPARSE_POINT. No creation or write access.
        handle = create(str(path), 0x80000000, 1, None, 3, 0x00200000, None)
        if handle in (None, invalid):
            raise OSError("Update input open refused")
        try:
            yield handle
        finally:
            close(handle)

    with open_input() as first:
        initial, size = snapshot(first)
        # Duplicate the handle for the CRT stream; the original stays open,
        # holding its no-write/no-delete sharing restriction throughout.
        duplicate = k.DuplicateHandle
        duplicate.argtypes = [w.HANDLE, w.HANDLE, w.HANDLE, c.POINTER(w.HANDLE),
                              w.DWORD, w.BOOL, w.DWORD]
        duplicate.restype = w.BOOL
        process = k.GetCurrentProcess
        process.argtypes = []
        process.restype = w.HANDLE
        copy = w.HANDLE()
        if not duplicate(process(), first, process(), c.byref(copy), 0, False, 2):
            raise OSError("Update input handle duplication refused")
        try:
            fd = msvcrt.open_osfhandle(copy.value, os.O_RDONLY | os.O_BINARY)
        except Exception:
            close(copy)
            raise
        with os.fdopen(fd, "rb") as stream:
            raw = stream.read(maximum + 1)
        if len(raw) != size or snapshot(first)[0] != initial:
            raise ValueError("Update input changed")
        check_path(path)
        regular_file(path)
        with open_input() as second:
            if snapshot(second)[0] != initial or snapshot(first)[0] != initial:
                raise ValueError("Update input changed")
    return raw


def read_local(path, maximum, check_path, regular_file):
    if not path.is_absolute() or ".." in path.parts:
        raise ValueError("Explicit absolute local path required")
    check_path(path)
    regular_file(path)
    if os.name == "nt":
        return _read_windows(path, maximum, check_path, regular_file)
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
