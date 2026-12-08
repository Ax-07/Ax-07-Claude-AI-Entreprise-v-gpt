"""Accueil du studio : « Ajouter au montage » sur une vidéo de l'agent et sur une image validée (08/12/2026).

Vraie vidéo MP4 et vraie image PNG produites par FFmpeg (aucun réseau), vrai serveur, vrai Chromium.
"""
import hashlib
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
from playwright.sync_api import sync_playwright, expect
from ai_studio import auth
from ai_studio.config import load_config
from ai_studio.db import DB, iso
from ai_studio.server import make_server


def ffmpeg(*args):
    exe = shutil.which("ffmpeg")
    assert exe, "FFmpeg requis pour ce parcours"
    subprocess.run([exe, "-v", "error", "-y", *args], check=True, timeout=60)


def main():
    with tempfile.TemporaryDirectory(prefix="studio-import-") as tmp:
        cfg = load_config(Path(tmp))
        db = DB(cfg.db_path)
        srv = None
        try:
            vid = db.run("INSERT INTO videos(channel, slug, title, status, created_at, updated_at) "
                         "VALUES ('promo-fr', 'clip-fictif', 'Clip fictif de l’agent', 'published', ?, ?)", (iso(), iso()))
            folder = Path(cfg.data_dir) / "videos" / str(vid)
            folder.mkdir(parents=True)
            video = folder / "video.mp4"
            ffmpeg("-f", "lavfi", "-i", "color=c=blue:s=320x568:d=1", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(video))
            db.run("UPDATE videos SET file=?, sha256=? WHERE id=?", (str(video), hashlib.sha256(video.read_bytes()).hexdigest(), vid))
            image = Path(cfg.data_dir) / "medias" / "capture.png"
            image.parent.mkdir(parents=True, exist_ok=True)
            ffmpeg("-f", "lavfi", "-i", "color=c=red:s=64x64", "-frames:v", "1", str(image))
            mid = db.run("INSERT INTO medias(file, sha256, title, source, status, width, height, created_at, updated_at) "
                         "VALUES (?, ?, 'Capture fictive', 'proprietaire', 'approved', 64, 64, ?, ?)",
                         (str(image), hashlib.sha256(image.read_bytes()).hexdigest(), iso(), iso()))
            srv = make_server(cfg, 0)
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            base = f"http://127.0.0.1:{srv.server_address[1]}"
            with sync_playwright() as pw:
                browser = pw.chromium.launch()
                page = browser.new_context(viewport={"width": 1440, "height": 900}).new_page()
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                assert page.goto(auth.login_url(cfg, base)).status == 200
                page.goto(base + "/studio/index.html")
                card = page.locator(f'[data-video="{vid}"]')
                expect(card).to_contain_text("Clip fictif de l’agent", timeout=20000)
                card.get_by_role("button", name="Ajouter au montage : Clip fictif de l’agent").click()
                expect(card).to_contain_text(f"Dans la médiathèque : agent-{vid}-clip-fictif.mp4 (droits à déclarer)", timeout=20000)
                expect(page.locator("#assets")).to_contain_text(f"agent-{vid}-clip-fictif.mp4", timeout=20000)
                row = page.locator(f'[data-media="{mid}"]')
                row.get_by_role("button", name="Ajouter au montage : Capture fictive").click()
                expect(row).to_contain_text("Dans la médiathèque : capture.png", timeout=20000)
                expect(page.locator("#assets")).to_contain_text("capture.png")
                # Deuxième clic : aucun doublon dans la médiathèque.
                card.get_by_role("button", name="Ajouter au montage : Clip fictif de l’agent").click()
                expect(card).to_contain_text("Dans la médiathèque", timeout=20000)
                assert len(page.request.get(base + "/api/studio-edit/assets").json()) == 2
                assert not errors, errors
                browser.close()
            print("COMMANDHQ STUDIO IMPORT CHROMIUM OK")
        finally:
            if srv is not None:
                srv.shutdown(); srv.server_close()
            db.conn.close()


if __name__ == "__main__":
    main()
