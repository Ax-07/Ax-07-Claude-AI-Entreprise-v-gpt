"""B4 : le panneau commun réutilise addTrack/insert/updateClip de Studio."""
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
        ref=case.done("browser-b4")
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
            page.locator("#clip-start").fill("2")
            page.locator("#clip-in").fill("0")
            page.locator("#clip-duration").fill("1")
            page.locator("#confirm").check()
            with page.expect_response(lambda r:r.url.endswith("/draft") and r.request.method=="POST") as response:
                page.locator("#place").click()
            assert response.value.status==200
            answer=response.value.json()
            assert answer["rights_granted"] is False and answer["render_allowed"] is False
            expect(page.locator("#timeline-summary")).to_have_text("1 piste(s), 1 clip(s), révision 2")
            stored=case.store.get(case.pid)
            assert stored==answer["project"]
            track=stored["document"]["tracks"][0]
            clip=track["clips"][0]
            assert track["type"]=="video" and clip["asset_id"]==asset["id"]
            assert (clip["start"],clip["source_in"],clip["duration"])==(480000,0,240000)
            context.close();browser.close()
        out=Path("artifacts/ux-smoke")
        out.mkdir(parents=True,exist_ok=True)
        (out/"b4-owner-timeline.json").write_text(json.dumps({"revision":2,"tracks":1,"clips":1,
            "start_ticks":480000,"source_in_ticks":0,"duration_ticks":240000,
            "rights_granted":False,"render_allowed":False},sort_keys=True),encoding="utf-8")
        print("COMMANDHQ B4 NATIVE TIMELINE CHROMIUM OK")
    finally:
        if srv is not None:
            srv.shutdown();srv.server_close()
        case.tearDown();case.doCleanups()


if __name__=="__main__":
    main()
