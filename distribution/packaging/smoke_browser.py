"""Real installed Chromium/Chrome against packaged executable; never log bootstrap."""
import os
import queue
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright

root = Path(sys.argv[1]).resolve()
exe = root / ("CommandHQ-Development.exe" if os.name == "nt" else "CommandHQ-Development")
with tempfile.TemporaryDirectory(prefix="Command HQ Chromium é ") as tmp:
    data = Path(tmp) / "Entreprise fictive"
    cmd = [str(exe), "--data-dir", str(data), "--no-browser"]
    proc = subprocess.Popen(cmd + ["--ci-browser-pipe"], stdout=subprocess.PIPE,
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
                page.wait_for_function("location.hash === '' && document.title !== 'Command HQ - connexion locale'", timeout=15000)
                stage = "desktop-notification"
                page.wait_for_function("document.querySelector('#desktop-notice')?.dataset.state === 'running'", timeout=15000)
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
            except Exception as exc:
                # Log only fixed stage and exception class; never the URL, token or body.
                raise RuntimeError("Packaged Chromium security smoke failed at " + stage + " (" + type(exc).__name__ + ")") from None
            finally:
                ctx.close()
                browser.close()
        print("COMMANDHQ PACKAGED CHROMIUM OK")
    finally:
        proc.kill()
        proc.communicate(timeout=15)
    import hashlib
    import json
    state = data / "desktop-state.json"
    assert json.loads(state.read_bytes())["state"] == "running"
    db_files = [data / "data/studio.db", data / "data/studio.db.development.sha256"]
    before = [hashlib.sha256(f.read_bytes()).hexdigest() for f in db_files]
    restarted = subprocess.Popen(cmd + ["--ci-browser-pipe"], stdout=subprocess.PIPE,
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
                page.wait_for_function("document.querySelector('#desktop-notice')?.dataset.state === 'recovered'", timeout=15000)
                stage = "dashboard-navigation"
                with ctx.expect_page() as tab:
                    page.locator("#open-dashboard").click()
                dashboard = tab.value
                # A popup can initially expose about:blank with DOMContentLoaded
                # before its real navigation commits. Wait for the exact local URL.
                dashboard.wait_for_url(origin2 + "/", wait_until="domcontentloaded", timeout=15000)
                dashboard.wait_for_function("document.title === 'Command HQ — AI Enterprise Studio'", timeout=15000)
                assert dashboard.url == origin2 + "/"
                dashboard_status = dashboard.evaluate("async () => { const r = await fetch('/api/status'); return [r.status, await r.json()]; }")
                assert dashboard_status[0] == 200 and dashboard_status[1]["provider"] == "disabled"
                assert dashboard_status[1]["budget"]["day_limit"] == 0
                dashboard.close()
                stage = "authenticated-clean-stop"
                page.locator("#stop-desktop").click()
                page.wait_for_function("document.querySelector('#desktop-notice')?.dataset.state === 'stopping'", timeout=15000)
            except Exception as exc:
                raise RuntimeError("Packaged desktop smoke failed at " + stage + " (" + type(exc).__name__ + ")") from None
            finally:
                ctx.close()
                browser.close()
        assert restarted.wait(timeout=20) == 0
        assert json.loads(state.read_bytes())["state"] == "stopped"
        assert before == [hashlib.sha256(f.read_bytes()).hexdigest() for f in db_files]
        print("COMMANDHQ PACKAGED CRASH RECOVERY OK")
        print("COMMANDHQ PACKAGED DESKTOP LIFECYCLE OK")
    finally:
        if restarted.poll() is None:
            restarted.kill()
        restarted.communicate(timeout=15)
