"""Development distribution: isolated local read-only dashboard, no engine."""
from __future__ import annotations

import argparse
import errno
import copy
import json
import hmac
import secrets
import stat
import sqlite3
import re
import subprocess
import time
import os
import platform
import shutil
import sys
import threading
import signal
import urllib.request
import webbrowser
from contextlib import contextmanager
from http.server import ThreadingHTTPServer
from pathlib import Path, PureWindowsPath
from urllib.parse import urlsplit, parse_qs
from http.cookies import SimpleCookie, CookieError

MARKER = ".commandhq-development-v1"
MARKER_DATA = b"commandhq-distribution-development-v1\n"


def resource_root():
    return Path(__file__).resolve().parent.parent


def default_home():
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA")
        if not base:
            raise ValueError("LOCALAPPDATA unavailable")
        return Path(base) / "CommandHQ-Development"
    base = os.environ.get("XDG_DATA_HOME")
    return (Path(base) if base else Path.home() / ".local" / "share") / "commandhq-development"


def _linked(p):
    try:
        s = p.lstat()
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(s.st_mode) or bool(getattr(s, "st_file_attributes", 0) & 0x400)


def validate_windows_path(p):
    """Validate lexical Windows names before touching the filesystem."""
    p = PureWindowsPath(p)
    if not p.is_absolute() or not re.fullmatch(r"[A-Za-z]:", p.drive):
        raise ValueError("Local drive required")
    for part in p.parts[1:]:
        # Win32 also ignores spaces before a device's extension.
        stem = part.split(".", 1)[0].rstrip(" ").upper()
        if (part.endswith((" ", ".")) or any(ord(ch) < 32 or ch in '<>:"|?*' for ch in part)
                or re.fullmatch(r"CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|COM[1-9¹²³]|LPT[1-9¹²³]", stem)):
            raise ValueError("Unsafe Windows path component")


def _check_path(p):
    if os.name == "nt":
        validate_windows_path(p)
    for part in (p, *p.parents):
        if _linked(part):
            raise ValueError("Linked data path refused")


def _regular(p):
    s = p.lstat()
    if _linked(p) or not stat.S_ISREG(s.st_mode) or s.st_nlink != 1:
        raise ValueError("Non-private regular file refused")


def _scan(root):
    if os.name == "nt":
        from . import distribution_acl as acl
        sid = acl.current_sid()
        acl.verify_private(root, sid, root=True)
    def fail(err):
        raise err
    for folder, dirs, files in os.walk(root, topdown=True, followlinks=False, onerror=fail):
        for name in dirs + files:
            p = Path(folder) / name
            if _linked(p):
                raise ValueError("Linked data entry refused")
            if name in files:
                _regular(p)
            if os.name == "nt":
                acl.verify_private(p, sid)


def prepare_home(home, program=None):
    raw = Path(home)
    if not raw.is_absolute() or ".." in raw.parts:
        raise ValueError("Absolute normalized data path required")
    _check_path(raw)
    root = raw.resolve()
    program = Path(program or resource_root()).resolve()
    executable_dir = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else program
    for protected in (program, executable_dir):
        if root == protected or root in protected.parents or protected in root.parents:
            raise ValueError("Program and data must not overlap")
    if os.name == "nt":
        from . import distribution_acl as acl
        if not root.exists():
            root.parent.mkdir(parents=True, exist_ok=True)
            _check_path(root)
            acl.create_private_root(root)
        _check_path(root)
        acl.verify_private(root, acl.current_sid(), root=True)
    else:
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        _check_path(root)
    if os.name != "nt" and (root.stat().st_uid != os.getuid() or root.stat().st_mode & 0o077):
        raise ValueError("Private data directory required")
    marker = root / MARKER
    if not marker.exists():
        if any(root.iterdir()):
            raise ValueError("Existing unmarked directory refused")
        with marker.open("xb") as f:
            f.write(MARKER_DATA)
            f.flush()
            os.fsync(f.fileno())
    _regular(marker)
    if marker.read_bytes() != MARKER_DATA:
        raise ValueError("Unknown data directory")
    _scan(root)
    return root


class InstanceBusy(OSError):
    """Only a native lock-contention error, not arbitrary filesystem failure."""


