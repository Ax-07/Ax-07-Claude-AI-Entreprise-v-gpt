"""Real installed Chromium/Chrome against packaged executable; never log bootstrap."""
import json
import os
import queue
import subprocess
import sys
import tempfile
import time
import threading
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright


def safe_error(exc):
    # Fixed categories only; Playwright messages can include bootstrap URLs.
    message = str(exc).casefold()
    for needle, label in (
        ("execution context was destroyed", "navigation-context-destroyed"),
        ("target page, context or browser has been closed", "target-closed"),
        ("cannot find context", "context-unavailable"),
        ("net::err_", "browser-network-error"),
        ("timeout", "timeout"),
    ):
        if needle in message:
            return type(exc).__name__ + "/" + label
    return type(exc).__name__

def native_window(pid):
    import ctypes as c
    from ctypes import wintypes as w
    user = c.WinDLL("user32", use_last_error=True)
    callback_type = c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    user.EnumWindows.argtypes = [callback_type, w.LPARAM]
    user.EnumWindows.restype = w.BOOL
    user.GetWindowThreadProcessId.argtypes = [w.HWND, c.POINTER(w.DWORD)]
    user.GetClassNameW.argtypes = [w.HWND, w.LPWSTR, c.c_int]
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        matches = []

        @callback_type
        def visit(hwnd, unused):
            owner = w.DWORD()
            user.GetWindowThreadProcessId(hwnd, c.byref(owner))
            name = c.create_unicode_buffer(128)
            user.GetClassNameW(hwnd, name, len(name))
            if owner.value == pid and name.value.startswith("CommandHQDevelopment-"):
                matches.append(hwnd)
            return True

        assert user.EnumWindows(visit, 0)
        if matches:
            assert len(matches) == 1
            return matches[0]
        time.sleep(0.1)
    raise AssertionError("Native packaged window not found")


def native_post(hwnd, message, wp, lp):
    import ctypes as c
    from ctypes import wintypes as w
    post = c.WinDLL("user32", use_last_error=True).PostMessageW
    post.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
    post.restype = w.BOOL
    assert post(hwnd, message, wp, lp)


