"""Chromium réel : requête propriétaire B2 sur serveur commun, sans transport externe."""
import json
from pathlib import Path
import threading
from playwright.sync_api import sync_playwright
from ..recettes.recette_integration_b import NativeB
from ..recettes.recette_integration_b2 import draft_body
from ai_studio import auth
from ai_studio.server import make_server


def main():
    case=NativeB("test_real_three_formats_and_idempotence")
    case.setUp()
    srv=None
    try:
        ref=case.done("browser-draft")
        case.consent(ref)
        payload=draft_body(case.project,case.transfer(ref)["asset"])
        srv=make_server(case.cfg,0)
        threading.Thread(target=srv.serve_forever,daemon=True).start()
        base=f"http://127.0.0.1:{srv.server_address[1]}"
        with sync_playwright() as pw:
            browser=pw.chromium.launch()
            context=browser.new_context()
            page=context.new_page()
            page.goto(base+"/")
            request="""async p=>{let r=await fetch('/api/studio-creative/draft',{method:'POST',
                  headers:{'Content-Type':'application/json','X-AI-Studio':'1'},body:JSON.stringify(p)});
                  return {status:r.status,result:await r.json()}}"""
            denied=page.evaluate(request,payload)
            assert denied["status"]==401
            assert page.goto(auth.login_url(case.cfg,base)).status==200
            page.goto(base+"/")
            accepted=page.evaluate(request,payload)
            assert accepted["status"]==200 and accepted["result"]["project"]["revision"]==2
            assert accepted["result"]["rights_granted"] is False and accepted["result"]["render_allowed"] is False
            stale=page.evaluate(request,payload)
            assert stale["status"]==409
            context.close()
            browser.close()
        out=Path("artifacts/ux-smoke")
        out.mkdir(parents=True,exist_ok=True)
        (out/"b2-owner-browser.json").write_text(json.dumps({"anonymous":401,"confirmed":200,"stale":409,
                        "rights_granted":False,"render_allowed":False},sort_keys=True),encoding="utf-8")
        print("COMMANDHQ B2 OWNER CHROMIUM OK")
    finally:
        if srv is not None:
            srv.shutdown()
            srv.server_close()
        case.tearDown()
        case.doCleanups()


if __name__=="__main__":
    main()