@contextmanager
def instance_lock(root, name="instance.lock"):
    if name not in ("instance.lock", "desktop-reopen.lock"):
        raise ValueError("Unknown lock name")
    path = root / name
    if _linked(path):
        raise ValueError("Linked lock refused")
    if path.exists():
        _regular(path)
    flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    fd = os.open(path, flags, 0o600)
    with os.fdopen(fd, "r+b", buffering=0) as f:
        _regular(path)
        s = os.fstat(f.fileno())
        if s.st_nlink != 1 or not stat.S_ISREG(s.st_mode):
            raise ValueError("Invalid lock")
        # Lock a byte even beyond EOF; both platforms support this. No
        # writes before acquisition, no unlink/replace of the lock inode.
        f.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno in {errno.EACCES, errno.EAGAIN, errno.EDEADLK, errno.EWOULDBLOCK}:
                raise InstanceBusy("Instance lock held") from None
            raise
        try:
            if name == "desktop-reopen.lock":
                if os.name == "nt":
                    from . import distribution_acl as acl
                    acl.verify_private(path, acl.current_sid())
                elif s.st_uid != os.getuid() or s.st_mode & 0o077:
                    raise ValueError("Private reopen channel required")
            if os.fstat(f.fileno()).st_size == 0:
                f.write(b"\0")
            yield f
        finally:
            f.seek(0)
            if os.name == "nt":
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(f.fileno(), fcntl.LOCK_UN)


# Only OS/runtime/desktop discovery variables; no API keys, proxy settings,
# provider configuration, Python path overrides or custom browser command.
# Called only by the dedicated entry point, never by the legacy CLI.
ENV_ALLOW = frozenset({
    "PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "COMSPEC",
    "TEMP", "TMP", "TMPDIR", "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA",
    "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMDATA", "NUMBER_OF_PROCESSORS",
    "LANG", "LC_ALL", "LC_CTYPE", "DISPLAY", "WAYLAND_DISPLAY",
    "XDG_DATA_HOME", "XDG_CONFIG_HOME", "XDG_RUNTIME_DIR", "XDG_CURRENT_DESKTOP",
    "DBUS_SESSION_BUS_ADDRESS", "DESKTOP_SESSION", "SESSIONNAME",
})


def isolated_environment(source):
    return {k: v for k, v in source.items() if k.upper() in ENV_ALLOW}


def isolate_process_environment():
    clean = isolated_environment(os.environ)
    os.environ.clear()
    os.environ.update(clean)


def memory_bytes():
    try:
        if os.name == "nt":
            import ctypes
            class Memory(ctypes.Structure):
                _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
                    (k, ctypes.c_ulonglong) for k in ("total", "available", "page_total",
                    "page_available", "virtual_total", "virtual_available", "extended")]
            m = Memory()
            m.length = ctypes.sizeof(m)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
                return {"total": int(m.total), "available": int(m.available)}
        elif sys.platform.startswith("linux"):
            values = {}
            with open("/proc/meminfo", encoding="ascii") as f:
                for line in f:
                    key, _, val = line.partition(":")
                    if key in {"MemTotal", "MemAvailable"}:
                        values[key] = int(val.split()[0]) * 1024
            return {"total": values.get("MemTotal"), "available": values.get("MemAvailable")}
    except (OSError, ValueError, AttributeError):
        pass
    return {"total": None, "available": None}


ENCODERS = frozenset({"libx264", "libx265", "h264_nvenc", "hevc_nvenc",
                      "h264_qsv", "hevc_qsv", "h264_amf", "hevc_amf", "libvpx-vp9", "aac"})


def probe_encoders(path):
    """Explicit local CLI opt-in only. Trust of the chosen binary is the caller's responsibility."""
    p = Path(path)
    if not p.is_absolute() or ".." in p.parts:
        raise ValueError("Absolute FFmpeg binary required")
    _check_path(p)
    _regular(p)
    if p.name.lower() not in ("ffmpeg", "ffmpeg.exe"):
        raise ValueError("FFmpeg binary required")
    # No media, URLs or caller-controlled arguments; no inherited provider secrets.
    result = subprocess.run([str(p), "-hide_banner", "-encoders"],
                            capture_output=True, timeout=10, check=True,
                            env=isolated_environment(os.environ), cwd=str(p.parent))
    if len(result.stdout) > 1024 * 1024:
        raise ValueError("Unexpected encoder output")
    found = set()
    for line in result.stdout.decode("utf-8", "replace").splitlines():
        fields = line.split()
        if len(fields) >= 2 and re.fullmatch(r"[VAS][A-Z.]{5}", fields[0]):
            found.add(fields[1])
    return {"status": "reported-by-explicit-binary", "encoders": sorted(found & ENCODERS),
            "hardware_execution_verified": False}


def windows_ucrt_from_system():
    """Observe the loaded UCRT without accepting an arbitrary library path."""
    if os.name != "nt":
        return None
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    get_handle = kernel.GetModuleHandleW
    get_handle.argtypes = [wintypes.LPCWSTR]
    get_handle.restype = wintypes.HMODULE
    handle = get_handle("ucrtbase.dll")
    if not handle:
        return False
    get_name = kernel.GetModuleFileNameW
    get_name.argtypes = [wintypes.HMODULE, wintypes.LPWSTR, wintypes.DWORD]
    get_name.restype = wintypes.DWORD
    path = ctypes.create_unicode_buffer(32768)
    count = get_name(handle, path, len(path))
    system = ctypes.create_unicode_buffer(32768)
    size = kernel.GetSystemDirectoryW(system, len(system))
    if not count or count >= len(path) or not size or size >= len(system):
        return False
    return Path(path.value).resolve().parent == Path(system.value).resolve()


