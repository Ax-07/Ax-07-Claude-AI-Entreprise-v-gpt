"""B7 : véritable timeline, inspecteur, texte et undo natif sous confirmation."""
import json
from pathlib import Path
import threading
from playwright.sync_api import sync_playwright,expect
from ..recettes.recette_integration_b import NativeB
from ..recettes.recette_integration_b2 import draft_body
from ai_studio import auth
from ai_studio.server import make_server
from ai_studio.studio.creative_draft import save_creative_draft
from ai_studio.multimedia.source_authorization import revoke_source


def main():
    case=NativeB("test_real_three_formats_and_idempotence")
    case.setUp()
    srv=None
    try:
        ref=case.done("browser-b7")
        case.consent(ref)
        asset=case.transfer(ref)["asset"]
        saved=save_creative_draft(case.cfg,case.store,case.db,case.repo,session=case.session,
                                  **draft_body(case.project,asset))
        clip=saved["document"]["tracks"][0]["clips"][0]
        srv=make_server(case.cfg,0)
        threading.Thread(target=srv.serve_forever,daemon=True).start()
        base=f"http://127.0.0.1:{srv.server_address[1]}"
        url=base+"/studio/montage.html?creative=1&project="+case.pid+"&job="+ref["id"]
        with sync_playwright() as pw:
            browser=pw.chromium.launch()
            context=browser.new_context()
            page=context.new_page()
            assert page.goto(url).status==401
            assert page.goto(auth.login_url(case.cfg,base)).status==200
            seen=[]
            page.on("request",lambda req:seen.append(req.url) if "/api/" in req.url else None)
            assert page.goto(url).status==200
            expect(page.locator("#workspace")).to_be_visible()
            expect(page.locator("#status")).to_contain_text("Révision 2")
            expect(page.locator("#upload")).to_be_hidden()
            expect(page.locator("#export-panel")).to_be_hidden()
            expect(page.locator("#arrangement-panel")).to_be_hidden()
            expect(page.locator("#play")).to_be_disabled()
            expect(page.locator(".media-card")).to_have_count(1)
            page.locator("[data-clip='"+clip["id"]+"']").click()
            page.locator("#clip-start").fill("2")
            page.locator("#fx-opacity").fill("75")
            page.locator("#apply-clip").click()
            expect(page.locator("#scoped-confirm-dialog")).to_be_visible()
            expect(page.locator("#scoped-proposal")).to_contain_text('"expected_revision": 2')
            page.locator("#scoped-reject").click()
            expect(page.locator("#status")).to_contain_text("Modification non confirmée")
            assert case.store.get(case.pid)==saved
            # Re-render after cancelled edit restores native inspector values.
            page.locator("#clip-start").fill("2")
            page.locator("#fx-opacity").fill("75")
            page.locator("#apply-clip").click()
            def accept(revision,action):
                expect(page.locator("#scoped-confirm-dialog")).to_be_visible()
                with page.expect_response(lambda r:r.url.endswith("/"+action) and r.request.method=="POST") as response:
                    page.locator("#scoped-accept").click()
                assert response.value.status==200
                value=response.value.json()
                assert value["project"]["revision"]==revision
                assert value["rights_granted"] is False and value["render_allowed"] is False
                expect(page.locator("#status")).to_contain_text("Révision "+str(revision))
            accept(3,"draft")
            edited=case.store.get(case.pid)["document"]["tracks"][0]["clips"][0]
            assert edited["start"]==480000 and edited["effects"]["opacity"]==75
            page.locator("#track-type").select_option("text")
            page.locator("#add-track").click()
            accept(4,"draft")
            page.locator("#caption-text").fill("Titre fictif B7")
            page.locator("#caption-duration").fill("1")
            page.locator("#add-caption button").click()
            accept(5,"draft")
            full=case.store.get(case.pid)
            assert full["document"]["tracks"][1]["clips"][0]["text"]=="Titre fictif B7"
            page.locator("#undo").click()
            accept(6,"history")
            assert case.store.get(case.pid)["document"]["tracks"][1]["clips"]==[]
            assert not any("/api/studio-edit/" in u for u in seen)
            revoke_source(case.cfg,case.db,ref,expected_version=1,session=case.session,confirmed=True)
            page.locator("#reload").click()
            expect(page.locator("#status")).to_contain_text("refusée")
            expect(page.locator("#workspace")).to_be_hidden()
            context.close();browser.close()
        out=Path("artifacts/ux-smoke");out.mkdir(parents=True,exist_ok=True)
        (out/"b7-native-editor.json").write_text(json.dumps({"anonymous":401,"cancel_unchanged":True,
           "start_ticks":480000,"opacity":75,"title_saved":True,"undo_revision":6,
           "revoked_context_refused":True,"generic_api_called":False,"rights_granted":False,
           "render_allowed":False},sort_keys=True),encoding="utf-8")
        print("COMMANDHQ B7 NATIVE EDITOR CHROMIUM OK")
    finally:
        if srv is not None:
            srv.shutdown();srv.server_close()
        case.tearDown();case.doCleanups()


if __name__=="__main__":
    main()
