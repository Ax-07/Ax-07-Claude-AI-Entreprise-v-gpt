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
    for k in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "STRIPE_SECRET_KEY", "BRAVE_API_KEY", "ELEVENLABS_API_KEY", "YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN", "RUNWAYML_API_SECRET"):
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
                def log_preview(response):
                    if response.url.startswith(base+"/api/creative/jobs/") and response.url.endswith("/preview"):
                        print("Creative preview HTTP:",response.request.resource_type,
                              response.status,response.headers.get("content-type"),flush=True)
                page.on("response",log_preview)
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
                page.locator('[data-page="creative"]').click()
                expect(page.locator("#worktitle")).to_have_text("Command HQ Creative")
                expect(page.locator("#workbody")).to_contain_text("SIMULATION UNIQUEMENT")
                page.get_by_label("Fournisseur Creative").select_option("runway")
                page.get_by_label("Mode de génération").select_option("image_to_video")
                page.get_by_label("Modèle Creative").select_option("gen4_turbo")
                page.get_by_label("Prompt Creative").fill("Image fictive")
                expect(page.locator("#creative-quote")).to_contain_text("0,25")
                page.get_by_role("button",name="Vérifier le devis").click()
                expect(page.locator("#creative-quote")).to_contain_text("Devis vérifié")
                page.get_by_label("Prompt Creative").fill("Image fictive modifiée")
                expect(page.locator("#creative-quote")).to_contain_text("Estimation indicative")
                page.get_by_role("button",name="Préparer la demande").click()
                expect(page.get_by_role("button",name="Valider la simulation")).to_be_disabled()
                page.get_by_text("Validation financière propriétaire",exact=True).click()
                page.get_by_label("Identifiant de tâche financière").fill("1")
                page.get_by_role("button",name="Préparer le devis financier").click()
                expect(page.locator("[data-creative-job]").first).to_contain_text("R05 requis")
                expect(page.get_by_role("button",name="Autoriser le devis financier")).to_have_count(0)
                page.once("dialog",lambda d:d.accept())
                page.get_by_role("button",name="Annuler",exact=True).click()
                expect(page.locator("[data-creative-job]").first).to_contain_text("Annulé")
                page.get_by_label("Fournisseur Creative").select_option("demo")
                page.get_by_label("Prompt Creative").fill("Vidéo fictive navigateur")
                page.get_by_role("button",name="Préparer la demande").click()
                page.get_by_label("Confirmer cette simulation").check()
                page.get_by_role("button",name="Valider la simulation").click()
                page.get_by_role("button",name="Soumettre la simulation").click()
                page.get_by_role("button",name="Suivre la génération").click()
                expect(page.locator("[data-creative-job]").first).to_contain_text("En cours")
                page.get_by_role("button",name="Suivre la génération").click()
                page.get_by_role("button",name="Récupérer le média").click()
                video=page.locator("#workbody video")
                expect(video).to_be_visible(timeout=30000)
                response=page.request.get(base+video.get_attribute("src"))
                assert response.ok and response.headers["content-type"]=="video/mp4"
                assert response.body()[4:8]==b"ftyp"
                partial=page.request.get(base+video.get_attribute("src"),headers={"Range":"bytes=4-7"})
                assert partial.status==206 and partial.body()==b"ftyp"
                expect(page.get_by_role("link",name="Ouvrir le MP4 vérifié")).to_be_visible()
                if video.evaluate("(v) => !!v.canPlayType(\x27video/mp4; codecs=\"avc1.42E01E\"\x27)"):
                    page.wait_for_function("() => {const v=document.querySelector(\x27#workbody video\x27);return v && v.readyState>=2 && v.videoWidth===160 && Math.abs(v.duration-2)<0.2;}",timeout=15000)
                    video.evaluate("async v => {v.muted=true;await v.play();}")
                    page.wait_for_function("() => document.querySelector(\x27#workbody video\x27).currentTime>0.1",timeout=10000)
                    video.evaluate("v => v.pause()")
                    print("Creative : décodage et lecture Chromium H.264 validés")
                else:
                    print("Creative : codec H.264 absent de Chromium, octets/range validés ; décodage FFmpeg en CI Python")
                page.reload(wait_until="domcontentloaded")
                expect(page.locator("#workbody video")).to_be_visible(timeout=20000)
                page.screenshot(path=str(out/"creative-1440.png"),animations="disabled")
                page.get_by_label("Fournisseur Creative").select_option("demo")
                page.get_by_label("Mode de génération").select_option("text_to_image")
                expect(page.get_by_label("Modèle Creative")).to_have_value("demo-image")
                expect(page.get_by_label("Nombre d’images Creative")).to_have_value("1")
                page.get_by_label("Format Creative").select_option("1:1")
                page.get_by_label("Prompt Creative").fill("PNG fictif navigateur")
                expect(page.locator("#creative-quote")).to_contain_text("512 × 512")
                page.get_by_role("button",name="Vérifier le devis").click()
                expect(page.locator("#creative-quote")).to_contain_text("Devis vérifié")
                page.get_by_role("button",name="Préparer la demande").click()
                image_card=page.locator("[data-creative-job]").filter(has_text="PNG fictif navigateur")
                expect(image_card.get_by_role("button",name="Valider la simulation")).to_be_disabled()
                image_card.get_by_label("Confirmer cette simulation").check()
                image_card.get_by_role("button",name="Valider la simulation").click()
                image_card.get_by_role("button",name="Soumettre la simulation").click()
                image_card.get_by_role("button",name="Suivre la génération").click()
                image_card.get_by_role("button",name="Suivre la génération").click()
                # Capture the actual browser image response, not a successful
                # independent GET that could conceal a failed first preview.
                image_id=image_card.get_attribute("data-creative-job")
                preview_url=base+"/api/creative/jobs/"+image_id+"/preview"
                img=image_card.get_by_alt_text("Aperçu PNG fictif vérifié")
                try:
                    with page.expect_response(lambda r:r.url==preview_url and r.request.resource_type=="image",timeout=30000) as captured:
                        image_card.get_by_role("button",name="Récupérer le média").click()
                    received=captured.value
                    print("Creative PNG Chromium : HTTP",received.status,received.headers.get("content-type"),flush=True)
                    assert received.ok, "Preview PNG navigateur : HTTP "+str(received.status)+" "+received.text()[:300]
                    assert received.headers.get("content-type")=="image/png"
                    assert received.body().startswith(b"\x89PNG\r\n\x1a\n")
                    expect(img).to_be_visible(timeout=20000)
                    page.wait_for_function("() => [...document.images].some(i=>i.alt==='Aperçu PNG fictif vérifié' && i.complete && i.naturalWidth===512 && i.naturalHeight===512)")
                    png=page.request.get(base+img.get_attribute("src"))
                    assert png.ok and png.headers["content-type"]=="image/png" and png.body().startswith(b"\x89PNG\r\n\x1a\n")
                except Exception:
                    print("Creative PNG Chromium : état DOM",img.evaluate_all("(images)=>images.map(i=>({complete:i.complete,width:i.naturalWidth,height:i.naturalHeight}))"),flush=True)
                    page.screenshot(path=str(out/"creative-png-failure.png"),animations="disabled")
                    raise
                page.reload(wait_until="domcontentloaded")
                expect(img).to_be_visible(timeout=20000)
                page.screenshot(path=str(out/"creative-image-1440.png"),animations="disabled")
                print("Creative F : PNG réel décodé par Chromium, approbation et persistance validées")
                page.get_by_label("Fournisseur Creative").select_option("elevenlabs")
                page.get_by_label("Mode de génération").select_option("text_to_speech")
                expect(page.get_by_label("Modèle Creative")).to_have_value("fixture-tts")
                page.get_by_label("Référence audio fictive").select_option("fixture-voice-b")
                page.get_by_label("Durée Creative").select_option("2")
                page.get_by_label("Prompt Creative").fill("WAV fictif navigateur")
                expect(page.locator("#creative-quote")).to_contain_text("WAV fictif PCM16")
                page.get_by_role("button",name="Vérifier le devis").click()
                expect(page.locator("#creative-quote")).to_contain_text("Devis vérifié")
                page.get_by_role("button",name="Préparer la demande").click()
                audio_card=page.locator("[data-creative-job]").filter(has_text="WAV fictif navigateur")
                expect(audio_card.get_by_role("button",name="Valider la simulation")).to_be_disabled()
                audio_card.get_by_label("Confirmer cette simulation").check()
                audio_card.get_by_role("button",name="Valider la simulation").click()
                audio_card.get_by_role("button",name="Soumettre la simulation").click()
                audio_card.get_by_role("button",name="Suivre la génération").click()
                audio_card.get_by_role("button",name="Suivre la génération").click()
                audio_id=audio_card.get_attribute("data-creative-job")
                audio_url=base+"/api/creative/jobs/"+audio_id+"/preview"
                audio=audio_card.get_by_label("Aperçu WAV fictif vérifié")
                try:
                    with page.expect_response(lambda r:r.url==audio_url and r.request.resource_type=="media",timeout=30000) as captured:
                        audio_card.get_by_role("button",name="Récupérer le média").click()
                    received=captured.value
                    print("Creative WAV Chromium : HTTP",received.status,received.headers.get("content-type"),flush=True)
                    assert received.status in (200,206), "Preview WAV navigateur : HTTP "+str(received.status)+" "+received.text()[:300]
                    assert received.headers.get("content-type")=="audio/wav"
                    expect(audio).to_be_visible(timeout=20000)
                    page.wait_for_function("id => {const a=document.querySelector('[data-creative-job=\"'+id+'\"] audio');return a && a.readyState>=1 && Math.abs(a.duration-2)<0.05;}",arg=audio_id)
                    wav=page.request.get(base+audio.get_attribute("src"))
                    assert wav.ok and wav.headers["content-type"]=="audio/wav" and wav.body()[:4]==b"RIFF"
                    audio.evaluate("(a) => a.play()")
                    page.wait_for_function("id => {const a=document.querySelector('[data-creative-job=\"'+id+'\"] audio');return a && a.currentTime>0.1;}",arg=audio_id)
                    audio.evaluate("(a) => a.pause()")
                except Exception:
                    print("Creative WAV Chromium : état DOM",audio.evaluate_all("(els)=>els.map(a=>({readyState:a.readyState,networkState:a.networkState,duration:a.duration,error:a.error?.code}))"),flush=True)
                    page.screenshot(path=str(out/"creative-wav-failure.png"),animations="disabled")
                    raise
                page.reload(wait_until="domcontentloaded")
                expect(audio).to_be_visible(timeout=20000)
                page.screenshot(path=str(out/"creative-audio-1440.png"),animations="disabled")
                print("Creative G : WAV réel décodé et lu par Chromium, approbation et persistance validées")
                page.get_by_label("Fournisseur Creative").select_option("elevenlabs")
                page.get_by_label("Mode de génération").select_option("speech_to_text")
                expect(page.get_by_label("Modèle Creative")).to_have_value("fixture-stt")
                page.get_by_label("Référence audio fictive").select_option("fixture-audio-b")
                page.get_by_label("Prompt Creative").fill("Transcription fictive navigateur")
                expect(page.locator("#creative-quote")).to_contain_text("Transcription JSON fictive")
                page.get_by_role("button",name="Préparer la demande").click()
                transcript=page.locator("[data-creative-job]").filter(has_text="Transcription fictive navigateur")
                expect(transcript.get_by_role("button",name="Valider la simulation")).to_be_disabled()
                transcript.get_by_label("Confirmer cette simulation").check()
                transcript.get_by_role("button",name="Valider la simulation").click()
                transcript.get_by_role("button",name="Soumettre la simulation").click()
                transcript.get_by_role("button",name="Suivre la génération").click()
                transcript.get_by_role("button",name="Suivre la génération").click()
                transcript.get_by_role("button",name="Récupérer le média").click()
                transcript.get_by_text("Transcription fictive vérifiée",exact=True).click()
                expect(transcript.get_by_text("Fictional segment A. Fictional segment B.",exact=True)).to_be_visible(timeout=20000)
                page.reload(wait_until="domcontentloaded")
                transcript.get_by_text("Transcription fictive vérifiée",exact=True).click()
                expect(transcript.get_by_text("Fictional segment A. Fictional segment B.",exact=True)).to_be_visible(timeout=20000)
                print("Creative G : transcription JSON fictive vérifiée et persistante")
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
                    page.goto(base + "/#creative",wait_until="domcontentloaded")
                    expect(page.locator("#workbody video")).to_be_visible(timeout=20000)
                    expect(page.get_by_alt_text("Aperçu PNG fictif vérifié")).to_be_visible(timeout=20000)
                    expect(page.get_by_label("Aperçu WAV fictif vérifié")).to_be_visible(timeout=20000)
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), "Débordement Creative"
                    page.screenshot(path=str(out / f"creative-{width}.png"),animations="disabled")
                assert not errors, f"Exceptions JavaScript : {errors}"
                browser.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)


if __name__ == "__main__":
    main()
