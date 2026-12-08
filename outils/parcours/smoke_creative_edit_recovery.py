"""B5 : vraies commandes Studio, lecture WAV fragmentée et révocation sans source."""
import json
from pathlib import Path
import threading
from playwright.sync_api import sync_playwright,expect
from ..recettes.recette_integration_b import NativeB
from ..recettes.recette_integration_b4 import LONG_WAV
from ai_studio import auth
from ai_studio.server import make_server


def main():
    case=NativeB("test_real_three_formats_and_idempotence")
    case.setUp()
    srv=None
    try:
        ref=case.done("browser-b5",LONG_WAV)
        case.consent(ref)
        asset=case.transfer(ref)["asset"]
        srv=make_server(case.cfg,0)
        threading.Thread(target=srv.serve_forever,daemon=True).start()
        base=f"http://127.0.0.1:{srv.server_address[1]}"
        with sync_playwright() as pw:
            browser=pw.chromium.launch()
            context=browser.new_context()
            page=context.new_page()
            assert page.goto(auth.login_url(case.cfg,base)).status==200
            assert page.goto(base+"/studio-creative").status==200
            page.locator("#project").fill(case.pid)
            page.locator("#job").fill(ref["id"])
            page.locator("#inspect").click()
            expect(page.locator("#status")).to_have_text("Références chargées")
            def change(button,summary):
                page.locator("#confirm").check()
                with page.expect_response(lambda r:r.url.endswith("/draft") and r.request.method=="POST") as response:
                    page.locator("#"+button).click()
                assert response.value.status==200
                expect(page.locator("#timeline-summary")).to_have_text(summary)
            page.locator("#clip-duration").fill("4")
            change("place","1 piste(s), 1 clip(s), révision 2")
            first=case.store.get(case.pid)["document"]["tracks"][0]["clips"][0]
            page.locator("#target-clip").select_option(first["id"])
            page.locator("#clip-start").fill("2")
            page.locator("#clip-in").fill("1")
            page.locator("#clip-duration").fill("3")
            change("trim","1 piste(s), 1 clip(s), révision 3")
            page.locator("#split-at").fill("3")
            change("split","1 piste(s), 2 clip(s), révision 4")
            stored=case.store.get(case.pid)
            clips=stored["document"]["tracks"][0]["clips"]
            assert [(c["start"],c["source_in"],c["duration"]) for c in clips]==[(480000,240000,240000),(720000,480000,480000)]
            assert all(c["asset_id"]==asset["id"] for c in clips)
            chunks=[]
            def collect(r):
                if r.url.endswith("/preview-range"):
                    chunks.append((r.status,r.headers.get("content-range")))
            page.on("response",collect)
            page.locator("#confirm").check()
            page.locator("#preview").click()
            expect(page.locator("#status")).to_have_text("Aperçu local chargé")
            expect(page.locator("#media audio")).to_have_js_property("duration",10,timeout=20000)
            expected=[(206,f"bytes {i}-{min(i+131072,ref['size_bytes'])-1}/{ref['size_bytes']}") for i in range(0,ref["size_bytes"],131072)]
            assert chunks==expected and len(chunks)>1
            case.source_file(ref,"wav").rename(case.source_file(ref,"wav").with_name("preserved.wav"))
            page.locator("#recover-consent").click()
            expect(page.locator("#status")).to_have_text("Consentement historique chargé")
            expect(page.locator("#details")).to_contain_text('"historique_seulement": true')
            page.locator("#confirm").check()
            expect(page.locator("#preview")).to_be_disabled()
            with page.expect_response(lambda r:r.url.endswith("/revoke") and r.request.method=="POST") as response:
                page.locator("#revoke").click()
            assert response.value.status==200
            expect(page.locator("#status")).to_have_text("Consentement historique révoqué")
            expect(page.locator("#details")).to_contain_text('"consentement": "revoked"')
            expect(page.locator("#media audio")).to_have_count(0)
            context.close();browser.close()
        out=Path("artifacts/ux-smoke")
        out.mkdir(parents=True,exist_ok=True)
        (out/"b5-owner-edit-recovery.json").write_text(json.dumps({"revision":4,"clips":2,
           "range_count":len(chunks),"range_headers_exact":True,"audio_duration":10,
           "historical_revocation":True,"render_allowed":False,"rights_granted":False},sort_keys=True),encoding="utf-8")
        print("COMMANDHQ B5 EDIT RANGE RECOVERY CHROMIUM OK")
    finally:
        if srv is not None:
            srv.shutdown();srv.server_close()
        case.tearDown();case.doCleanups()


if __name__=="__main__":
    main()
