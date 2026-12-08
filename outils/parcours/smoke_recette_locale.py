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
            [sys.executable, "-m", "outils.local.demo_locale", "--port", "0"],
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
            export_path = None
            deadline = time.monotonic() + 120
            prefix = "Ouvrir uniquement sur ce PC : "
            while time.monotonic() < deadline:
                line = lines.get(timeout=max(1, deadline-time.monotonic()))
                if line is None:
                    raise RuntimeError("Le lanceur s'est arrêté avant la mise à disposition du serveur")
                if line.startswith("Export Studio ordinaire fictif vérifié : "):
                    export_path = Path(line.split(" : ",1)[1])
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
            assert export_path and export_path.resolve().is_relative_to(Path(tmp).resolve())
            assert export_path.is_file() and export_path.name=="result.mp4"
            import hashlib
            probe = json.loads(subprocess.check_output(
                ["ffprobe","-v","error","-show_streams","-show_format","-of","json",str(export_path)],timeout=30))
            assert any(s["codec_type"]=="video" for s in probe["streams"])
            assert 1.9<=float(probe["format"]["duration"])<=2.1
            export_bytes=export_path.read_bytes()
            (out/"consolidation-studio-export.mp4").write_bytes(export_bytes)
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
                    # User-reported regression: a fixed 1000px floor does not
                    # enlarge a map already wider than 1000px.
                    for width in (1920, 1440, 390):
                        page.set_viewport_size({"width":width,"height":1000})
                        svg = page.locator("#map svg")
                        zoom = page.locator("#mapzoom")
                        wrap = page.locator("#mapwrap")
                        before = svg.bounding_box()["width"]
                        outer_before = page.locator("body").evaluate("(el)=>el.scrollWidth")
                        zoom.click()
                        expect(zoom).to_have_attribute("aria-pressed","true")
                        expect(zoom).to_have_text("Réduire la carte")
                        after = svg.bounding_box()["width"]
                        assert after >= before*1.49, (width,before,after)
                        assert wrap.evaluate("(el)=>el.scrollWidth>el.clientWidth")
                        assert page.locator("body").evaluate("(el)=>el.scrollWidth") <= outer_before+1
                        if width>760:
                            stage = page.locator("#mapstage").bounding_box()
                            labels = page.locator("#labels").bounding_box()
                            assert all(abs(stage[k]-labels[k])<=1 for k in ("x","y","width","height"))
                        zoom.click()
                        expect(zoom).to_have_attribute("aria-pressed","false")
                        expect(zoom).to_have_text("Agrandir la carte")
                        assert abs(svg.bounding_box()["width"]-before)<=1
                        assert wrap.evaluate("(el)=>el.scrollLeft===0 && el.scrollTop===0")
                    page.set_viewport_size({"width":1440,"height":1000})
                    page.locator('[data-page="prospects"]').click()
                    expect(page.locator("#workbody")).to_contain_text("prospect@example.invalid",timeout=20000)
                    # STOP is deliberately excluded from the default active view.
                    expect(page.locator("#workbody")).not_to_contain_text("stop@example.invalid")
                    page.get_by_role("button",name="Clos (1)",exact=True).click()
                    expect(page.locator("#workbody")).to_contain_text("stop@example.invalid")
                    expect(page.locator("#workbody")).not_to_contain_text("prospect@example.invalid")
                    page.get_by_role("button",name="Tous (2)",exact=True).click()
                    expect(page.locator("#workbody")).to_contain_text("stop@example.invalid")
                    expect(page.locator("#workbody")).to_contain_text("prospect@example.invalid")
                    page.screenshot(path=str(out/"consolidation-prospects.png"))
                    page.locator('[data-page="automation"]').click()
                    expect(page.locator("#automation-editor")).to_be_visible(timeout=20000)
                    expect(page.locator("#auto-workflow")).to_contain_text("Conception fictive")
                    page.screenshot(path=str(out/"consolidation-automation.png"))
                    for key in ("crm", "pipeline", "commercial", "support", "marketing"):
                        # CRM : /api/business/crm, servi par la démo fictive dans ce lanceur isolé.
                        with page.expect_response(lambda response: "/api/business/" in response.url,
                                                  timeout=20000) as response:
                            page.locator(f'[data-page="{key}"]').click()
                        assert response.value.ok, f"API fictive {key}: {response.value.status}"
                        expect(page.locator(f'[data-page="{key}"]')).to_have_attribute("aria-current","page")
                        expect(page.locator("#workbody")).to_contain_text("Données fictives uniquement", timeout=20000)
                        if key=="crm":
                            active = page.locator('[data-crm-email="prospect@example.invalid"]')
                            stopped = page.locator('[data-crm-email="stop@example.invalid"]')
                            expect(active.locator("[data-crm-legacy]")).to_contain_text("Prospect historique",timeout=20000)
                            expect(stopped.locator("[data-crm-legacy]")).to_contain_text("Prospect historique")
                            expect(stopped).to_contain_text("Opposition enregistrée")
                            expect(stopped.get_by_role("button",name="Opposition",exact=True)).to_be_disabled()
                            page.get_by_label("Filtrer les oppositions",exact=True).select_option("yes")
                            expect(active).to_have_count(0,timeout=20000)
                            expect(stopped).to_be_visible()
                            page.get_by_label("Filtrer les oppositions",exact=True).select_option("")
                            expect(active).to_be_visible(timeout=20000)
                        if key=="pipeline":
                            expect(page.locator("[data-pipeline-opportunity]").filter(has_text="Opportunité montage fictif")).to_be_visible(timeout=20000)
                        if key=="marketing":
                            expect(page.locator("#workbody")).to_contain_text("Marque fictive",timeout=20000)
                            expect(page.locator("#workbody")).to_contain_text("Campagne fictive")
                        page.screenshot(path=str(out/f"consolidation-{key}.png"))
                    # Un seul studio (07/12/2026) : le menu ouvre l'accueil du studio, qui mène à la simulation Creative.
                    page.locator('[data-page="studio"]').click()
                    expect(page.locator("#sec-agent-videos")).to_be_visible(timeout=20000)
                    page.get_by_role("link",name="Creative · simulation",exact=True).click()
                    expect(page.locator("#creative-provider")).to_be_visible(timeout=20000)
                    page.locator("#creative-provider").select_option("demo")
                    page.locator("#creative-prompt").fill("Recette Creative native fictive")
                    page.get_by_role("button",name="Vérifier le devis",exact=True).click()
                    expect(page.locator("#creative-quote")).to_contain_text("Devis vérifié")
                    page.locator("#creative-create").click()
                    card = page.locator("[data-creative-job]").filter(has_text="Recette Creative native fictive")
                    expect(card).to_contain_text("À valider",timeout=20000)
                    jid = card.get_attribute("data-creative-job")
                    assert jid
                    card.get_by_role("checkbox").check()
                    card.get_by_role("button",name="Valider la simulation",exact=True).click()
                    expect(card).to_contain_text("Prêt")
                    card.get_by_role("button",name="Soumettre la simulation",exact=True).click()
                    expect(card).to_contain_text("Accepté")
                    card.get_by_role("button",name="Suivre la génération",exact=True).click()
                    expect(card).to_contain_text("En cours")
                    card.get_by_role("button",name="Suivre la génération",exact=True).click()
                    expect(card).to_contain_text("Terminé")
                    card.get_by_role("button",name="Récupérer le média",exact=True).click()
                    expect(card).to_contain_text("Média vérifié",timeout=30000)
                    assert page.request.get(base+"/api/creative-demo/jobs/"+jid+"/preview").status == 404
                    assert page.request.get(base+"/api/creative/jobs/"+jid+"/preview").status != 200
                    response = page.request.get(base+"/api/creative-demo/jobs/"+jid+"/history")
                    assert response.ok and "preview_url" not in json.dumps(response.json())
                    refused = page.request.post(base+"/api/creative-demo/settings",
                        headers={"X-AI-Studio":"1"},data={"preferred_provider":"demo"})
                    assert refused.status == 403
                    page.screenshot(path=str(out/"consolidation-creative.png"))
                    page.goto(base+"/studio/index.html",wait_until="domcontentloaded")
                    expect(page.locator("#projects")).to_contain_text("Montage fictif",timeout=20000)
                    expect(page.locator("#assets")).to_contain_text("studio-fixture.mp4",timeout=20000)
                    page.screenshot(path=str(out/"consolidation-studio.png"))
                    page.locator("#projects li").filter(has_text="Montage fictif").get_by_role("button",name="Ouvrir",exact=True).click()
                    expect(page.locator("#details")).to_contain_text("Révision 2")
                    page.locator("#montage").click()
                    expect(page.locator("#timeline-grid [data-clip]")).to_have_count(1,timeout=20000)
                    page.locator("#export-panel summary").click()
                    expect(page.locator("#export-jobs")).to_contain_text("Export validé",timeout=20000)
                    response=page.request.get(base+"/api/studio-edit/exports")
                    assert response.ok
                    jobs=response.json()
                    assert len(jobs)==1 and jobs[0]["status"]=="succeeded"
                    assert jobs[0]["result"]["sha256"]==hashlib.sha256(export_bytes).hexdigest()
                    (out/"consolidation-studio-export.json").write_text(json.dumps({
                        "job":jobs[0]["id"],"revision":jobs[0]["revision"],"sha256":jobs[0]["result"]["sha256"],
                        "size":len(export_bytes),"duration":float(probe["format"]["duration"]),
                        "ordinary_synthetic":True},sort_keys=True),encoding="utf-8")
                    page.locator("#export-panel summary").click()
                    page.locator("#timeline-grid [data-clip]").click()
                    page.locator("#time").fill("1")
                    page.locator("#time").press("Tab")
                    page.locator("#split").click()
                    expect(page.locator("#timeline-grid [data-clip]")).to_have_count(2,timeout=20000)
                    page.locator("#undo").click()
                    expect(page.locator("#timeline-grid [data-clip]")).to_have_count(1,timeout=20000)
                    page.locator("#redo").click()
                    expect(page.locator("#timeline-grid [data-clip]")).to_have_count(2,timeout=20000)
                    page.screenshot(path=str(out/"consolidation-studio-timeline.png"))
                    assert not errors, "Erreurs JavaScript dans les parcours consolidés"
                    print("Recette locale : Prospects, Automation, cinq écrans Business, Creative et timeline Studio (export réel/scission/undo/redo) accessibles",flush=True)
                finally:
                    browser.close()
        finally:
            proc.terminate()
            proc.wait(timeout=20)
            proc.stdout.close()


if __name__ == "__main__":
    main()