def diagnostics(root):
    """No executable runs, network, GPU probes, paths or secret values."""
    import ssl, sqlite3, zlib, pyexpat
    from .distribution_license import crypto_versions
    return {
        "runtime_versions": {"python": platform.python_version(), "openssl": ssl.OPENSSL_VERSION,
                             "sqlite": sqlite3.sqlite_version, "zlib": zlib.ZLIB_RUNTIME_VERSION,
                             "zlib_ng": getattr(zlib, "ZLIBNG_VERSION", None),
                             "expat": pyexpat.EXPAT_VERSION, **crypto_versions()},
        "os": platform.system(), "architecture": platform.machine(),
        "windows_ucrt_from_system": windows_ucrt_from_system(),
        "cpu_count": os.cpu_count(), "memory_bytes": memory_bytes(),
        "disk_free_bytes": shutil.disk_usage(root).free,
        "ffmpeg_present": bool(shutil.which("ffmpeg")),
        "ffprobe_present": bool(shutil.which("ffprobe")),
        "encoders": {"status": "not-probed", "hardware_execution_verified": False},
        "gpu_required": False, "local_ai_enabled": False,
        "external_operations_enabled": False, "mode": "development-read-only",
    }


# No direct delegation to legacy HTTP dispatch: only audited read functions.
READ_ROUTES = frozenset({
    "/api/status", "/api/agents", "/api/objectives", "/api/costs",
    "/api/queue", "/api/tasks", "/api/map", "/api/distribution/diagnostic",
})
STATIC_ROUTES = frozenset({"/", "/carte.json", "/carte.svg"})
BOOT_PAGE = b"""<!doctype html><html lang="fr"><meta charset="utf-8">
<title>Command HQ - connexion locale</title><p id="message">Connexion locale...</p>
<script>
(async () => {
 const key = location.hash.slice(1);
 history.replaceState(null, "", "/");
 if (!key) { document.querySelector("#message").textContent = "Rouvrez Command HQ depuis son lanceur."; return; }
 try {
 const r = await fetch("/session", {method:"POST", headers:{"Content-Type":"application/json","X-CommandHQ-Bootstrap":"1"}, body:JSON.stringify({token:key})});
 if (r.ok) location.replace("/");
 else document.querySelector("#message").textContent="Session refusee ou expiree.";
 } catch (_) { document.querySelector("#message").textContent="Connexion locale impossible."; }
})();
</script></html>"""


class Session:
    def __init__(self):
        self.bootstrap = secrets.token_urlsafe(32)
        self.token = secrets.token_urlsafe(32)
        self.started = time.monotonic()
        self.expiry = None
        self.lock = threading.Lock()

    def reissue(self):
        with self.lock:
            self.bootstrap = secrets.token_urlsafe(32)
            self.started = time.monotonic()
            return self.bootstrap

    def exchange(self, candidate):
        return self.exchange_token(candidate) is not None

    def exchange_token(self, candidate):
        with self.lock:
            if (self.bootstrap is None or time.monotonic() - self.started > 120
                    or not isinstance(candidate, str) or not candidate.isascii()
                    or not hmac.compare_digest(self.bootstrap, candidate)):
                return None
            self.bootstrap = None
            self.token = secrets.token_urlsafe(32)
            self.expiry = time.monotonic() + 8 * 3600
            return self.token

    def valid(self, candidate):
        with self.lock:
            return (self.expiry is not None and time.monotonic() < self.expiry
                    and isinstance(candidate, str) and candidate.isascii()
                    and hmac.compare_digest(self.token, candidate))


