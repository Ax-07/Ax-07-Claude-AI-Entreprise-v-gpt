"""Recette du véritable lanceur individuel, en sous-processus et Chromium natif.
Aucune clé réelle, aucun accès au profil de l'installation.
"""
from contextlib import closing
import json
import os
from pathlib import Path
import queue
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, expect


def main():
    with tempfile.TemporaryDirectory(prefix="ci-individuel-") as tmp:
        parent = Path(tmp).resolve()
        sentinel = parent / "installation-a-ne-pas-ouvrir"
        sentinel.mkdir()
        (sentinel / "config.json").write_text("CONFIGURATION INVALIDE VOLONTAIRE", encoding="utf-8")
        (sentinel / ".env").write_text("ANTHROPIC_API_KEY=sentinel-fictif", encoding="utf-8")
        before = {p.name: p.read_bytes() for p in sentinel.iterdir()}
        env = dict(os.environ, TEMP=tmp, TMP=tmp, TMPDIR=tmp, PYTHONUTF8="1",
                   AI_STUDIO_HOME=str(sentinel), ANTHROPIC_API_KEY="sentinel-heritage-fictif",
                   OPENAI_API_KEY="sentinel-openai-fictif")
        proc = subprocess.Popen(
            [sys.executable, "-m", "outils.local.recette_individuelle", "--port", "0"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            encoding="utf-8", errors="replace", env=env)
        lines = queue.Queue()

        def read():
            for line in proc.stdout:
                lines.put(line.rstrip())
            lines.put(None)

        reader = threading.Thread(target=read, daemon=True)
        reader.start()
        root = url = None
        try:
            deadline = time.monotonic() + 60
            while time.monotonic() < deadline:
                line = lines.get(timeout=max(1, deadline-time.monotonic()))
                if line is None:
                    raise RuntimeError("Le lanceur s'est arrêté avant son lien local")
                if line.startswith("Profil neuf conservé : "):
                    root = Path(line.split(" : ", 1)[1]).resolve()
                if line.startswith("Ouvrir uniquement sur ce PC : "):
                    url = line.split(" : ", 1)[1]
                    break
            assert root and url and root.parent == parent and root != sentinel
            assert not (root / ".env").exists()
            config = json.loads((root / "config.json").read_text(encoding="utf-8"))
            assert config.get("runtime", {}).get("selected_text_enabled") is not True
            if os.name == "nt":
                from ai_studio.distribution_acl import current_sid, verify_private
                verify_private(root, current_sid(), root=True)
            parsed = urlsplit(url)
            assert parsed.scheme == "http" and parsed.hostname == "127.0.0.1" and parsed.port
            base = f"http://127.0.0.1:{parsed.port}"
            errors, unexpected = [], []
            with sync_playwright() as pw:
                browser = pw.chromium.launch()
                try:
                    context = browser.new_context()
                    def restrict(route):
                        if route.request.url.startswith(base + "/"):
                            route.continue_()
                        else:
                            unexpected.append("destination externe")
                            route.abort()
                    context.route("**/*", restrict)
                    page = context.new_page()
                    page.on("pageerror", lambda exc: errors.append(type(exc).__name__))
                    assert page.goto(base + "/").status == 401
                    assert page.goto(url).status == 200
                    expect(page.locator("#agent option[value=data]")).to_have_count(1)
                    expect(page.locator("#create-button")).to_be_enabled()
                    page.locator("#agent").select_option("data")
                    page.locator("#title").fill("Recette du lanceur")
                    page.locator("#description").fill("Consigne fictive sans donnée réelle.")
                    page.locator("#create-button").click()
                    expect(page.locator("#message")).to_have_text("Tâche enregistrée localement.")
                    expect(page.locator("#execute")).to_be_visible()
                    expect(page.locator("#execute-button")).to_be_enabled()
                    tid = int(page.locator("#tasks").input_value())
                    db_path = root / "data" / "studio.db"
                    with closing(sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True)) as db:
                        assert db.execute("SELECT COUNT(*) FROM budget_operations").fetchone()[0] == 0
                    page.locator("#budget").fill("0.05")
                    page.locator("#consent").check()
                    page.locator("#execute-button").click()
                    expect(page.locator("#task-result")).to_have_text(
                        "RECETTE FICTIVE — résultat de contrôle local, sans appel fournisseur.")
                    expect(page.locator("#message")).to_have_text("État enregistré : done")
                    expect(page.locator("#execute")).to_be_hidden()
                    expect(page.locator("#refresh")).to_be_enabled()
                    assert not errors and not unexpected
                    with closing(sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True)) as db:
                        status, result, attempts = db.execute(
                            "SELECT status,result,attempts FROM tasks WHERE id=?", (tid,)).fetchone()
                        assert status == "done" and attempts == 1 and result.startswith("RECETTE FICTIVE")
                        assert db.execute("SELECT COUNT(*) FROM budget_operations").fetchone()[0] == 1
                    page.locator("#logout").click()
                    expect(page.locator("#create")).to_have_count(0)
                    assert context.request.get(base + "/api/tasks").status == 401
                    context.close()
                finally:
                    browser.close()
            assert {p.name: p.read_bytes() for p in sentinel.iterdir()} == before
            assert proc.poll() is None
            print("COMMANDHQ INDIVIDUAL LOCAL LAUNCHER OK", os.name, flush=True)
        finally:
            # Arrêt de nettoyage du sous-processus de recette après révocation.
            # L'arrêt normal pendant un appel est testé séparément par le socle.
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=15)
            reader.join(5)
            proc.stdout.close()


if __name__ == "__main__":
    main()
