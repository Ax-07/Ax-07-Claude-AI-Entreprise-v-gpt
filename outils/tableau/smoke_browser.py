"""Test UX de Command HQ dans Chromium, uniquement avec une base fictive.

Lancer depuis la racine : python -m outils.tableau.smoke_browser
Dépendance de test uniquement : pip install playwright && python -m playwright install chromium
"""
from __future__ import annotations

import os
import json
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from ai_studio.auth import login_url
from ai_studio.config import load_config
from ai_studio.db import DB, iso
from ai_studio.server import make_server


def main():
    # Le serveur ne lance pas le moteur et aucun secret externe n'est fourni.
    for k in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "STRIPE_SECRET_KEY", "BRAVE_API_KEY", "ELEVENLABS_API_KEY", "YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN"):
        os.environ.pop(k, None)
    with tempfile.TemporaryDirectory() as tmp:
        catalogue = Path(tmp) / "catalogue" / "chaines"
        catalogue.mkdir(parents=True)
        (catalogue / "demo-fr.json").write_text(json.dumps({"name": "Chaîne fictive", "language": "fr", "format": "short", "tts_provider": "openai", "voice": "marin", "active": False, "cadence_per_week": 2, "privacy": "private"}), encoding="utf-8")
        cfg = load_config(Path(tmp))
        db = DB(cfg.db_path)
        db.kv_set("last_cycle_at", iso())
        tid = db.add_task("Diagnostic fictif", "data")
        db.set_task(tid, status="blocked")
        db.add_approval("pdg", None, "decision", {"question": "Lancer le projet fictif ?"}, "Test navigateur")
        db.add_objective("Objectif fictif")
        (cfg.workspace / "rapport-demo.txt").write_text("Données fictives uniquement.", encoding="utf-8")
        db.conn.close()
        server = make_server(cfg, 0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_address[1]}"
        out = Path("artifacts/ux-smoke")
        out.mkdir(parents=True, exist_ok=True)
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                page = browser.new_page(viewport={"width": 1440, "height": 1000}, accept_downloads=True)
                errors = []
                page.on("pageerror", lambda err: errors.append(str(err)))
                # Aucune ressource ni requête réseau externe (y compris les polices).
                page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(base + "/") else route.abort())
                page.goto(login_url(cfg, base), wait_until="domcontentloaded")
                expect(page.locator("#urgenttext")).to_contain_text("1 à décider", timeout=20000)
                expect(page.locator("#map svg")).to_be_visible(timeout=20000)
                page.locator("#mapmode").select_option("supervision")
                expect(page.locator("#mapsummary")).to_contain_text("tâches bloquées")
                expect(page.locator("#labels button").first).to_be_visible()
                assert page.locator("#kpis .kpi").count() == 6
                widths = page.locator("#kpis .kpi").evaluate_all("(cards) => cards.map(c => c.getBoundingClientRect().width)")
                assert max(widths) - min(widths) < 2, f"Tuiles irrégulières : {widths}"
                page.screenshot(path=str(out / "cockpit-1440.png"), animations="disabled")
                page.locator('[data-page="agents"]').click()
                expect(page.locator("#worktitle")).to_have_text("Équipe IA")
                page.get_by_role("textbox", name="Rechercher un agent").fill("Direction")
                expect(page.locator(".teamcard").first).to_be_visible()
                page.get_by_label("Mode d’affichage").select_option("table")
                expect(page.locator("#workbody table")).to_be_visible()
                page.locator("#workbody table button").first.click()
                expect(page.locator("#workbody")).to_contain_text("Outils autorisés")
                page.locator("#workback").click()
                expect(page.locator("#worktitle")).to_have_text("Équipe IA")
                page.locator('[data-page="decisions"]').click()
                expect(page.locator("#worktitle")).to_have_text("Centre de décisions")
                page.get_by_role("button", name="Examiner et décider").first.click()
                page.get_by_role("textbox", name="Note", exact=True).fill("Oui, test fictif.")
                page.get_by_role("button", name="Répondre", exact=True).click()
                expect(page.locator("#worktitle")).to_have_text("Centre de décisions")
                expect(page.locator("#workbody")).to_contain_text("0 à décider")
                page.locator('[data-page="files"]').click()
                expect(page.locator("#workbody")).to_contain_text("rapport-demo.txt")
                with page.expect_download() as download:
                    page.get_by_role("link", name="Télécharger", exact=True).first.click()
                assert download.value.suggested_filename == "rapport-demo.txt"
                for key, title in (("sales", "Clients et commandes"), ("studio", "Studio vidéo"),
                                   ("maintenance", "Maintenance"), ("local-ai", "IA locales"), ("settings", "Paramètres"),
                                   ("objectives", "Objectifs")):
                    page.locator(f'[data-page="{key}"]').click()
                    expect(page.locator("#worktitle")).to_have_text(title)
                    expect(page.locator("#workbody")).not_to_contain_text("Chargement…")
                # Automation Center: actual UI, API and persistent offline run.
                page.locator('[data-page="automation"]').click()
                expect(page.locator("#worktitle")).to_have_text("Automation Center")
                expect(page.locator("#auto-import")).to_be_disabled()
                page.locator("#auto-new").click()
                page.get_by_label("Nom du workflow", exact=True).fill("Automation fictive Chromium")
                page.locator("#auto-add").click()
                expect(page.locator("#auto-canvas .auto-node")).to_have_count(2)
                page.locator("#auto-validate").click()
                expect(page.locator("#auto-error")).to_contain_text("missing required input")
                page.locator("#auto-connect").click()
                # Also exercise direct graph ports after removing the inspector-created link.
                page.get_by_role("button", name="Retirer", exact=True).click()
                page.locator('[data-port-out="start:event"]').click()
                expect(page.locator("#auto-port-status")).to_contain_text("Sortie sélectionnée")
                page.locator("[data-port-in]").first.click()
                page.locator("#auto-validate").click()
                expect(page.locator("#auto-status")).to_contain_text("Graphe valide")
                node = page.locator('[data-node="start"]')
                node.scroll_into_view_if_needed()
                box = node.bounding_box()
                page.mouse.move(box["x"]+20, box["y"]+20)
                page.mouse.down()
                page.mouse.move(box["x"]+60, box["y"]+45, steps=5)
                page.mouse.up()
                node.click()
                expect(page.get_by_label("Position x", exact=True)).to_have_value("70")
                node.focus()
                node.press("ArrowRight")
                expect(page.get_by_label("Position x", exact=True)).to_have_value("80")
                page.locator("#auto-save").click()
                expect(page.locator("#auto-status")).to_contain_text("Workflow enregistré · v1")
                page.get_by_label("Nom du workflow", exact=True).fill("Automation fictive v2")
                page.locator("#auto-save").click()
                expect(page.locator("#auto-status")).to_contain_text("Workflow enregistré · v2")
                page.locator("#auto-version-1").click()
                expect(page.get_by_label("Nom du workflow", exact=True)).to_have_value("Automation fictive Chromium")
                expect(page.locator("#auto-save")).to_be_disabled()
                page.locator("#auto-latest").click()
                expect(page.get_by_label("Nom du workflow", exact=True)).to_have_value("Automation fictive v2")
                page.locator("#auto-simulate").click()
                expect(page.locator("#auto-run-state")).to_contain_text("queued")
                page.locator("#auto-advance").click()
                expect(page.locator("#auto-run-state")).to_contain_text("running")
                page.locator("#auto-pause").click()
                expect(page.locator("#auto-run-state")).to_contain_text("paused")
                page.locator("#auto-resume").click()
                expect(page.locator("#auto-run-state")).to_contain_text("queued")
                page.locator("#auto-advance").click()
                expect(page.locator("#auto-run-state")).to_contain_text("succeeded")
                expect(page.locator("#auto-steps")).to_contain_text("SIMULATION:")
                page.screenshot(path=str(out / "automation-1440.png"), animations="disabled")
                page.locator("#auto-simulate").click()
                expect(page.locator("#auto-run-state")).to_contain_text("queued")
                page.locator("#auto-cancel").click()
                expect(page.locator("#auto-run-state")).to_contain_text("cancelled")
                page.locator("#auto-supervision").click()
                expect(page.locator("#worktitle")).to_have_text("Supervision des simulations")
                expect(page.locator("[data-super-run]")).to_have_count(2)
                page.locator("[data-super-run]").first.get_by_role("button", name="Examiner").click()
                expect(page.locator("#auto-timeline")).to_contain_text("created")
                page.locator("[data-super-run]").first.get_by_role("button", name="Comparer A").click()
                page.locator("[data-super-run]").last.get_by_role("button", name="Comparer B").click()
                page.locator("#auto-super-compare").click()
                expect(page.locator("#auto-compare-result")).to_contain_text("2 étapes différentes")
                page.locator("#auto-super-state").select_option("succeeded")
                page.locator("#auto-super-filter").click()
                expect(page.locator("[data-super-run]")).to_have_count(1)
                page.screenshot(path=str(out / "automation-supervision-1440.png"), animations="disabled")
                page.locator("#workback").click()
                expect(page.locator("#worktitle")).to_have_text("Automation Center")
                page.once("dialog", lambda dialog: dialog.accept("Copie Chromium"))
                page.locator("#auto-duplicate").click()
                expect(page.locator("#auto-status")).to_contain_text("Workflow dupliqué")
                expect(page.get_by_label("Nom du workflow", exact=True)).to_have_value("Copie Chromium")
                page.locator("#auto-scheduler").click()
                expect(page.locator("#worktitle")).to_have_text("Planificateur fictif")
                page.locator("#auto-schedule-kind").select_option("event")
                page.locator("#auto-schedule-create").click()
                expect(page.locator("#auto-schedule-state")).to_contain_text("paused")
                page.locator("#auto-schedule-resume").click()
                expect(page.locator("#auto-schedule-state")).to_contain_text("ready")
                page.locator("#auto-event-id").fill("chromium_event")
                page.locator("#auto-schedule-event").click()
                expect(page.locator("#auto-schedule-occurrences")).to_contain_text("event_chromium_event · queued")
                page.locator("#auto-event-id").fill("chromium_event")
                page.locator("#auto-schedule-event").click()
                expect(page.locator("#auto-schedule-occurrences .auto-panel")).to_have_count(1)
                page.locator("#auto-schedule-pause").click()
                expect(page.locator("#auto-schedule-state")).to_contain_text("paused")
                page.once("dialog", lambda dialog: dialog.accept())
                page.locator("#auto-schedule-disable").click()
                expect(page.locator("#auto-schedule-state")).to_contain_text("disabled")
                expect(page.locator("#auto-schedule-resume")).to_be_disabled()
                page.locator("#auto-schedule-kind").select_option("daily")
                page.locator("#auto-schedule-create").click()
                expect(page.locator("#auto-schedule-state")).to_contain_text("paused")
                expect(page.locator("#auto-schedule-detail")).to_contain_text("Europe/Paris")
                expect(page.locator("#auto-schedule-detail")).to_contain_text("UTC")
                page.screenshot(path=str(out / "automation-scheduler-1440.png"), animations="disabled")
                page.locator("#workback").click()
                expect(page.locator("#worktitle")).to_have_text("Automation Center")
                page.locator('[data-page="integrations"]').click()
                expect(page.locator("#workbody")).to_contain_text("Fournisseur de voix par défaut")
                expect(page.locator("#workbody")).to_contain_text("Clé absente")
                page.get_by_role("button", name="Tester la connexion ElevenLabs").click()
                expect(page.locator("#workbody")).to_contain_text("ELEVENLABS_API_KEY absente")
                page.screenshot(path=str(out / "integrations-1440.png"), animations="disabled")
                page.get_by_role("button", name="Configurer les voix").click()
                expect(page.get_by_label("Fournisseur de voix")).to_be_visible()
                page.get_by_label("Chaîne", exact=True).select_option("promo-fr")
                expect(page.get_by_label("Fournisseur de voix")).to_have_value("elevenlabs")
                # Les chaînes versionnées coexistent avec la chaîne de test : sélectionner explicitement celle-ci.
                page.get_by_label("Chaîne", exact=True).select_option("demo-fr")
                expect(page.get_by_label("Chaîne", exact=True)).to_have_value("demo-fr")
                expect(page.get_by_label("Voix", exact=True)).to_have_value("marin")
                page.get_by_label("Voix", exact=True).select_option("cedar")
                page.get_by_label("Vidéos par semaine", exact=True).fill("3")
                page.get_by_role("button", name="Enregistrer les réglages").click()
                expect(page.locator("#workbody")).to_contain_text("Réglages enregistrés")
                saved = json.loads((Path(tmp) / "config.json").read_text(encoding="utf-8"))["video"]["channels"]["demo-fr"]
                assert saved["voice"] == "cedar" and saved["cadence_per_week"] == 3
                assert saved["active"] is False
                page.screenshot(path=str(out / "studio-reglages-1440.png"), animations="disabled")
                page.get_by_label("Fournisseur de voix").select_option("elevenlabs")
                page.get_by_role("button", name="Charger les voix").click()
                expect(page.locator("#workbody")).to_contain_text("ELEVENLABS_API_KEY")
                expect(page.get_by_role("button", name="Enregistrer les réglages")).to_be_disabled()
                page.locator('[data-page="objectives"]').click()
                page.get_by_label("Nouvel objectif").fill("Créer un document de démonstration")
                page.get_by_label("Critères de réussite", exact=True).fill("Un texte sans donnée réelle.")
                page.get_by_role("button", name="Créer la mission").click()
                expect(page.locator("#workbody")).to_contain_text("Créer un document de démonstration")
                for width in (768, 375):
                    page.set_viewport_size({"width": width, "height": 900})
                    page.goto(base + "/#home", wait_until="domcontentloaded")
                    page.reload(wait_until="domcontentloaded")
                    expect(page.locator("#urgenttext")).to_contain_text("à décider", timeout=20000)
                    assert page.locator(".side").bounding_box()["height"] < 110, "Menu fermé trop haut"
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), "Débordement horizontal"
                    if width <= 1020:
                        page.locator("#navtoggle").click()
                        expect(page.locator('[data-page="missions"]')).to_be_visible()
                        page.locator("#navtoggle").click()
                    expect(page.locator("#toast")).not_to_be_visible()
                    page.screenshot(path=str(out / f"cockpit-{width}.png"), animations="disabled")
                    page.screenshot(path=str(out / f"cockpit-{width}-complet.png"), full_page=True, animations="disabled")
                assert not errors, f"Exceptions JavaScript : {errors}"
                browser.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)


if __name__ == "__main__":
    main()
