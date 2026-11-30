"""Development distribution: isolated local read-only dashboard, no engine."""
from __future__ import annotations

import argparse
import copy
import json
import os
import platform
import shutil
import stat
import sys
import threading
import urllib.request
import webbrowser
from contextlib import contextmanager
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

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
    if p.is_symlink():
        return True
    try:
        return bool(getattr(p.lstat(), "st_file_attributes", 0) & 0x400)
    except FileNotFoundError:
        return False


def _check_path(p):
    for part in (p, *p.parents):
        if _linked(part):
            raise ValueError("Linked data path refused")


def prepare_home(home, program=None):
    raw = Path(home)
    if not raw.is_absolute():
        raise ValueError("Absolute data path required")
    _check_path(raw)
    root = raw.resolve()
    program = Path(program or resource_root()).resolve()
    executable_dir = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else program
    for protected in (program, executable_dir):
        if root == protected or root in protected.parents or protected in root.parents:
            raise ValueError("Program and data must not overlap")
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    marker = root / MARKER
    if not marker.exists():
        if any(root.iterdir()):
            raise ValueError("Existing unmarked directory refused")
        with marker.open("xb") as f:
            f.write(MARKER_DATA)
            f.flush()
            os.fsync(f.fileno())
    if _linked(marker) or not marker.is_file() or marker.read_bytes() != MARKER_DATA:
        raise ValueError("Unknown data directory")
    for p in root.rglob("*"):
        if _linked(p):
            raise ValueError("Linked data entry refused")
    return root


@contextmanager
def instance_lock(root):
    path = root / "instance.lock"
    if _linked(path):
        raise ValueError("Linked lock refused")
    with path.open("a+b") as f:
        f.seek(0, 2)
        if f.tell() == 0:
            f.write(b"\0")
            f.flush()
        f.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            yield
        finally:
            f.seek(0)
            if os.name == "nt":
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(f.fileno(), fcntl.LOCK_UN)


def diagnostics(root):
    """Presence only; no executable runs, network, GPU probes or secret values."""
    return {
        "os": platform.system(), "architecture": platform.machine(),
        "cpu_count": os.cpu_count(),
        "disk_free_bytes": shutil.disk_usage(root).free,
        "ffmpeg_present": bool(shutil.which("ffmpeg")),
        "ffprobe_present": bool(shutil.which("ffprobe")),
        "gpu_required": False, "local_ai_enabled": False,
        "external_operations_enabled": False, "mode": "development-read-only",
    }


# Deliberately finite read-only surface. No previews, arbitrary paths or
# provider diagnostics. Legacy GET endpoints may perform external effects.
READ_ROUTES = frozenset({
    "/api/status", "/api/agents", "/api/objectives", "/api/costs",
    "/api/queue", "/api/tasks", "/api/map", "/api/studio",
})
STATIC_ROUTES = frozenset({"/", "/index.html", "/carte.json", "/carte.svg"})


def create_server(root, port=0):
    from .config import Config, DEFAULTS
    from .db import DB
    from .server import make_handler

    # Never load .env or user config, never start Studio or worker.
    data = copy.deepcopy(DEFAULTS)
    data["company"]["name"] = "Command HQ — développement"
    data["provider"] = "anthropic"  # legacy read-only status expects a known model family
    data["budget"].update(daily_usd=0, monthly_usd=0, per_task_usd=0)
    data["server_tools"]["web_search"]["enabled"] = False
    data["server_tools"]["web_fetch"]["enabled"] = False
    data["notifications"]["windows"] = False
    cfg = Config(data, root)
    cfg.ensure_dirs()
    db = DB(cfg.db_path)
    db.conn.close()

    base = make_handler(cfg)

    class Handler(base):
        def send_header(self, keyword, value):
            if keyword.lower() == "content-security-policy":
                value = ("default-src 'self'; script-src 'self' 'unsafe-inline'; "
                         "style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                         "font-src 'self'; connect-src 'self'; frame-ancestors 'none'; "
                         "object-src 'none'; base-uri 'none'; form-action 'none'")
            super().send_header(keyword, value)

        def _dispatch(self, method):
            if not self._host_ok():
                return self._send(403, {"error": "Host refused"})
            path = urlsplit(self.path).path
            if method != "GET" or path not in READ_ROUTES | STATIC_ROUTES:
                return self._send(403, {"error": "Development build: operation disabled"})
            if path == "/index.html":
                return self._send(403, {"error": "Use authenticated dashboard"})
            return super()._dispatch(method)

    return ThreadingHTTPServer(("127.0.0.1", port), Handler), cfg


def smoke(root):
    from .auth import login_url
    from urllib.error import HTTPError
    from http.cookiejar import CookieJar
    srv, cfg = create_server(root)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    base = "http://127.0.0.1:%d" % srv.server_port
    client = urllib.request.build_opener(urllib.request.ProxyHandler({}),
        urllib.request.HTTPCookieProcessor(CookieJar()))
    try:
        def refused(path, status, data=None):
            try:
                client.open(base + path, data=data, timeout=10)
            except HTTPError as exc:
                if exc.code == status:
                    return
                raise
            raise RuntimeError("Unexpected allowed request")
        refused("/api/status", 401)
        with client.open(login_url(cfg, base), timeout=10) as response:
            if b"<html" not in response.read().lower():
                raise RuntimeError("Missing dashboard")
        with client.open(base + "/api/status", timeout=10) as response:
            result = json.load(response)
            if result["budget"]["day_limit"] != 0:
                raise RuntimeError("Nonzero budget")
        refused("/api/chat", 403, b"{}")
        refused("/api/local-ai", 403)
        refused("/api/integrations", 403)
        print("COMMANDHQ DEVELOPMENT SMOKE OK")
    finally:
        srv.shutdown()
        thread.join(timeout=10)
        srv.server_close()


def main(argv=None):
    p = argparse.ArgumentParser(description="Command HQ development distribution (read-only)")
    p.add_argument("--data-dir", type=Path)
    p.add_argument("--diagnostic", action="store_true")
    p.add_argument("--self-test", action="store_true")
    p.add_argument("--no-browser", action="store_true")
    args = p.parse_args(argv)
    try:
        root = prepare_home(args.data_dir or default_home())
        with instance_lock(root):
            if args.diagnostic:
                print(json.dumps(diagnostics(root), ensure_ascii=True))
                return 0
            if args.self_test:
                smoke(root)
                return 0
            from .auth import login_url
            srv, cfg = create_server(root)
            try:
                if not args.no_browser:
                    webbrowser.open(login_url(cfg, "http://127.0.0.1:%d" % srv.server_port))
                print("Command HQ development dashboard: read-only; Ctrl+C to stop.")
                srv.serve_forever()
            except KeyboardInterrupt:
                pass
            finally:
                srv.server_close()
        return 0
    except (OSError, ValueError):
        print("Command HQ: data directory or instance unavailable.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
