"""Parcours propriétaire B3 via le panneau réel sur serveur commun."""
import json
from pathlib import Path
import threading
from playwright.sync_api import sync_playwright, expect
from ..recette_integration_b import NativeB
from ai_studio import auth
from ai_studio.server import make_server


def main():
    case=NativeB("test_real_three_formats_and_idempotence")
    case.setUp()
    srv=None
    try:
        ref=case.done("browser-b3")
        srv=make_server(case.cfg,0)
        threading.Thread(target=srv.serve_forever,daemon=True).start()
        base=f"http://127.0.0.1:{srv.server_address[1]}"
        with sync_playwright() as pw:
            browser=pw.chromium.launch()
            context=browser.new_context()
            page=context.new_page()
            assert page.goto(base+"/studio-creative").status==401
            context.add_cookies([{"name":auth.COOKIE,"value":case.session,"url":base}])
            assert page.goto(base+"/studio-creative").status==200
            page.locator("#project").fill(case.pid)
            page.locator("#job").fill(ref["id"])
            page.locator("#inspect").click()
            expect(page.locator("#status")).to_have_text("Références chargées")
            for action in ("authorize","transfer","draft"):
                page.locator("#confirm").check()
                with page.expect_response(lambda r:r.url.endswith("/"+action) and r.request.method=="POST") as response:
                    page.locator("#"+action).click()
                assert response.value.status==200
                expect(page.locator("#inspect")).to_be_enabled()
            page.locator("#confirm").check()
            with page.expect_response(lambda r:r.url.endswith("/preview")) as response:
                page.locator("#preview").click()
            assert response.value.status==200
            expect(page.locator("#media img")).to_have_js_property("naturalWidth",ref["width"])
            page.locator("#confirm").check()
            with page.expect_response(lambda r:r.url.endswith("/revoke") and r.request.method=="POST") as response:
                page.locator("#revoke").click()
            assert response.value.status==200
            expect(page.locator("#inspect")).to_be_enabled()
            expect(page.locator("#status")).to_have_text("Opération confirmée")
            expect(page.locator("#details")).to_contain_text('"consentement": "revoked"')
            expect(page.locator("#media img")).to_have_count(0)
            page.locator("#confirm").check()
            expect(page.locator("#preview")).to_be_disabled()
            context.close()
            browser.close()
        out=Path("artifacts/ux-smoke")
        out.mkdir(parents=True,exist_ok=True)
        (out/"b3-owner-browser.json").write_text(json.dumps({"anonymous":401,"panel":200,"authorize":200,
                     "transfer":200,"draft":200,"preview":200,"image_decoded":True,"revoked_preview_disabled":True},
                     sort_keys=True),encoding="utf-8")
        print("COMMANDHQ B3 OWNER CHROMIUM OK")
    finally:
        if srv is not None:
            srv.shutdown();srv.server_close()
        case.tearDown();case.doCleanups()


if __name__=="__main__":
    main()