def create_server(root, port=0, lifecycle=None, licence_clock=None):
    from .config import Config, DEFAULTS
    from .distribution_db import initialize_fixture, QueryDB
    from . import server as legacy

    data = copy.deepcopy(DEFAULTS)
    data["company"]["name"] = "Command HQ — développement"
    data["provider"] = "anthropic"
    data["budget"].update(daily_usd=0, monthly_usd=0, per_task_usd=0, web_searches_per_day=0)
    data["server_tools"]["web_search"]["enabled"] = False
    data["server_tools"]["web_fetch"]["enabled"] = False
    data["notifications"]["windows"] = False
    cfg = Config(data, root)
    cfg.ensure_dirs()
    initialize_fixture(cfg.db_path)
    session = Session()
    base = legacy.make_handler(cfg)
    from .distribution_desktop import DESKTOP_PAGE
    from .distribution_setup import SetupState, SETUP_PAGE, SETUP_REQUEST
    from .distribution_license import read_status as licence_status
    from .distribution_support import SUPPORT_PAGE, support_report, support_diagnostic
    setup = SetupState(root, _regular) if lifecycle is not None else None
    setup_routes = frozenset({"/setup", "/api/distribution/setup"})
    licence_routes = frozenset({"/api/distribution/license", "/api/distribution/export"})
    support_routes = frozenset({"/support", "/api/distribution/support", "/api/distribution/support/diagnostic"})
    desktop_routes = (frozenset({"/desktop", "/api/distribution/lifecycle"}) | setup_routes | licence_routes | support_routes
                      if lifecycle is not None else frozenset())

    class Handler(base):
        def setup(self):
            super().setup()
            self.connection.settimeout(10)

        def send_header(self, keyword, value):
            if keyword.lower() == "content-security-policy":
                value = ("default-src 'self'; script-src 'self' 'unsafe-inline'; "
                         "style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                         "font-src 'self'; connect-src 'self'; frame-ancestors 'none'; "
                         "object-src 'none'; base-uri 'none'; form-action 'none'")
            super().send_header(keyword, value)

        def _session_valid(self):
            try:
                cookies = SimpleCookie(self.headers.get("Cookie", ""))
                item = cookies.get(self.server.cookie_name)
                return session.valid(item.value if item else None)
            except CookieError:
                return False

        def _bootstrap(self):
            if (self.headers.get("Origin") != self.server.origin
                    or self.headers.get("X-CommandHQ-Bootstrap") != "1"
                    or self.headers.get("Content-Type") != "application/json"
                    or self.headers.get("Transfer-Encoding") is not None
                    or len(self.headers.get_all("Content-Length", [])) != 1):
                return self._send(403, {"error": "Bootstrap refused"})
            try:
                n = int(self.headers["Content-Length"])
                if not 1 <= n <= 256:
                    raise ValueError()
                payload = json.loads(self.rfile.read(n))
                if not isinstance(payload, dict) or set(payload) != {"token"}:
                    raise ValueError()
            except (ValueError, UnicodeError):
                return self._send(400, {"error": "Invalid bootstrap"})
            token = session.exchange_token(payload["token"])
            if token is None:
                return self._send(403, {"error": "Bootstrap refused"})
            self.send_response(204)
            self.send_header("Set-Cookie", self.server.cookie_name + "=" + token +
                             "; Path=/; HttpOnly; SameSite=Strict; Max-Age=28800")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def _dispatch(self, method):
            if self.headers.get_all("Host") != [self.server.host_header]:
                return self._send(403, {"error": "Host refused"})
            try:
                url = urlsplit(self.path)
            except ValueError:
                return self._send(400, {"error": "Invalid URL"})
            if url.scheme or url.netloc or not self.path.startswith("/") or self.path.startswith("//"):
                return self._send(403, {"error": "Invalid target"})
            path = url.path
            if (len(self.path) > 2048 or self.headers.get("Transfer-Encoding") is not None
                    or self.headers.get("Content-Encoding") not in (None, "identity")
                    or (method == "GET" and self.headers.get("Content-Length", "0") != "0")):
                return self._send(400, {"error": "Unsupported request encoding or size"})
            if method == "POST" and path == "/session" and not url.query:
                return self._bootstrap()
            if lifecycle is not None and method == "GET" and path == "/connect" and not url.query:
                # A dedicated public bootstrap page also works with a pre-existing
                # session cookie; it exposes no data or secret without the fragment.
                page = BOOT_PAGE.replace(b'location.replace("/")', b'location.replace("/desktop")')
                return self._send(200, page, "text/html; charset=utf-8")
            if lifecycle is not None and method == "POST" and path == "/api/distribution/stop" and not url.query:
                if (not self._session_valid()
                        or self.headers.get_all("Origin") != [self.server.origin]
                        or self.headers.get_all("X-CommandHQ-Control") != ["stop"]
                        or self.headers.get_all("Content-Length", []) != ["0"]):
                    return self._send(403, {"error": "Desktop control refused"})
                self._send(202, {"state": "stopping"})
                lifecycle.stop_requested.set()
                return
            if setup is not None and path in (setup_routes | licence_routes | support_routes) and url.query:
                return self._send(403, {"error": "Desktop target refused"})
            if setup is not None and method == "POST" and path == "/api/distribution/setup":
                if (not self._session_valid()
                        or self.headers.get_all("Origin") != [self.server.origin]
                        or self.headers.get_all("X-CommandHQ-Control") != ["setup-confirm"]):
                    return self._send(403, {"error": "Setup confirmation refused"})
                if lifecycle.stop_requested.is_set():
                    return self._send(409, {"error": "Instance stopping"})
                if (self.headers.get_all("Content-Type") != ["application/json"]
                        or self.headers.get_all("Content-Length") != [str(len(SETUP_REQUEST))]
                        or self.rfile.read(len(SETUP_REQUEST)) != SETUP_REQUEST):
                    return self._send(400, {"error": "Unknown setup confirmation"})
                try:
                    return self._send(200, setup.confirm())
                except (OSError, ValueError):
                    return self._send(409, {"error": "Setup record unavailable; retained"})
            if method != "GET" or path not in READ_ROUTES | STATIC_ROUTES | desktop_routes:
                return self._send(403, {"error": "Development build: operation disabled"})
            if not self._session_valid():
                if path == "/" and not url.query:
                    page = BOOT_PAGE if lifecycle is None else BOOT_PAGE.replace(b'location.replace("/")', b'location.replace("/desktop")')
                    return self._send(200, page, "text/html; charset=utf-8")
                return self._send(401, {"error": "Local session required"})
            if path in desktop_routes and path != "/api/distribution/export":
                if path == "/support":
                    return self._send(200, SUPPORT_PAGE, "text/html; charset=utf-8")
                if path == "/api/distribution/support/diagnostic":
                    try:
                        value = diagnostics(root)
                    except (OSError, ValueError):
                        value = None
                    return self._send(200, support_diagnostic(value))
                if path == "/api/distribution/support":
                    try:
                        setup_status = setup.status()
                    except (OSError, ValueError):
                        setup_status = None
                    return self._send(200, support_report(lifecycle.status(), setup_status,
                                                         licence_status(root, _regular, licence_clock)))
                if path == "/api/distribution/license":
                    return self._send(200, licence_status(root, _regular, licence_clock))
                if path == "/desktop":
                    return self._send(200, DESKTOP_PAGE, "text/html; charset=utf-8")
                if path == "/setup":
                    return self._send(200, SETUP_PAGE, "text/html; charset=utf-8")
                if path == "/api/distribution/setup":
                    try:
                        return self._send(200, setup.status())
                    except (OSError, ValueError):
                        return self._send(409, {"error": "Setup record unavailable; retained"})
                return self._send(200, lifecycle.status())
            if path in STATIC_ROUTES:
                return self._static(path)
            if path == "/api/distribution/diagnostic":
                return self._send(200, diagnostics(root))
            funcs = {"/api/status": legacy.status, "/api/agents": legacy.agents,
                     "/api/objectives": legacy.objectives, "/api/costs": legacy.costs,
                     "/api/queue": legacy.queue, "/api/map": legacy.map_settings}
            try:
                db = QueryDB(cfg.db_path)
            except (OSError, ValueError, sqlite3.DatabaseError):
                return self._send(503, {"error": "Development fixture unavailable; data retained"})
            try:
                if path == "/api/distribution/export":
                    # No licence predicate; audited read projections and sealed QueryDB only.
                    tasks = legacy.tasks(cfg, db, "", "", 200)
                    result = {"version": 1, "kind": "development-dashboard-export",
                              "objectives": legacy.objectives(cfg, db), "tasks": tasks,
                              "task_limit": 200,
                              "tasks_truncated": db.one("SELECT COUNT(*) FROM tasks")[0] > len(tasks)}
                    encoded = json.dumps(result, ensure_ascii=False, allow_nan=False).encode("utf-8")
                    if len(encoded) > 2 * 1024 * 1024:
                        return self._send(413, {"error": "Development export too large"})
                    return self._send(200, encoded, "application/json; charset=utf-8")
                if path == "/api/tasks":
                    q = parse_qs(url.query, max_num_fields=8)
                    if set(q) - {"status", "agent", "limit"} or any(len(v) != 1 or len(v[0]) > 128 for v in q.values()):
                        raise ValueError("Invalid task filters")
                    result = legacy.tasks(cfg, db, q.get("status", [""])[0],
                                          q.get("agent", [""])[0], int(q.get("limit", ["50"])[0]))
                else:
                    result = funcs[path](cfg, db)
                if path == "/api/status":
                    result["provider"] = "disabled"
                    result["web_search"] = None
                    result["stripe"] = False
                    result["models"] = {"default": "disabled", "strong": "disabled"}
                elif path == "/api/agents":
                    for agent in result:
                        agent["model"] = "disabled"
                        agent["web_search"] = False
                        agent["granted_tools"] = []
                return self._send(200, result)
            except (ValueError, TypeError):
                return self._send(400, {"error": "Invalid request"})
            except sqlite3.DatabaseError:
                return self._send(503, {"error": "Development fixture query refused"})
            finally:
                db.conn.close()

    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    srv.host_header = "127.0.0.1:%d" % srv.server_port
    srv.origin = "http://" + srv.host_header
    srv.cookie_name = "commandhq_dev_%d" % srv.server_port
    srv.bootstrap_url = srv.origin + ("/connect#" if lifecycle is not None else "/#") + session.bootstrap
    srv.reopen_url = lambda: srv.origin + "/connect#" + session.reissue()
    return srv, cfg


