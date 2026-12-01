"""Lancer le véritable profil de démonstration et naviguer dans les modules adoptés.
Aucune clé ni URL de session dans les captures ou journaux.
"""
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, expect


def main():
    with tempfile.TemporaryDirectory(prefix="ci-recette-locale-") as tmp:
        env = dict(os.environ, TEMP=tmp, TMP=tmp, TMPDIR=tmp, PYTHONUTF8="1")
        proc = subprocess.Popen(
            [sys.executable, "-m", "outils.demo_locale", "--port", "0"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            encoding="utf-8", errors="replace", env=env,
        )
        lines = queue.Queue()
        def read():
            for line in proc.stdout:
                lines.put(line.rstrip())
            lines.put(None)
        threading.Thread(target=read, daemon=True).start()
        try:
            url = None
            deadline = time.monotonic() + 120
            prefix = "Ouvrir uniquement sur ce PC : "
            while time.monotonic() < deadline:
                line = lines.get(timeout=max(1, deadline-time.monotonic()))
                if line is None:
                    raise RuntimeError("Le lanceur s'est arrêté avant la mise à disposition du serveur")
                if line.startswith(prefix):
                    url = line[len(prefix):]
                    break
                print(line, flush=True)
            assert url, "Le serveur de recette n'a pas fourni d'URL"
            parsed = urlsplit(url)
            assert parsed.scheme == "http" and parsed.hostname == "127.0.0.1"
            base = f"http://127.0.0.1:{parsed.port}"
            out = Path("artifacts/ux-smoke")
            out.mkdir(parents=True, exist_ok=True)
            with sync_playwright() as pw:
                browser = pw.chromium.launch(headless=True)
                try:
                    page = browser.new_page(viewport={"width": 1440, "height": 1000})
                    errors = []
                    page.on("pageerror", lambda exc: errors.append(type(exc).__name__))
                    page.route("**/*", lambda route: route.continue_()
                               if route.request.url.startswith(base+"/") else route.abort())
                    page.goto(url, wait_until="domcontentloaded")
                    expect(page.locator("#map svg")).to_be_visible(timeout=20000)
                    page.locator('[data-page="automation"]').click()
                    expect(page.locator("#automation-editor")).to_be_visible(timeout=20000)
                    expect(page.locator("#auto-workflow")).to_contain_text("Conception fictive")
                    page.screenshot(path=str(out/"consolidation-automation.png"))
                    for key in ("crm", "pipeline", "commercial", "billing", "support", "marketing"):
                        with page.expect_response(lambda response: "/api/business/demo" in response.url,
                                                  timeout=20000) as response:
                            page.locator(f'[data-page="{key}"]').click()
                        assert response.value.ok, f"API fictive {key}: {response.value.status}"
                        expect(page.locator(f'[data-page="{key}"]')).to_have_attribute("aria-current","page")
                        expect(page.locator("#workbody")).to_contain_text("Données fictives uniquement", timeout=20000)
                        page.screenshot(path=str(out/f"consolidation-{key}.png"))
                    page.goto(base+"/studio/index.html",wait_until="domcontentloaded")
                    expect(page.locator("#projects")).to_contain_text("Montage fictif",timeout=20000)
                    expect(page.locator("#assets")).to_contain_text("studio-fixture.mp4",timeout=20000)
                    page.screenshot(path=str(out/"consolidation-studio.png"))
                    assert not errors, "Erreurs JavaScript dans les parcours consolidés"
                    print("Recette locale : Automation, six écrans Business et Studio accessibles",flush=True)
                finally:
                    browser.close()
        finally:
            proc.terminate()
            proc.wait(timeout=20)
            proc.stdout.close()


if __name__ == "__main__":
    main()