def native_menu_select(hwnd, pid, last=False):
    """Open the actual Win32 popup and choose an item with real mouse input.

    The initial notification callback is synthetic, but TrackPopupMenu and
    its selection are real. No WM_COMMAND, direct handler call, or fallback
    to HTTP. Never send input unless the menu belongs to our child process.
    """
    import ctypes as c
    from ctypes import wintypes as w
    if os.environ.get("GITHUB_ACTIONS") != "true":
        raise RuntimeError("Interactive input requires the dedicated CI runner")
    user = c.WinDLL("user32", use_last_error=True)
    pointer = c.c_size_t

    class GUIINFO(c.Structure):
        _fields_ = [("size", w.DWORD), ("flags", w.DWORD),
                    ("active", w.HWND), ("focus", w.HWND), ("capture", w.HWND),
                    ("menu_owner", w.HWND), ("move_size", w.HWND),
                    ("caret", w.HWND), ("caret_rect", w.RECT)]

    class KEYBOARD(c.Structure):
        _fields_ = [("vk", w.WORD), ("scan", w.WORD), ("flags", w.DWORD),
                    ("time", w.DWORD), ("extra", pointer)]

    class MOUSE(c.Structure):
        _fields_ = [("dx", w.LONG), ("dy", w.LONG), ("data", w.DWORD),
                    ("flags", w.DWORD), ("time", w.DWORD), ("extra", pointer)]

    class HARDWARE(c.Structure):
        _fields_ = [("message", w.DWORD), ("param_l", w.WORD), ("param_h", w.WORD)]

    class INPUTDATA(c.Union):
        _fields_ = [("keyboard", KEYBOARD), ("mouse", MOUSE), ("hardware", HARDWARE)]

    class INPUT(c.Structure):
        _fields_ = [("kind", w.DWORD), ("data", INPUTDATA)]

    def api(name, args, restype):
        f = getattr(user, name)
        f.argtypes, f.restype = args, restype
        return f

    owner = api("GetWindowThreadProcessId", [w.HWND, c.POINTER(w.DWORD)], w.DWORD)
    gui = api("GetGUIThreadInfo", [w.DWORD, c.POINTER(GUIINFO)], w.BOOL)
    foreground = api("GetForegroundWindow", [], w.HWND)
    send = api("SendInput", [w.UINT, c.POINTER(INPUT), c.c_int], w.UINT)
    actual_pid = w.DWORD()
    thread_id = owner(hwnd, c.byref(actual_pid))
    assert thread_id and actual_pid.value == pid, "Wrong native window owner"

    def menu_active():
        info = GUIINFO()
        info.size = c.sizeof(info)
        foreground_hwnd = foreground()
        foreground_pid = w.DWORD()
        foreground_thread = owner(foreground_hwnd, c.byref(foreground_pid)) if foreground_hwnd else 0
        return (gui(thread_id, c.byref(info)) and (info.flags & 0x14) and
                info.menu_owner == hwnd and foreground_thread == thread_id and
                foreground_pid.value == pid)

    class MENUINFO(c.Structure):
        _fields_ = [("size", w.DWORD), ("rect", w.RECT), ("menu", w.HMENU),
                    ("popup", w.HWND), ("focus_flags", w.DWORD)]

    find = api("FindWindowExW", [w.HWND, w.HWND, w.LPCWSTR, w.LPCWSTR], w.HWND)
    visible = api("IsWindowVisible", [w.HWND], w.BOOL)
    menu_info = api("GetMenuBarInfo", [w.HWND, w.LONG, w.LONG, c.POINTER(MENUINFO)], w.BOOL)
    menu_count = api("GetMenuItemCount", [w.HMENU], c.c_int)
    menu_string = api("GetMenuStringW", [w.HMENU, w.UINT, w.LPWSTR, c.c_int, w.UINT], c.c_int)
    menu_rect = api("GetMenuItemRect", [w.HWND, w.HMENU, w.UINT, c.POINTER(w.RECT)], w.BOOL)
    set_cursor = api("SetCursorPos", [c.c_int, c.c_int], w.BOOL)
    window_at = api("WindowFromPoint", [w.POINT], w.HWND)

    def popup_item():
        popup = None
        while True:
            popup = find(None, popup, "#32768", None)
            if not popup:
                return None
            popup_pid = w.DWORD()
            if owner(popup, c.byref(popup_pid)) != thread_id or popup_pid.value != pid or not visible(popup):
                continue
            info = MENUINFO()
            info.size = c.sizeof(info)
            if not menu_info(popup, -4, 0, c.byref(info)) or not info.menu:
                continue  # OBJID_CLIENT, the actual popup
            if menu_count(info.menu) != 2:
                continue
            for index, expected in enumerate(("Ouvrir Command HQ", "Arrêter Command HQ")):
                label = c.create_unicode_buffer(128)
                if not menu_string(info.menu, index, label, len(label), 0x400) or label.value != expected:
                    break
            else:
                rect = w.RECT()
                if menu_rect(None, info.menu, int(last), c.byref(rect)) and rect.right > rect.left and rect.bottom > rect.top:
                    point = w.POINT((rect.left + rect.right) // 2, (rect.top + rect.bottom) // 2)
                    return popup, point

    def click(popup, point):
        assert menu_active(), "Refusing input outside the packaged native popup"
        assert set_cursor(point.x, point.y), "Native cursor positioning refused"
        assert window_at(point) == popup and menu_active(), "Native popup is not under the cursor"
        events = (INPUT * 2)()
        for i, flags in enumerate((0x0002, 0x0004)):
            events[i].kind = 0  # INPUT_MOUSE: actual left click
            events[i].data.mouse = MOUSE(0, 0, 0, flags, 0, 0)
        assert send(2, events, c.sizeof(INPUT)) == 2, "Native mouse input refused"

    native_post(hwnd, 0x8001, 1, 0x205)  # tray right-button notification
    deadline = time.monotonic() + 10
    try:
        while True:
            item = popup_item() if menu_active() else None
            if item:
                break
            if time.monotonic() >= deadline:
                print("COMMANDHQ NATIVE MENU GEOMETRY UNAVAILABLE", flush=True)
                raise AssertionError("Native popup or its exact item rectangles unavailable")
            time.sleep(0.05)
        print("COMMANDHQ NATIVE MENU ITEMS AND RECTANGLES VERIFIED", flush=True)
        click(*item)
        print("COMMANDHQ NATIVE MENU MOUSE INPUT SENT", flush=True)
    except Exception:
        # Cancel only the tested window's own menu; no global escape key.
        native_post(hwnd, 0x001F, 0, 0)
        raise


def pipe_line(proc, timeout=15):
    lines = queue.Queue()
    threading.Thread(target=lambda: lines.put(proc.stdout.readline()), daemon=True).start()
    return lines.get(timeout=timeout).strip()


root = Path(sys.argv[1]).resolve()
exe = root / ("CommandHQ-Development.exe" if os.name == "nt" else "CommandHQ-Development")
with tempfile.TemporaryDirectory(prefix="Command HQ Chromium é ") as tmp:
    data = Path(tmp) / "Entreprise fictive"
    cmd = [str(exe), "--data-dir", str(data), "--no-browser"]
    ci_args = ["--ci-browser-pipe"] + (["--ci-native-tray"] if os.name == "nt" else [])
    proc = subprocess.Popen(cmd + ci_args, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, encoding="utf-8",
                            env={**os.environ, "OPENAI_API_KEY": "fake-ci-key"})
    line = queue.Queue()
    threading.Thread(target=lambda: line.put(proc.stdout.readline()), daemon=True).start()
    try:
        url = line.get(timeout=30).strip()
        parsed = urlsplit(url)
        assert parsed.scheme == "http" and parsed.hostname == "127.0.0.1" and parsed.fragment
        origin = "http://" + parsed.netloc
        # A second executable must fail while the first holds the data lock.
        duplicate = subprocess.run(cmd + ["--diagnostic"], capture_output=True, timeout=30)
        assert duplicate.returncode != 0
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome", headless=True, chromium_sandbox=True)
            ctx = browser.new_context(service_workers="block")
            ctx.route("**/*", lambda route: route.continue_() if route.request.url.startswith(origin + "/") else route.abort())
            page = ctx.new_page()
            # Avoid Playwright exception messages containing the bootstrap token.
            stage = "navigation"
            try:
                page.goto(url, wait_until="domcontentloaded")
                stage = "session-exchange"
                page.wait_for_url(origin + "/desktop", wait_until="domcontentloaded", timeout=15000)
                assert page.url == origin + "/desktop"
                stage = "desktop-notification"
                page.locator("#desktop-notice[data-state='running']").wait_for(timeout=15000)
                assert page.locator("#open-dashboard").get_attribute("href") == "/"
                stage = "authenticated-status"
                status = page.evaluate("async () => { const r = await fetch('/api/status'); return [r.status, await r.json()]; }")
                assert status[0] == 200 and status[1]["provider"] == "disabled"
                assert status[1]["budget"]["day_limit"] == 0
                stage = "http-only-cookie"
                assert not page.evaluate("document.cookie.includes('commandhq_dev_')")
                stage = "closed-get-routes"
                for path in ("/api/local-ai", "/api/integrations", "/index.html"):
                    assert page.evaluate("async p => (await fetch(p)).status", path) == 403
                stage = "closed-post-route"
                assert page.evaluate("async () => (await fetch('/api/chat',{method:'POST',body:'{}'})).status") == 403
                stage = "license-missing"
                from license_fixture import ACTIVE, EXPIRED, ROTATED, REVOKED
                licence_file = data / "license-development.json"
                assert not licence_file.exists()
                locked = subprocess.run(cmd + ["--license-action", "inspect"], capture_output=True, timeout=30)
                assert locked.returncode != 0 and not licence_file.exists()
                page.locator("#license-notice[data-state='missing']").wait_for(timeout=15000)
                export_before = page.evaluate("async () => { const r=await fetch('/api/distribution/export'); return [r.status,await r.json()]; }")
                assert export_before[0] == 200 and export_before[1]["kind"] == "development-dashboard-export"
                stage = "license-active-fixture"
                licence_file.write_bytes(ACTIVE)
                page.locator("#license-notice[data-state='active_fixture']").wait_for(timeout=15000)
                entitlement = page.evaluate("async () => (await (await fetch('/api/distribution/license')).json())")
                assert entitlement["edition"] == "demo-complete" and len(entitlement["declared_modules"]) == 5
                assert entitlement["effective_modules"] == [] and entitlement["commercial_activation"] is False and entitlement["authorizations_granted"] is False
                assert page.evaluate("async () => (await fetch('/api/chat',{method:'POST',body:'{}'})).status") == 403
                stage = "license-rotation-revocation"
                licence_file.write_bytes(ROTATED)
                page.locator("#license-notice[data-state='active_fixture']").wait_for(timeout=15000)
                rotated = page.evaluate("async () => (await (await fetch('/api/distribution/license')).json())")
                assert rotated["edition"] == "demo-studio" and rotated["effective_modules"] == []
                licence_file.write_bytes(REVOKED)
                page.locator("#license-notice[data-state='revoked']").wait_for(timeout=15000)
                revoked = page.evaluate("async () => (await (await fetch('/api/distribution/license')).json())")
                assert revoked["effective_modules"] == [] and revoked["authorizations_granted"] is False
                assert page.evaluate("async () => (await (await fetch('/api/distribution/export')).json())") == export_before[1]
                print("COMMANDHQ PACKAGED SIGNED ROTATION REVOCATION OK")
                stage = "license-expired"
                licence_file.write_bytes(EXPIRED)
                page.locator("#license-notice[data-state='expired']").wait_for(timeout=15000)
                stage = "license-expired-download"
                with page.expect_download(timeout=15000) as downloaded:
                    page.locator("#export-link").click()
                download = downloaded.value
                assert download.suggested_filename == "commandhq-export-developpement.json"
                stage = "license-expired-export-content"
                assert json.loads(download.path().read_bytes()) == export_before[1]
                assert licence_file.read_bytes() == EXPIRED
                print("COMMANDHQ PACKAGED ED25519 FIXTURE AND EXPIRED EXPORT OK")
                stage = "first-run-setup"
                page.locator("#setup-notice[data-state='pending']").wait_for(timeout=15000)
                assert page.locator("#setup-link").inner_text() == "Commencer la configuration"
                assert not (data / "setup-state.json").exists()
                page.locator("#setup-link").click()
                page.wait_for_url(origin + "/setup", wait_until="domcontentloaded", timeout=15000)
                page.locator("#setup-status[data-state='ready']").wait_for(timeout=15000)
                assert page.locator("#setup-step-0").is_visible()
                page.set_viewport_size({"width": 375, "height": 900})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                page.locator("#setup-next").click()
                assert page.locator("#setup-step-1").is_visible()
                assert page.locator("#setup-media").inner_text()
                page.locator("#setup-next").click()
                assert page.locator("#setup-confirm").is_disabled()
                # Abandon must not write confirmation, and the next visit starts unconfirmed.
                page.locator("#setup-ack").check()
                page.locator("#setup-return").click()
                page.wait_for_url(origin + "/desktop", wait_until="domcontentloaded", timeout=15000)
                page.locator("#setup-notice[data-state='pending']").wait_for(timeout=15000)
                assert not (data / "setup-state.json").exists()
                assert page.evaluate("async () => (await (await fetch('/api/distribution/setup')).json()).completed") is False
                page.locator("#setup-link").click()
                page.wait_for_url(origin + "/setup", wait_until="domcontentloaded", timeout=15000)
                page.locator("#setup-status[data-state='ready']").wait_for(timeout=15000)
                assert page.locator("#setup-step-0").is_visible()
                page.locator("#setup-next").click()
                page.locator("#setup-next").click()
                assert not page.locator("#setup-ack").is_checked()
                assert page.locator("#setup-confirm").is_disabled()
                print("COMMANDHQ PACKAGED SETUP ABANDON WITHOUT WRITE OK")
                page.locator("#setup-back").click()
                assert page.locator("#setup-step-1").is_visible()
                page.locator("#setup-next").click()
                page.locator("#setup-ack").check()
                with page.expect_response(lambda response: response.url == origin + "/api/distribution/setup"
                                          and response.request.method == "POST", timeout=15000) as confirmed:
                    page.locator("#setup-confirm").click()
                assert confirmed.value.status == 200
                page.locator("#setup-status[data-state='completed']").wait_for(timeout=15000)
                page.reload(wait_until="domcontentloaded")
                page.locator("#setup-status[data-state='completed']").wait_for(timeout=15000)
                page.locator("#setup-return").click()
                page.wait_for_url(origin + "/desktop", wait_until="domcontentloaded", timeout=15000)
                page.locator("#desktop-notice[data-state='running']").wait_for(timeout=15000)
                page.locator("#setup-notice[data-state='completed']").wait_for(timeout=15000)
                assert page.locator("#setup-link").inner_text() == "Consulter la configuration"
                page.set_viewport_size({"width": 1280, "height": 720})
                print("COMMANDHQ PACKAGED FIRST RUN SETUP OK")
                stage = "support-local"
                external_support = []
                def observe_support_request(request):
                    if not request.url.startswith(origin + "/"):
                        external_support.append(True)
                page.on("request", observe_support_request)
                support_files = (data / "data/studio.db", data / "data/studio.db.development.sha256",
                                 data / "setup-state.json", licence_file)
                support_before = {f: f.read_bytes() for f in support_files}
                page.locator("#support-link").click()
                page.wait_for_url(origin + "/support", wait_until="domcontentloaded", timeout=15000)
                page.set_viewport_size({"width": 375, "height": 900})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                assert not page.locator("#support-download").is_visible()
                stage = "support-diagnostic"
                assert not page.locator("#support-diagnostic-result").is_visible()
                page.locator("#support-diagnostic-check").click()
                page.locator("#support-diagnostic-status[data-state='ready']").wait_for(timeout=15000)
                assert page.locator("#support-diagnostic-result").is_visible()
                availability = page.evaluate("async () => (await (await fetch('/api/distribution/support/diagnostic')).json())")
                raw_diagnostic = page.evaluate("async () => (await (await fetch('/api/distribution/diagnostic')).json())")
                assert set(availability) == {"version", "kind", "ffmpeg", "ffprobe", "encoder_execution", "hardware_compatibility", "network_used", "authorizations_granted", "commercial_activation"}
                for name in ("ffmpeg", "ffprobe"):
                    assert availability[name] == ("present" if raw_diagnostic[name + "_present"] else "missing")
                assert availability["encoder_execution"] == "not-tested" and availability["hardware_compatibility"] == "not-assessed"
                assert all(availability[key] is False for key in ("network_used", "authorizations_granted", "commercial_activation"))
                assert page.evaluate("async () => (await fetch('/api/distribution/support/diagnostic?probe=1')).status") == 403
                assert page.evaluate("async () => (await fetch('/api/distribution/support/diagnostic',{method:'POST',body:'{}'})).status") == 403
                stage = "support-guided-export"
                with page.expect_download(timeout=15000) as guided:
                    page.locator("#demo-export").click()
                assert json.loads(guided.value.path().read_bytes()) == export_before[1]
                page.locator("#demo-setup").click()
                page.wait_for_url(origin + "/setup", wait_until="domcontentloaded", timeout=15000)
                page.locator("#setup-status[data-state='completed']").wait_for(timeout=15000)
                page.go_back(wait_until="domcontentloaded")
                page.wait_for_url(origin + "/support", wait_until="domcontentloaded", timeout=15000)
                assert page.locator("#demo-dashboard").get_attribute("href") == "/"
                stage = "support-preview"
                page.locator("#support-preview").click()
                page.locator("#support-status[data-state='ready']").wait_for(timeout=15000)
                preview = json.loads(page.locator("#support-report").inner_text())
                assert preview["kind"] == "development-local-support"
                assert preview["setup"] == "confirmed" and preview["licence"] == "expired"
                assert all(preview[key] is False for key in ("external_operations_enabled", "authorizations_granted", "commercial_activation", "transmission_enabled", "contains_business_data"))
                assert set(preview) == {"version", "kind", "mode", "lifecycle", "recovered", "setup", "licence", "external_operations_enabled", "authorizations_granted", "commercial_activation", "transmission_enabled", "contains_business_data"}
                with page.expect_download(timeout=15000) as downloaded:
                    page.locator("#support-download").click()
                download = downloaded.value
                assert download.suggested_filename == "commandhq-assistance-developpement.json"
                assert json.loads(download.path().read_bytes()) == preview
                assert all(f.read_bytes() == value for f, value in support_before.items())
                assert page.evaluate("async () => (await fetch('/api/distribution/support',{method:'POST',body:'{}'})).status") == 403
                fresh_support = browser.new_context()
                try:
                    assert fresh_support.request.get(origin + "/api/distribution/support").status == 401
                    assert fresh_support.request.get(origin + "/support").status == 401
                    assert fresh_support.request.get(origin + "/api/distribution/support/diagnostic").status == 401
                finally:
                    fresh_support.close()
                assert not external_support
                page.remove_listener("request", observe_support_request)
                print("COMMANDHQ PACKAGED SUPPORT DIAGNOSTIC GUIDED EXPORT NO EXTERNAL REQUEST OK")
                page.locator("#support-return").click()
                page.wait_for_url(origin + "/desktop", wait_until="domcontentloaded", timeout=15000)
                page.locator("#desktop-notice[data-state='running']").wait_for(timeout=15000)
                page.set_viewport_size({"width": 1280, "height": 720})
                print("COMMANDHQ PACKAGED LOCAL DEMO SUPPORT PREVIEW DOWNLOAD OK")
                stage = "bootstrap-replay"
                assert page.evaluate("async key => (await fetch('/session',{method:'POST',headers:{'Content-Type':'application/json','X-CommandHQ-Bootstrap':'1'},body:JSON.stringify({token:key})})).status", parsed.fragment) == 403
                stage = "fresh-context"
                fresh = browser.new_context()
                assert fresh.request.get(origin + "/api/status").status == 401
                assert fresh.request.post(origin + "/api/distribution/stop", headers={"Origin": origin, "X-CommandHQ-Control": "stop"}, data="").status == 403
                fresh.close()
                stage = "cross-origin-stop"
                assert page.evaluate("async () => (await fetch('/api/distribution/stop',{method:'POST',body:''})).status") == 403
                assert proc.poll() is None
                stage = "reopen-secondary-process"
                requested = subprocess.run(cmd[:-1], capture_output=True, timeout=30)
                assert requested.returncode == 0 and b"reopen requested" in requested.stdout
                assert b"http://" not in requested.stdout
                reopened_line = queue.Queue()
                threading.Thread(target=lambda: reopened_line.put(proc.stdout.readline()), daemon=True).start()
                reopened_url = reopened_line.get(timeout=15).strip()
                reopen_parts = urlsplit(reopened_url)
                assert reopen_parts.scheme == "http" and reopen_parts.netloc == parsed.netloc
                assert reopen_parts.path == "/connect" and reopen_parts.fragment != parsed.fragment
                stage = "reopen-existing-browser-session"
                page.goto(reopened_url, wait_until="domcontentloaded")
                page.wait_for_url(origin + "/desktop", wait_until="domcontentloaded", timeout=15000)
                page.locator("#desktop-notice[data-state='running']").wait_for(timeout=15000)
                assert page.evaluate("async () => (await fetch('/api/status')).status") == 200
                assert page.evaluate("async key => (await fetch('/session',{method:'POST',headers:{'Content-Type':'application/json','X-CommandHQ-Bootstrap':'1'},body:JSON.stringify({token:key})})).status", reopen_parts.fragment) == 403
                assert proc.poll() is None
                print("COMMANDHQ PACKAGED SECURE REOPEN OK")
                if os.name == "nt":
                    stage = "native-window-reopen"
                    hwnd = native_window(proc.pid)
                    # Exercise the actual EXE's window procedure, not a Python test double.
                    old_cookie = ctx.cookies(origin)
                    assert old_cookie
                    page.close()
                    native_post(hwnd, 0x8001, 1, 0x203)
                    native_url = pipe_line(proc)
                    native_parts = urlsplit(native_url)
                    assert native_parts.scheme == "http" and native_parts.netloc == parsed.netloc
                    assert native_parts.path == "/connect" and native_parts.fragment != reopen_parts.fragment
                    page = ctx.new_page()
                    page.goto(native_url, wait_until="domcontentloaded")
                    page.wait_for_url(origin + "/desktop", wait_until="domcontentloaded", timeout=15000)
                    assert page.evaluate("async () => (await fetch('/api/status')).status") == 200
                    stale = browser.new_context()
                    try:
                        stale.add_cookies(old_cookie)
                        assert stale.request.get(origin + "/api/status").status == 401
                    finally:
                        stale.close()
                    assert proc.poll() is None
                    print("COMMANDHQ PACKAGED NATIVE TRAY REOPEN OK")
                    stage = "native-menu-open"
                    previous_cookie = ctx.cookies(origin)
                    assert previous_cookie
                    page.close()
                    native_menu_select(hwnd, proc.pid)
                    menu_url = pipe_line(proc)
                    menu_parts = urlsplit(menu_url)
                    assert menu_parts.scheme == "http" and menu_parts.netloc == parsed.netloc
                    assert menu_parts.path == "/connect" and menu_parts.fragment != native_parts.fragment
                    page = ctx.new_page()
                    page.goto(menu_url, wait_until="domcontentloaded")
                    page.wait_for_url(origin + "/desktop", wait_until="domcontentloaded", timeout=15000)
                    assert page.evaluate("async () => (await fetch('/api/status')).status") == 200
                    stale = browser.new_context()
                    try:
                        stale.add_cookies(previous_cookie)
                        assert stale.request.get(origin + "/api/status").status == 401
                    finally:
                        stale.close()
                    assert proc.poll() is None
                    print("COMMANDHQ PACKAGED NATIVE MENU OPEN OK")
            except Exception as exc:
                # Log only fixed stage and exception class; never the URL, token or body.
                raise RuntimeError("Packaged Chromium security smoke failed at " + stage + " (" + safe_error(exc) + ")") from None
            finally:
                ctx.close()
                browser.close()
        print("COMMANDHQ PACKAGED CHROMIUM OK")
    finally:
        proc.kill()
        proc.communicate(timeout=15)
    import hashlib
    state = data / "desktop-state.json"
    assert json.loads(state.read_bytes())["state"] == "running"
    db_files = [data / "data/studio.db", data / "data/studio.db.development.sha256"]
    before = [hashlib.sha256(f.read_bytes()).hexdigest() for f in db_files]
    restarted = subprocess.Popen(cmd + ci_args, stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, text=True, encoding="utf-8")
    lines = queue.Queue()
    threading.Thread(target=lambda: lines.put(restarted.stdout.readline()), daemon=True).start()
    try:
        url2 = lines.get(timeout=30).strip()
        parsed2 = urlsplit(url2)
        assert parsed2.scheme == "http" and parsed2.hostname == "127.0.0.1" and parsed2.fragment
        origin2 = "http://" + parsed2.netloc
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome", headless=True, chromium_sandbox=True)
            ctx = browser.new_context(service_workers="block")
            ctx.route("**/*", lambda route: route.continue_() if route.request.url.startswith(origin2 + "/") else route.abort())
            page = ctx.new_page()
            stage = "recovered-launcher"
            try:
                page.goto(url2, wait_until="domcontentloaded")
                page.wait_for_url(origin2 + "/desktop", wait_until="domcontentloaded", timeout=15000)
                assert page.url == origin2 + "/desktop"
                page.locator("#desktop-notice[data-state='recovered']").wait_for(timeout=15000)
                stage = "setup-persistence-after-restart"
                setup_status = page.evaluate("async () => { const r = await fetch('/api/distribution/setup'); return [r.status, await r.json()]; }")
                assert setup_status[0] == 200 and setup_status[1] == {"version": 1, "profile": "development-read-only", "completed": True}
                page.locator("#setup-notice[data-state='completed']").wait_for(timeout=15000)
                assert page.locator("#setup-link").inner_text() == "Consulter la configuration"
                print("COMMANDHQ PACKAGED SETUP PERSISTENCE OK")
                print("COMMANDHQ PACKAGED SETUP HOME STATUS OK")
                page.locator("#license-notice[data-state='expired']").wait_for(timeout=15000)
                assert page.evaluate("async () => (await fetch('/api/distribution/export')).status") == 200
                print("COMMANDHQ PACKAGED EXPIRED EXPORT AFTER RESTART OK")
                stage = "dashboard-navigation"
                with ctx.expect_page() as tab:
                    page.locator("#open-dashboard").click()
                dashboard = tab.value
                # A popup can initially expose about:blank with DOMContentLoaded
                # before its real navigation commits. Wait for the exact local URL.
                dashboard.wait_for_url(origin2 + "/", wait_until="domcontentloaded", timeout=15000)
                assert dashboard.title() == "Command HQ — AI Enterprise Studio"
                assert dashboard.url == origin2 + "/"
                dashboard_status = dashboard.evaluate("async () => { const r = await fetch('/api/status'); return [r.status, await r.json()]; }")
                assert dashboard_status[0] == 200 and dashboard_status[1]["provider"] == "disabled"
                assert dashboard_status[1]["budget"]["day_limit"] == 0
                dashboard.close()
                stage = "stop-return-to-launcher"
                page.bring_to_front()
                assert page.url == origin2 + "/desktop"
                stage = "stop-click-and-http-response"
                with page.expect_response(lambda response: response.url == origin2 + "/api/distribution/stop"
                                          and response.request.method == "POST", timeout=15000) as stopped:
                    page.locator("#stop-desktop").click(timeout=15000)
                stage = "stop-response-status"
                assert stopped.value.status == 202
                stage = "stop-visible-notification"
                page.locator("#desktop-notice[data-state='stopping']").wait_for(timeout=15000)
            except Exception as exc:
                raise RuntimeError("Packaged desktop smoke failed at " + stage + " (" + safe_error(exc) + ")") from None
            finally:
                ctx.close()
                browser.close()
        assert restarted.wait(timeout=20) == 0
        if os.name == "nt":
            evidence = restarted.stderr.read()
            assert "COMMANDHQ PACKAGED NATIVE TRAY READY" in evidence
            assert "COMMANDHQ PACKAGED NATIVE TRAY REMOVED" in evidence
            print("COMMANDHQ PACKAGED NATIVE TRAY SHELL AND CLEANUP OK")
        assert json.loads(state.read_bytes())["state"] == "stopped"
        assert before == [hashlib.sha256(f.read_bytes()).hexdigest() for f in db_files]
        print("COMMANDHQ PACKAGED CRASH RECOVERY OK")
        print("COMMANDHQ PACKAGED DESKTOP LIFECYCLE OK")
        if os.name == "nt":
            session_end = subprocess.Popen(cmd + ci_args, stdout=subprocess.PIPE,
                                           stderr=subprocess.PIPE, text=True, encoding="utf-8")
            try:
                assert urlsplit(pipe_line(session_end, 30)).hostname == "127.0.0.1"
                hwnd = native_window(session_end.pid)
                # Synthetic notification of session end; do not log off the runner.
                native_post(hwnd, 0x0016, 1, 0)
                assert session_end.wait(timeout=20) == 0
                evidence = session_end.stderr.read()
                assert "COMMANDHQ PACKAGED NATIVE TRAY READY" in evidence
                assert "COMMANDHQ PACKAGED NATIVE TRAY REMOVED" in evidence
                assert json.loads(state.read_bytes())["state"] == "stopped"
                assert before == [hashlib.sha256(f.read_bytes()).hexdigest() for f in db_files]
                print("COMMANDHQ PACKAGED NATIVE SESSION END OK")
            finally:
                if session_end.poll() is None:
                    session_end.kill()
                session_end.communicate(timeout=15)
            menu_stop = subprocess.Popen(cmd + ci_args, stdout=subprocess.PIPE,
                                         stderr=subprocess.PIPE, text=True, encoding="utf-8")
            try:
                assert urlsplit(pipe_line(menu_stop, 30)).hostname == "127.0.0.1"
                hwnd = native_window(menu_stop.pid)
                native_menu_select(hwnd, menu_stop.pid, last=True)
                assert menu_stop.wait(timeout=20) == 0
                evidence = menu_stop.stderr.read()
                assert "COMMANDHQ PACKAGED NATIVE TRAY READY" in evidence
                assert "COMMANDHQ PACKAGED NATIVE TRAY REMOVED" in evidence
                assert json.loads(state.read_bytes())["state"] == "stopped"
                assert before == [hashlib.sha256(f.read_bytes()).hexdigest() for f in db_files]
                print("COMMANDHQ PACKAGED NATIVE MENU STOP OK")
            except Exception as exc:
                raise RuntimeError("Packaged native menu stop failed (" + safe_error(exc) + ")") from None
            finally:
                if menu_stop.poll() is None:
                    menu_stop.kill()
                menu_stop.communicate(timeout=15)
    finally:
        if restarted.poll() is None:
            restarted.kill()
        restarted.communicate(timeout=15)


    # Exercise offline fixture management on the actual executable after shutdown.
    def offline(action, *options, candidate=b"", ok=True):
        result = subprocess.run(cmd + ["--license-action", action, *options],
                                input=candidate, capture_output=True, timeout=30)
        if not ok:
            assert result.returncode != 0
            return
        assert result.returncode == 0
        return json.loads(result.stdout)

    expired = offline("inspect")
    assert expired["state"] == "expired"
    previous = expired["record_sha256"]
    assert previous == hashlib.sha256(EXPIRED).hexdigest()
    setup_digest = hashlib.sha256((data / "setup-state.json").read_bytes()).hexdigest()
    offline("install", "--license-expect", "absent", "--license-confirm", candidate=ACTIVE, ok=False)
    offline("install", "--license-expect", previous, "--license-confirm", candidate=b"tampered", ok=False)
    assert licence_file.read_bytes() == EXPIRED
    renewed = offline("install", "--license-expect", previous, "--license-confirm", candidate=ACTIVE)
    assert renewed["state"] == "active_fixture" and renewed["changed"]
    assert renewed["effective_modules"] == [] and renewed["authorizations_granted"] is False
    current = renewed["record_sha256"]
    stamp = licence_file.stat().st_mtime_ns
    assert offline("install", "--license-expect", current, "--license-confirm", candidate=ACTIVE)["changed"] is False
    assert licence_file.stat().st_mtime_ns == stamp
    offline("remove", "--license-expect", previous, "--license-confirm", ok=False)
    assert offline("remove", "--license-expect", current, "--license-confirm")["state"] == "missing"
    assert not licence_file.exists()
    assert before == [hashlib.sha256(f.read_bytes()).hexdigest() for f in db_files]
    assert setup_digest == hashlib.sha256((data / "setup-state.json").read_bytes()).hexdigest()
    print("COMMANDHQ PACKAGED OFFLINE LICENSE LIFECYCLE OK")


    # Simulate a persisted future high-water only in this isolated CI profile.
    # Do not change the runner clock or supply a bypass in the real client.
    import time
    licence_file.write_bytes(ACTIVE)
    clock_file = data / "license-clock-development.json"
    future_clock = json.dumps({"version": 1, "high_water": int(time.time()) + 3600},
                              sort_keys=True, separators=(",", ":")).encode("ascii") + b"\n"
    clock_file.write_bytes(future_clock)
    guarded = subprocess.Popen(cmd + ci_args, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, text=True, encoding="utf-8")
    try:
        guarded_url = pipe_line(guarded, 30)
        guarded_parts = urlsplit(guarded_url)
        guarded_origin = "http://" + guarded_parts.netloc
        assert guarded_parts.hostname == "127.0.0.1" and guarded_parts.fragment
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome", headless=True, chromium_sandbox=True)
            ctx = browser.new_context(service_workers="block")
            ctx.route("**/*", lambda route: route.continue_() if route.request.url.startswith(guarded_origin + "/") else route.abort())
            page = ctx.new_page()
            try:
                page.goto(guarded_url, wait_until="domcontentloaded")
                page.wait_for_url(guarded_origin + "/desktop", wait_until="domcontentloaded", timeout=15000)
                page.locator("#license-notice[data-state='clock_untrusted']").wait_for(timeout=15000)
                result = page.evaluate("async () => (await (await fetch('/api/distribution/license')).json())")
                assert result["effective_modules"] == [] and result["authorizations_granted"] is False
                assert page.evaluate("async () => (await (await fetch('/api/distribution/export')).json())") == export_before[1]
                assert page.evaluate("async () => (await fetch('/api/chat',{method:'POST',body:'{}'})).status") == 403
                page.locator("#stop-desktop").click(timeout=15000)
                page.locator("#desktop-notice[data-state='stopping']").wait_for(timeout=15000)
            except Exception as exc:
                raise RuntimeError("Packaged clock rollback recipe failed (" + safe_error(exc) + ")") from None
            finally:
                ctx.close()
                browser.close()
        assert guarded.wait(timeout=20) == 0
        assert clock_file.read_bytes() == future_clock
        assert before == [hashlib.sha256(f.read_bytes()).hexdigest() for f in db_files]
        assert setup_digest == hashlib.sha256((data / "setup-state.json").read_bytes()).hexdigest()
        print("COMMANDHQ PACKAGED CLOCK ROLLBACK EXPORT OK")
    finally:
        if guarded.poll() is None:
            guarded.kill()
        guarded.communicate(timeout=15)


    # G: separate signed fixture verifier on the actual executable; no profile access.
    from update_fixture import LINUX, WINDOWS, OLD_LINUX, OLD_WINDOWS, PAYLOAD
    manifest = Path(tmp) / "update-manifest.json"
    payload = Path(tmp) / "update-payload.txt"
    current = WINDOWS if os.name == "nt" else LINUX
    old = OLD_WINDOWS if os.name == "nt" else OLD_LINUX
    wrong = LINUX if os.name == "nt" else WINDOWS
    payload.write_bytes(PAYLOAD)
    update_cmd = [str(exe), "--update-check", str(manifest), "--update-payload", str(payload)]
    manifest.write_bytes(current)
    result = subprocess.run(update_cmd, capture_output=True, timeout=30)
    assert result.returncode == 0
    verified = json.loads(result.stdout)
    assert verified["state"] == "verified_fixture" and verified["sequence"] == 2
    assert verified["payload_sha256"] == hashlib.sha256(PAYLOAD).hexdigest()
    assert all(verified[key] is False for key in ("installation_allowed", "applied", "network_used", "authorizations_granted"))
    for raw, body in ((old, PAYLOAD), (wrong, PAYLOAD), (current, PAYLOAD + b"x"),
                      (current + b"\n", PAYLOAD)):
        manifest.write_bytes(raw)
        payload.write_bytes(body)
        result = subprocess.run(update_cmd, capture_output=True, timeout=30)
        assert result.returncode != 0
        assert manifest.read_bytes() == raw and payload.read_bytes() == body
    manifest.write_bytes(current)
    payload.write_bytes(PAYLOAD)
    result = subprocess.run(update_cmd + ["--data-dir", str(data)], capture_output=True, timeout=30)
    assert result.returncode != 0
    assert before == [hashlib.sha256(f.read_bytes()).hexdigest() for f in db_files]
    assert setup_digest == hashlib.sha256((data / "setup-state.json").read_bytes()).hexdigest()
    print("COMMANDHQ PACKAGED SIGNED UPDATE FIXTURE VERIFY ONLY OK")


    # G isolated simulation: each operation is a new process; no actual install.
    sandbox = Path(tmp) / "commandhq-update-simulation-packaged"
    sim = [str(exe), "--update-sandbox", str(sandbox)]
    def simulation(action, expected=None, extra=(), ok=True):
        args = sim + ["--update-simulate", action]
        if expected is not None:
            args += ["--update-expect", expected]
        result = subprocess.run(args + list(extra), capture_output=True, timeout=30)
        if not ok:
            assert result.returncode != 0
            return
        assert result.returncode == 0
        value = json.loads(result.stdout)
        assert all(value[key] is False for key in ("installation_allowed", "applied", "authorizations_granted", "network_used"))
        return value
    pair = ["--update-check", str(manifest), "--update-payload", str(payload)]
    staged = simulation("stage", "absent", pair)
    assert staged["state"] == "staged"
    assert simulation("inspect") == staged
    simulation("resume", "0" * 64, ok=False)
    committed = simulation("resume", staged["record_sha256"])
    assert committed["state"] == "simulated_committed"
    assert committed["current_sha256"] == hashlib.sha256(PAYLOAD).hexdigest()
    rolled = simulation("rollback", committed["record_sha256"])
    assert rolled["current_sha256"] == staged["preimage_sha256"]
    assert rolled["high_water"] == 2
    simulation("stage", rolled["record_sha256"], pair, ok=False)
    assert simulation("inspect") == rolled
    assert before == [hashlib.sha256(f.read_bytes()).hexdigest() for f in db_files]
    assert setup_digest == hashlib.sha256((data / "setup-state.json").read_bytes()).hexdigest()
    print("COMMANDHQ PACKAGED UPDATE SIMULATION RESTART ROLLBACK OK")

    # Reproduce the exact complete journal left before an atomic replacement;
    # neither the executable nor a real updater is interrupted or replaced.
    sandbox = Path(tmp) / "commandhq-update-simulation-recovery"
    sim = [str(exe), "--update-sandbox", str(sandbox)]
    staged = simulation("stage", "absent", pair)
    journal = sandbox / "simulation.json"
    pending = sandbox / "simulation.next"
    previous = journal.read_bytes()
    record = json.loads(previous)
    record["state"] = "simulated_committed"
    record["current"] = record["candidate"]
    pending.write_bytes(json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii"))
    assert simulation("inspect")["pending_recovery"] is True
    simulation("resume", staged["record_sha256"], ok=False)
    assert journal.read_bytes() == previous
    recovered = simulation("recover", staged["record_sha256"])
    assert recovered["state"] == "simulated_committed" and not pending.exists()
    assert recovered["current_sha256"] == hashlib.sha256(PAYLOAD).hexdigest()
    rolled = simulation("rollback", recovered["record_sha256"])
    assert rolled["current_sha256"] == staged["preimage_sha256"] and rolled["high_water"] == 2
    previous = journal.read_bytes()
    pending.write_bytes(b"partial")
    simulation("recover", rolled["record_sha256"], ok=False)
    assert journal.read_bytes() == previous and pending.read_bytes() == b"partial"
    print("COMMANDHQ PACKAGED UPDATE PENDING RECOVERY AND PARTIAL REFUSAL OK")

    # data is the already marked, isolated desktop fixture used above.
    nested = data / "commandhq-update-simulation-nested"
    sim = [str(exe), "--update-sandbox", str(nested)]
    simulation("stage", "absent", pair, ok=False)
    assert not nested.exists()
    assert before == [hashlib.sha256(f.read_bytes()).hexdigest() for f in db_files]
    assert setup_digest == hashlib.sha256((data / "setup-state.json").read_bytes()).hexdigest()
    print("COMMANDHQ PACKAGED UPDATE PROFILE ANCESTOR REFUSAL OK")