def smoke(root):
    from urllib.error import HTTPError
    from http.cookiejar import CookieJar
    srv, cfg = create_server(root)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    base = srv.origin
    client = urllib.request.build_opener(urllib.request.ProxyHandler({}),
        urllib.request.HTTPCookieProcessor(CookieJar()))
    try:
        def refused(path, status, data=None, headers=None):
            try:
                client.open(urllib.request.Request(base + path, data=data,
                            headers=headers or {}), timeout=10)
            except HTTPError as exc:
                code = exc.code
                exc.close()
                if code == status:
                    return
                raise RuntimeError("Unexpected refusal code") from None
            raise RuntimeError("Unexpected allowed request")
        refused("/api/status", 401)
        refused("/carte.svg", 401)
        payload = json.dumps({"token": srv.bootstrap_url.split("#")[1]}).encode()
        hdr = {"Origin": base, "X-CommandHQ-Bootstrap": "1", "Content-Type": "application/json"}
        refused("/session", 403, payload, {**hdr, "Origin": "http://example.invalid"})
        with client.open(urllib.request.Request(base + "/session", data=payload, headers=hdr), timeout=10) as response:
            if response.status != 204 or "HttpOnly" not in response.headers["Set-Cookie"]:
                raise RuntimeError("Session bootstrap failed")
        refused("/session", 403, payload, hdr)
        with client.open(base + "/", timeout=10) as response:
            if b"<html" not in response.read().lower() or "https:" in response.headers["Content-Security-Policy"]:
                raise RuntimeError("Missing or nonlocal dashboard")
        with client.open(base + "/api/status", timeout=10) as response:
            result = json.load(response)
            if result["budget"]["day_limit"] != 0 or result["provider"] != "disabled":
                raise RuntimeError("Unsafe status")
        for path in ("/api/agents", "/api/objectives", "/api/costs", "/api/queue",
                     "/api/tasks?limit=10", "/api/map", "/api/distribution/diagnostic"):
            with client.open(base + path, timeout=10) as response:
                json.load(response)
        with client.open(base + "/api/tasks?status=x%27%20OR%201%3D1", timeout=10) as response:
            if json.load(response) != []:
                raise RuntimeError("SQL parameters changed query structure")
        refused("/api/tasks?limit=10&limit=20", 400)
        refused("/session", 400, b"fixture", {"Content-Encoding": "gzip"})
        refused("/api/upload", 403, b"<fixture/>", {"Content-Type": "application/xml"})
        refused("/api/chat", 403, b"{}")
        refused("/setup", 403)
        refused("/api/distribution/setup", 403)
        refused("/api/distribution/setup", 403, b"{}")
        refused("/api/distribution/license", 403)
        refused("/api/distribution/export", 403)
        refused("/api/distribution/license", 403, b"{}")
        refused("/api/local-ai", 403)
        refused("/api/integrations", 403)
        refused("/index.html", 403)
        if (root / "data/cle-tableau-de-bord.txt").exists():
            raise RuntimeError("Persistent legacy key created")
        print("COMMANDHQ DEVELOPMENT SMOKE OK")
    finally:
        srv.shutdown()
        thread.join(timeout=10)
        srv.server_close()


