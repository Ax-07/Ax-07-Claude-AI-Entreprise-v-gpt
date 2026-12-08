"""Timeline du montage (refonte, étape 2) : poignées de coupe, aimantation, raccourcis clavier.

Projet et média fictifs (silence WAV de 8 s) dans un dossier temporaire ; aucun réseau, aucun rendu.
"""
import io
from pathlib import Path
import tempfile
import threading
import wave
from playwright.sync_api import sync_playwright, expect
from ai_studio import auth
from ai_studio.config import load_config
from ai_studio.db import DB
from ai_studio.server import make_server
from ai_studio.studio import media
from ai_studio.studio.repository import Store, EMPTY_LICENSE

TICKS = 240000
ZOOM = 80  # px/s, valeur par défaut de l'éditeur


def silence(seconds):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000)
        w.writeframes(b"\0\0" * 8000 * seconds)
    return buf.getvalue()


def clips(store, pid):
    doc = store.get(pid)["document"]
    return sorted(((c["start"], c["source_in"], c["duration"]) for t in doc["tracks"] for c in t["clips"]))


def main():
    with tempfile.TemporaryDirectory(prefix="studio-timeline-") as tmp:
        cfg = load_config(Path(tmp))
        db = DB(cfg.db_path)
        srv = None
        try:
            store = Store(cfg)
            raw = silence(8)
            a = media.import_stream(cfg, store, io.BytesIO(raw), "silence-fictif.wav", len(raw))
            store.set_license(a["id"], {**EMPTY_LICENSE, "status": "owned"}, EMPTY_LICENSE)
            pid = store.create("Timeline fictive")["id"]
            vertical = store.create("Short fictif", "9:16")["id"]
            srv = make_server(cfg, 0)
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            base = f"http://127.0.0.1:{srv.server_address[1]}"
            with sync_playwright() as pw:
                browser = pw.chromium.launch()
                page = browser.new_context(viewport={"width": 1440, "height": 900}).new_page()
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                assert page.goto(auth.login_url(cfg, base)).status == 200
                page.goto(base + "/studio/montage.html?project=" + pid)
                expect(page.locator("#workspace")).to_be_visible(timeout=20000)

                def saved(revision):
                    expect(page.locator("#status")).to_have_text("Enregistré · Révision " + str(revision), timeout=20000)

                page.get_by_label("Nouvelle piste").select_option("audio")
                page.get_by_role("button", name="Ajouter une piste").click(); saved(2)
                page.get_by_role("button", name="Ajouter silence-fictif.wav").click(); saved(3)
                assert clips(store, pid) == [(0, 0, 8 * TICKS)]

                # Poignée de fin : glisser de 2 s vers la gauche.
                clip = page.locator("#timeline-grid [data-clip]")
                box = clip.locator('[data-trim="end"]').bounding_box()
                y = box["y"] + box["height"] / 2
                page.mouse.move(box["x"] + 4, y); page.mouse.down()
                page.mouse.move(box["x"] + 4 - ZOOM, y, steps=4); page.mouse.move(box["x"] + 4 - 2 * ZOOM, y, steps=4)
                page.mouse.up(); saved(4)
                assert clips(store, pid) == [(0, 0, 6 * TICKS)], clips(store, pid)

                # Raccourci [ : début du clip à la tête de lecture (1 s) ; le temps source suit.
                page.locator("#timeline-grid [data-clip]").click()
                page.locator("#time").fill("1"); page.locator("#time").press("Enter")
                page.locator("#timeline-grid [data-clip]").focus()
                page.keyboard.press("["); saved(5)
                assert clips(store, pid) == [(TICKS, TICKS, 5 * TICKS)], clips(store, pid)

                # S scinde à 3 s, Suppr retire la partie droite (sélectionnée après la scission).
                page.locator("#time").fill("3"); page.locator("#time").press("Enter")
                page.locator("#timeline-grid [data-clip]").focus()
                page.keyboard.press("s"); saved(6)
                assert len(clips(store, pid)) == 2
                page.keyboard.press("Delete"); saved(7)
                assert clips(store, pid) == [(TICKS, TICKS, 2 * TICKS)], clips(store, pid)

                # Annuler / rétablir au clavier.
                page.keyboard.press("Control+z")
                expect(page.locator("#timeline-grid [data-clip]")).to_have_count(2, timeout=20000)
                page.keyboard.press("Control+Shift+z")
                expect(page.locator("#timeline-grid [data-clip]")).to_have_count(1, timeout=20000)

                # Second clip à 6 s, puis glissé près de la fin du premier (3 s + 5 px) : aimanté sur 3 s.
                page.locator("#time").fill("6"); page.locator("#time").press("Enter")
                page.get_by_role("button", name="Ajouter silence-fictif.wav").click()
                expect(page.locator("#timeline-grid [data-clip]")).to_have_count(2, timeout=20000)
                second = page.locator("#timeline-grid [data-clip]").nth(1)
                expect(second).to_have_css("left", str(6 * ZOOM) + "px")
                lane = page.locator("#timeline-grid .lane").first
                second.drag_to(lane, source_position={"x": 10, "y": 20}, target_position={"x": 3 * ZOOM + 10 + 5, "y": 20})
                expect(second).to_have_css("left", str(3 * ZOOM) + "px", timeout=20000)
                assert clips(store, pid) == [(TICKS, TICKS, 2 * TICKS), (3 * TICKS, 0, 8 * TICKS)], clips(store, pid)

                # Navigation : début, point de montage suivant, image suivante, fin.
                page.locator("#timeline-scroll").focus()
                page.keyboard.press("Home"); expect(page.locator("#time")).to_have_value("0")
                page.keyboard.press("ArrowDown"); expect(page.locator("#time")).to_have_value("1")
                page.keyboard.press("ArrowDown"); expect(page.locator("#time")).to_have_value("3")
                page.keyboard.press("Shift+ArrowRight"); expect(page.locator("#time")).to_have_value("4")
                page.keyboard.press("End"); expect(page.locator("#time")).to_have_value("11")
                page.keyboard.press("-"); expect(page.locator("#zoom-value")).to_have_text("70 px/s")

                # Les raccourcis ne s'appliquent pas pendant la saisie.
                page.locator("#timeline-grid [data-clip]").first.click(); page.locator("#search").focus(); page.keyboard.press("Delete")
                expect(page.locator("#search")).to_be_focused()
                assert len(clips(store, pid)) == 2

                page.locator("#shortcuts summary").click()
                expect(page.locator("#shortcuts")).to_contain_text("Scinder le clip sélectionné")
                # Projet 9:16 : badge, moniteur vertical, dimensions réelles de chaque qualité.
                page.goto(base + "/studio/montage.html?project=" + vertical)
                expect(page.locator("#project-format")).to_have_text("9:16", timeout=20000)
                expect(page.locator("#export-profile option[value=draft]")).to_have_text("Brouillon · 480×852")
                expect(page.locator("#export-profile option[value=high]")).to_have_text("Haute · 1080×1920")
                box = page.locator("#monitor").bounding_box()
                assert box["height"] > box["width"] * 1.5, box
                page.screenshot(path=str(Path(tempfile.gettempdir()) / "studio-vertical.png"))
                assert not errors, errors
                browser.close()
            print("COMMANDHQ STUDIO TIMELINE CHROMIUM OK")
        finally:
            if srv is not None:
                srv.shutdown(); srv.server_close()
            db.conn.close()


if __name__ == "__main__":
    main()
