"""B6 : vrai undo/redo par le panneau propriétaire, aucun raccourci de Store."""
import json
from pathlib import Path
import threading
from playwright.sync_api import sync_playwright,expect
from ..recette_integration_b import NativeB
from ai_studio import auth
from ai_studio.server import make_server


def main():
    case=NativeB("test_real_three_formats_and_idempotence")
    case.setUp()
    srv=None
    try:
        ref=case.done("browser-b6")
        case.consent(ref)
        asset=case.transfer(ref)["asset"]
        srv=make_server(case.cfg,0)
        threading.Thread(target=srv.serve_forever,daemon=True).start()
        base=f"http://127.0.0.1:{srv.server_address[1]}"
        with sync_playwright() as pw:
            browser=pw.chromium.launch()
            context=browser.new_context()
            context.add_cookies([{"name":auth.COOKIE,"value":case.session,"url":base}])
            page=context.new_page()
            assert page.goto(base+"/studio-creative").status==200
            page.locator("#project").fill(case.pid)
            page.locator("#job").fill(ref["id"])
            page.locator("#inspect").click()
            expect(page.locator("#status")).to_have_text("Références chargées")
            page.locator("#confirm").check()
            page.locator("#place").click()
            expect(page.locator("#timeline-summary")).to_have_text("1 piste(s), 1 clip(s), révision 2")
            saved=case.store.get(case.pid)["document"]
            for name,summary,revision in (("undo","0 piste(s), 0 clip(s), révision 3",3),
                                          ("redo","1 piste(s), 1 clip(s), révision 4",4)):
                page.locator("#confirm").check()
                with page.expect_response(lambda r:r.url.endswith("/history") and r.request.method=="POST") as response:
                    page.locator("#"+name).click()
                assert response.value.status==200
                value=response.value.json()
                assert value["project"]["revision"]==revision
                assert not value["rights_granted"] and not value["render_allowed"]
                expect(page.locator("#timeline-summary")).to_have_text(summary)
            assert case.store.get(case.pid)["document"]==saved
            assert saved["tracks"][0]["clips"][0]["asset_id"]==asset["id"]
            context.close();browser.close()
        out=Path("artifacts/ux-smoke")
        out.mkdir(parents=True,exist_ok=True)
        (out/"b6-owner-history.json").write_text(json.dumps({"undo_revision":3,"redo_revision":4,
           "document_exact":True,"rights_granted":False,"render_allowed":False},sort_keys=True),encoding="utf-8")
        print("COMMANDHQ B6 NATIVE HISTORY CHROMIUM OK")
    finally:
        if srv is not None:
            srv.shutdown();srv.server_close()
        case.tearDown();case.doCleanups()


if __name__=="__main__":
    main()