def run_desktop(root, args):
    from .distribution_desktop import DesktopLifecycle, ReopenChannel
    lifecycle = DesktopLifecycle(root, _regular)
    channel = ReopenChannel(root, instance_lock, InstanceBusy)
    can_reopen = args.ci_browser_pipe or not args.no_browser
    from .distribution_license import FixtureClock
    clock = FixtureClock(root, _regular)
    clock.checkpoint(force=True)
    srv, _ = create_server(root, lifecycle=lifecycle, licence_clock=clock)
    worker = threading.Thread(target=srv.serve_forever, daemon=True)
    native_reopen = threading.Event()
    tray = None
    native_recipe = args.ci_native_tray
    old_handlers = {}
    started = False
    orderly = False

    def request_shutdown(signum, frame):
        # The main thread owns shutdown. Avoid signal-time lock acquisition.
        raise KeyboardInterrupt

    try:
        if threading.current_thread() is threading.main_thread():
            for sig in (signal.SIGTERM, getattr(signal, "SIGBREAK", None)):
                if sig is not None:
                    old_handlers[sig] = signal.signal(sig, request_shutdown)
        lifecycle.record("running")
        worker.start()
        started = True
        channel.reset(can_reopen)
        if args.ci_browser_pipe:
            print(srv.bootstrap_url, flush=True)
        else:
            print("Command HQ: " + ("recovered after unexpected stop" if lifecycle.recovered else "local instance ready")
                  + "; read-only; Ctrl+C to stop.", flush=True)
            print("Local launcher (requires existing session): " + srv.origin + "/desktop", flush=True)
            if not args.no_browser and not webbrowser.open(srv.bootstrap_url):
                orderly = True
                print("Command HQ: browser unavailable; instance stopped.", file=sys.stderr)
                return 1
        if os.name == "nt" and (not args.no_browser or native_recipe):
            from .distribution_tray import WindowsTray
            tray = WindowsTray(native_reopen, lifecycle.stop_requested, lifecycle.recovered)
            if not tray.start():
                print("Command HQ: native notification area unavailable; browser controls remain active.", file=sys.stderr, flush=True)
                tray.close()
                if native_recipe:
                    orderly = True
                    return 1
            if native_recipe:
                if not (tray.window_created and tray.shell_present and tray.added and tray.notification_accepted):
                    orderly = True
                    return 1
                print("COMMANDHQ PACKAGED NATIVE TRAY READY", file=sys.stderr, flush=True)
        while worker.is_alive():
            clock.checkpoint()
            if lifecycle.stop_requested.wait(0.2):
                orderly = True
                break
            tray_open = native_reopen.is_set()
            if tray_open:
                native_reopen.clear()
            requested = channel.consume() if can_reopen else False
            if can_reopen and (requested or tray_open):
                url = srv.reopen_url()
                if args.ci_browser_pipe:
                    print(url, flush=True)
                else:
                    try:
                        opened = webbrowser.open(url)
                    except (OSError, webbrowser.Error):
                        opened = False
                    print("Command HQ: interface reopened." if opened else
                          "Command HQ: browser unavailable; instance remains active.", flush=True)
        if not orderly:
            print("Command HQ: local server ended unexpectedly.", file=sys.stderr)
            return 1
        return 0
    except KeyboardInterrupt:
        orderly = started
        return 0 if started else 1
    finally:
        try:
            if started:
                srv.shutdown()
                worker.join(timeout=10)
            srv.server_close()
            tray_closed = tray is None or tray.close()
            if native_recipe and tray is not None and tray_closed and tray.removed and not tray.error:
                print("COMMANDHQ PACKAGED NATIVE TRAY REMOVED", file=sys.stderr, flush=True)
            channel.reset(False)
            if orderly and not worker.is_alive() and tray_closed:
                clock.checkpoint(force=True)
                lifecycle.record("stopped")
        finally:
            for sig, previous in old_handlers.items():
                signal.signal(sig, previous)


