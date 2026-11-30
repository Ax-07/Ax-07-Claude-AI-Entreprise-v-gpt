"""Real Chromium on the common host UI, with explicit Automation composition."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from playwright.sync_api import expect, sync_playwright
from ai_studio.config import load_config
from ai_studio.db import DB, iso
from ai_studio.auth import login_url
from ai_studio.server import serve_in_thread
from ai_studio.automation.workflows import Repository
from ai_studio.automation.engine import Engine

def main(out):
    out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="automation-ux-profile-") as temp:
        profile=Path(temp)
        (profile/"config.json").write_text("{}",encoding="utf-8")
        cfg=load_config(profile)
        db=DB(cfg.db_path)
        db.kv_set("last_cycle_at",iso())
        db.add_objective("Objectif commun fictif")
        db.conn.close()
        Repository(cfg.data_dir/"automation.db")
        srv=serve_in_thread(cfg,0)
        base="http://127.0.0.1:"+str(srv.server_address[1])
        try:
            with sync_playwright() as pw:
                browser=pw.chromium.launch(headless=True)
                page=browser.new_page(viewport={"width":1440,"height":1000})
                errors=[]
                page.on("pageerror",lambda e: errors.append(str(e)))
                page.route("**/*",lambda route:route.continue_() if route.request.url.startswith(base+"/") else route.abort())
                page.goto(login_url(cfg,base),wait_until="domcontentloaded")
                page.locator('[data-page="objectives"]').click()
                expect(page.locator("#workbody")).to_contain_text("Objectif commun fictif",timeout=20000)
                page.locator('[data-page="automation"]').click()
                expect(page.locator("#worktitle")).to_have_text("Automation Center")
                expect(page.locator("#auto-import")).to_be_disabled()
                page.locator("#auto-new").click()
                page.get_by_label("Nom du workflow",exact=True).fill("Automation composée fictive")
                page.locator("#auto-add").click()
                page.locator("#auto-connect").click()
                page.locator("#auto-save").click()
                expect(page.locator("#auto-status")).to_contain_text("Workflow enregistré · v1")
                page.locator("#auto-simulate").click()
                expect(page.locator("#auto-run-state")).to_contain_text("queued")
                expect(page.locator("#auto-status")).to_contain_text("Simulation créée")
                rid=page.locator("#auto-runs").input_value()
                assert rid,"Missing saved run"
                before=Engine(cfg.data_dir/"automation.db").get(rid)
                page.screenshot(path=str(out/"automation-composed-queued.png"),animations="disabled")
                result=subprocess.run([sys.executable,"-B","-m","ai_studio","automation-native",
                    "--profile",str(profile),"--mode","simulation","work",rid,
                    "--expected-event",before["event_revision"],"--max-steps","50"],
                    capture_output=True,text=True,timeout=30)
                assert result.returncode==0,result.stderr
                completed=json.loads(result.stdout)
                assert completed["state"]=="succeeded"
                replay=subprocess.run([sys.executable,"-B","-m","ai_studio.automation.native_cli",
                    "--profile",str(profile),"--mode","simulation","work",rid,
                    "--expected-event",before["event_revision"],"--max-steps","50"],
                    capture_output=True,text=True,timeout=30)
                assert replay.returncode==3,replay.stderr
                assert Engine(cfg.data_dir/"automation.db").get(rid)==completed
                page.get_by_role("button",name="Ouvrir la simulation",exact=True).click()
                expect(page.locator("#auto-run-state")).to_contain_text("succeeded")
                expect(page.locator("#auto-runs option:checked")).to_contain_text(" · succeeded · ")
                expect(page.locator("#auto-run-state")).to_contain_text("0 micro-USD")
                page.screenshot(path=str(out/"automation-composed-completed.png"),animations="disabled")
                page.locator("#auto-readiness").click()
                expect(page.locator("#auto-readiness-detail")).to_contain_text('"global_restore_allowed": false')
                expect(page.locator("#auto-readiness-detail")).to_contain_text('"authorization": false')
                page.locator('[data-page="objectives"]').click()
                expect(page.locator("#workbody")).to_contain_text("Objectif commun fictif")
                assert not errors,errors
                browser.close()
            db=DB(cfg.db_path)
            try:
                assert db.one("SELECT COUNT(*) FROM costs")[0]==0
            finally:
                db.conn.close()
            print("Chromium composed host and native worker: success",flush=True)
        finally:
            srv.shutdown()
            srv.server_close()

if __name__=="__main__":
    main(Path(sys.argv[1]))
