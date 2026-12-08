"""B8 : vrai moniteur natif, PNG et WAV fictifs, contexte et révocation."""
import json
from pathlib import Path
import threading
import time
from playwright.sync_api import sync_playwright,expect
from ..recettes.recette_integration_b import NativeB
from ..recettes.recette_integration_b4 import LONG_WAV
from ..recettes.recette_integration_b2 import draft_body
from ai_studio import auth
from ai_studio.server import make_server
from ai_studio.studio.repository import uid
from ai_studio.studio.creative_draft import save_creative_draft
from ai_studio.multimedia.source_authorization import revoke_source


def main():
    case=NativeB("test_real_three_formats_and_idempotence")
    case.setUp()
    srv=None
    try:
        ref=case.done("browser-b8-image")
        case.consent(ref)
        image=case.transfer(ref)["asset"]
        audio_ref=case.done("browser-b8-audio",LONG_WAV)
        case.consent(audio_ref)
        audio=case.transfer(audio_ref)["asset"]
        body=draft_body(case.project,image)
        body["document"]["tracks"][0]["clips"][0]["duration"]=2400000
        body["document"]["asset_ids"].append(audio["id"])
        body["document"]["tracks"].append({"id":uid(),"type":"audio","name":"Audio B8",
            "locked":False,"muted":False,"hidden":False,"clips":[{"id":uid(),"asset_id":audio["id"],
            "start":0,"source_in":0,"duration":2400000}]})
        body["sources"].append({"asset_id":audio["id"],"sha256":audio["sha256"],"version":1})
        saved=save_creative_draft(case.cfg,case.store,case.db,case.repo,session=case.session,**body)
        srv=make_server(case.cfg,0)
        threading.Thread(target=srv.serve_forever,daemon=True).start()
        base=f"http://127.0.0.1:{srv.server_address[1]}"
        url=base+"/studio/montage.html?creative=1&project="+case.pid+"&job="+ref["id"]
        with sync_playwright() as pw:
            browser=pw.chromium.launch()
            ctx=browser.new_context()
            page=ctx.new_page()
            assert page.goto(auth.login_url(case.cfg,base)).status==200
            seen=[]
            page.on("request",lambda req:seen.append(req.url) if "/api/" in req.url else None)
            response = page.goto(url)
            assert response.status == 200
            csp = response.headers["content-security-policy"]
            assert "script-src 'self'" in csp
            assert "'unsafe-eval'" not in csp
            expect(page.locator("#workspace")).to_be_visible()
            expect(page.locator("#play")).to_be_disabled()
            page.locator("#scoped-preview-open").click()
            page.locator("#scoped-reject").click()
            expect(page.locator("#preview-status")).to_contain_text("non confirmé")
            assert not any(u.endswith("/preview") or u.endswith("/preview-range") for u in seen)
            page.locator("#scoped-preview-open").click()
            expect(page.locator("#scoped-proposal")).to_contain_text('"expected_revision": 2')
            page.locator("#scoped-accept").click()
            expect(page.locator("#play")).to_be_enabled(timeout=25000)
            expect(page.locator("#monitor img")).to_have_count(1)
            expect(page.locator("#monitor audio")).to_have_count(1)
            # Évaluations DOM directes : pas d'évaluation différée d'une chaîne
            # JavaScript dans la page, interdite par la CSP stricte.
            img = page.locator("#monitor img")
            snd = page.locator("#monitor audio")
            deadline = time.monotonic() + 25
            while True:
                width = img.evaluate("(el) => el.naturalWidth")
                ready = snd.evaluate("(el) => el.readyState")
                if width > 0 and ready >= 2:
                    break
                assert time.monotonic() < deadline, (width, ready)
                page.wait_for_timeout(50)
            assert page.locator("#monitor img").get_attribute("src").startswith("blob:")
            assert page.locator("#monitor audio").get_attribute("src").startswith("blob:")
            assert not any("/api/studio-edit/" in u for u in seen)
            assert any(u.endswith("/preview-range") for u in seen)
            page.locator("#play").click()
            expect(page.locator("#play")).to_have_text("Pause")
            revoke_source(case.cfg,case.db,audio_ref,expected_version=1,session=case.session,confirmed=True)
            expect(page.locator("#play")).to_be_disabled(timeout=15000)
            expect(page.locator("#monitor img, #monitor audio")).to_have_count(0)
            expect(page.locator("#preview-status")).to_contain_text("interrompu")
            assert case.store.get(case.pid)==saved
            ctx.close();browser.close()
        out=Path("artifacts/ux-smoke");out.mkdir(parents=True,exist_ok=True)
        (out/"b8-native-monitor.json").write_text(json.dumps({"image_decoded":True,"audio_decoded":True,
           "range_verified":True,"cancel_no_read":True,"revoked_monitor_closed":True,
           "generic_api_called":False,"document_unchanged":True,"rights_granted":False,"render_allowed":False},
           sort_keys=True),encoding="utf-8")
        print("COMMANDHQ B8 NATIVE MONITOR CHROMIUM OK")
    finally:
        if srv is not None:srv.shutdown();srv.server_close()
        case.tearDown();case.doCleanups()


if __name__=="__main__":
    main()
