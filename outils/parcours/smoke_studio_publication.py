"""Montage → Centre de décisions (refonte du studio, étape 3b) : bouton, formulaire, état, accueil « À valider ».

Export « rendu » fictif préparé sans FFmpeg (même fixture que tests/video/test_studio_publication.py) ; aucun envoi réel.
"""
from pathlib import Path
import sys
import tempfile
import threading
from playwright.sync_api import sync_playwright, expect
from ai_studio import auth
from ai_studio.config import load_config
from ai_studio.db import DB
from ai_studio.server import make_server

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))
from video.test_studio_publication import PublicationTest  # noqa: E402


def main():
    with tempfile.TemporaryDirectory(prefix="studio-publication-") as tmp:
        fixture = PublicationTest()
        fixture.cfg = load_config(Path(tmp))
        fixture.db = DB(fixture.cfg.db_path)
        srv = None
        try:
            eid, _ = fixture.export()
            pid = fixture.store.list()[0]["id"]
            srv = make_server(fixture.cfg, 0)
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            base = f"http://127.0.0.1:{srv.server_address[1]}"
            with sync_playwright() as pw:
                browser = pw.chromium.launch()
                page = browser.new_context(viewport={"width": 1440, "height": 900}).new_page()
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                assert page.goto(auth.login_url(fixture.cfg, base)).status == 200
                page.goto(base + "/studio/montage.html?project=" + pid)
                expect(page.locator("#workspace")).to_be_visible(timeout=20000)
                page.locator("#export-panel summary").click()
                row = page.locator(f'[data-export-id="{eid}"]')
                expect(row).to_contain_text("Export validé", timeout=20000)
                row.get_by_role("button", name="Envoyer l’export " + eid[:8] + " à la validation").click()
                expect(page.locator("#publish-form")).to_be_visible()
                expect(page.locator("#publish-title")).to_have_value("Teaser fictif")
                page.get_by_label("Titre de la vidéo").fill("Teaser fictif de lancement")
                page.get_by_label("Mots-clés (séparés par des virgules)").fill("teaser, lancement")
                page.get_by_label("Visibilité").select_option("unlisted")
                page.locator("#publish-confirm").check()
                page.get_by_role("button", name="Envoyer au Centre de décisions").click()
                expect(page.locator("#export-status")).to_contain_text("Demande #1 créée", timeout=20000)
                expect(row).to_contain_text("En attente de décision (demande #1)")
                expect(row.get_by_role("button", name="Envoyer l’export " + eid[:8] + " à la validation")).to_have_count(0)
                a = fixture.db.approval(1)
                assert (a["action"], a["agent"]) == ("youtube_upload", "proprietaire")
                page.goto(base + "/studio/index.html")
                expect(page.locator("#review")).to_contain_text("Teaser fictif de lancement", timeout=20000)
                expect(page.locator("#review-count")).to_have_text("1")
                assert not errors, errors
                browser.close()
            print("COMMANDHQ STUDIO PUBLICATION CHROMIUM OK")
        finally:
            if srv is not None:
                srv.shutdown(); srv.server_close()
            fixture.db.conn.close()


if __name__ == "__main__":
    main()