def main(argv=None):
    p = argparse.ArgumentParser(description="Command HQ development distribution (read-only)")
    p.add_argument("--data-dir", type=Path)
    p.add_argument("--diagnostic", action="store_true")
    p.add_argument("--probe-ffmpeg", type=Path, help="Explicit trusted local FFmpeg binary; diagnostic only")
    p.add_argument("--self-test", action="store_true")
    p.add_argument("--update-check", type=Path, help="Verify a local signed inert development update manifest only")
    p.add_argument("--update-payload", type=Path, help="Exact local fixture payload; never executed")
    p.add_argument("--update-simulate", choices=("stage", "inspect", "resume", "rollback", "recover"))
    p.add_argument("--update-sandbox", type=Path, help="Separate commandhq-update-simulation-* directory")
    p.add_argument("--update-expect", help="Prior simulation journal SHA256 or absent")
    p.add_argument("--license-action", choices=("inspect", "install", "remove"),
                   help="Offline development fixture only; existing sealed profile")
    p.add_argument("--license-expect", help="Exact prior fixture SHA-256 or absent")
    p.add_argument("--license-confirm", action="store_true",
                   help="Confirm explicit local fixture replacement/removal, never activation")
    p.add_argument("--no-browser", action="store_true")
    p.add_argument("--ci-browser-pipe", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--ci-native-tray", action="store_true", help=argparse.SUPPRESS)
    args = p.parse_args(argv)
    if args.ci_native_tray and (os.name != "nt" or not args.ci_browser_pipe or sys.stderr.isatty()):
        p.error("Native tray recipe requires Windows and redirected CI browser pipe")
    if args.ci_browser_pipe and (not args.data_dir or not args.no_browser or sys.stdout.isatty()
                                or args.self_test or args.diagnostic):
        p.error("CI pipe requires explicit data directory and redirected stdout")
    if args.probe_ffmpeg and not args.diagnostic:
        p.error("--probe-ffmpeg requires --diagnostic")
    update_action = (args.update_check is not None or args.update_payload is not None
                     or args.update_simulate is not None or args.update_sandbox is not None
                     or args.update_expect is not None)
    if update_action:
        pair = args.update_check is not None and args.update_payload is not None
        either = args.update_check is not None or args.update_payload is not None
        if args.update_simulate is None:
            valid = pair and args.update_sandbox is None and args.update_expect is None
        elif args.update_simulate == "stage":
            valid = pair and args.update_sandbox is not None and args.update_expect is not None
        else:
            valid = (not either and args.update_sandbox is not None
                     and (args.update_expect is None if args.update_simulate == "inspect"
                          else args.update_expect is not None))
        if (not valid or args.data_dir is not None
                or args.diagnostic or args.probe_ffmpeg or args.self_test or args.license_action
                or args.license_expect is not None or args.license_confirm or args.no_browser
                or args.ci_browser_pipe or args.ci_native_tray):
            p.error("Update fixture verification is a separate offline read-only action")
    if args.license_action:
        if not args.data_dir or args.diagnostic or args.self_test or args.ci_browser_pipe or args.ci_native_tray:
            p.error("Licence fixture management requires an explicit stopped profile and no other action")
        if args.license_action == "inspect":
            if args.license_expect is not None or args.license_confirm:
                p.error("Inspection requires no confirmation or expected fingerprint")
        elif not args.license_confirm or args.license_expect is None:
            p.error("Fixture mutation requires explicit confirmation and expected fingerprint")
        if args.license_action == "install" and sys.stdin.isatty():
            p.error("Install a signed development fixture through redirected stdin")
    elif args.license_expect is not None or args.license_confirm:
        p.error("Licence options require --license-action")
    isolate_process_environment()
    from .distribution_network import install
    install()
    acquired = False
    try:
        if update_action:
            from .distribution_update import verify_update, read_local, local_target, MAX_MANIFEST, MAX_PAYLOAD
            target = local_target()
            raw = payload = None
            if args.update_check is not None:
                raw = read_local(args.update_check, MAX_MANIFEST, _check_path, _regular)
                payload = read_local(args.update_payload, MAX_PAYLOAD, _check_path, _regular)
            if args.update_simulate is not None:
                from .distribution_update_simulation import run_simulation
                result = run_simulation(args.update_sandbox, args.update_simulate, target,
                                        args.update_expect, raw, payload)
            else:
                result = verify_update(raw, payload, target)
            print(json.dumps(result, ensure_ascii=True), flush=True)
            return 0
        if args.license_action:
            # Management is never a way to initialize or adopt a profile.
            raw_root = args.data_dir
            if not raw_root.is_absolute() or ".." in raw_root.parts:
                raise ValueError("Existing normalized profile required")
            _check_path(raw_root)
            _regular(raw_root / MARKER)
        root = prepare_home(args.data_dir or default_home())
        with instance_lock(root):
            acquired = True
            _scan(root)
            if args.license_action:
                from .distribution_db import verify_fixture
                from .distribution_license import manage_fixture, MAX_LICENSE_BYTES, FixtureClock
                verify_fixture(root / "data" / "studio.db")
                candidate = (sys.stdin.buffer.read(MAX_LICENSE_BYTES + 1)
                             if args.license_action == "install" else None)
                report = manage_fixture(root, _regular, args.license_action,
                                        args.license_expect, candidate, FixtureClock(root, _regular))
                print(json.dumps(report, ensure_ascii=True), flush=True)
                return 0
            if args.diagnostic:
                report = diagnostics(root)
                if args.probe_ffmpeg:
                    report["encoders"] = probe_encoders(args.probe_ffmpeg)
                print(json.dumps(report, ensure_ascii=True))
                return 0
            if args.self_test:
                smoke(root)
                return 0
            return run_desktop(root, args)
        return 0
    except InstanceBusy:
        if not acquired and not (args.no_browser or args.diagnostic or args.self_test or args.ci_browser_pipe or args.license_action or update_action):
            from .distribution_desktop import ReopenChannel
            try:
                channel = ReopenChannel(root, instance_lock, InstanceBusy)
                if channel.request():
                    print("Command HQ: interface reopen requested in the active instance.")
                    return 0
            except (OSError, ValueError):
                pass
        print("Command HQ: instance already active or reopen unavailable; no second server started.", file=sys.stderr)
        return 1
    except (OSError, ValueError, sqlite3.DatabaseError, subprocess.SubprocessError):
        if update_action:
            # Report only the error class; never paths, bytes, secrets or OS messages.
            print("Command HQ: update fixture refused (" + type(sys.exc_info()[1]).__name__ + "); retained.", file=sys.stderr)
            return 1
        print("Command HQ: data directory, fixture or instance unavailable; existing data retained. Use a new development directory if unsealed.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
