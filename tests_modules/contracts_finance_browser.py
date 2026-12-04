"""Positive Chromium acceptance on a real R05 checkout. All provider I/O forbidden."""
from pathlib import Path
import tempfile
import threading
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright
from ai_studio.auth import login_url,get_key
from ai_studio.config import load_config
from ai_studio.db import DB
from ai_studio.server import make_server
from ai_studio.multimedia.contracts import Request
from ai_studio.multimedia.finance import FinanceAdapter
from ai_studio.multimedia.repository import Repository


def main():
    with tempfile.TemporaryDirectory() as tmp:
        cfg=load_config(Path(tmp))
        cfg.data["budget"].update(daily_usd=5,monthly_usd=5,per_task_usd=5)
        cfg.data["missions"]["max_usd_per_mission"]=5
        db=DB(cfg.db_path)
        task=db.add_task("Tâche fictive","creative",objective_id=db.add_objective("Mission fictive"))
        repo=Repository(cfg.data_dir/"multimedia"/"jobs.sqlite3")
        request=Request("runway","gen4.5","text_to_video","Recette fictive R05",2,"16:9")
        job=repo.create_runway_simulation("browser-fixture",request)
        second=repo.create_runway_simulation("browser-revoke",request)
        srv=make_server(cfg,0)
        threading.Thread(target=srv.serve_forever,daemon=True).start()
        base=f"http://127.0.0.1:{srv.server_address[1]}"
        out=Path("artifacts/ux-smoke")
        out.mkdir(parents=True,exist_ok=True)
        try:
            with patch("ai_studio.multimedia.runway_https._exchange",side_effect=AssertionError("network forbidden")), sync_playwright() as p:
                browser=p.chromium.launch(headless=True)
                page=browser.new_page(viewport={"width":1440,"height":1000})
                page.route("**/*",lambda route:route.continue_() if route.request.url.startswith(base+"/") else route.abort())
                page.on("dialog",lambda dialog:dialog.accept())
                errors=[]
                page.on("pageerror",lambda e:errors.append(str(e)))
                page.goto(login_url(cfg,base),wait_until="domcontentloaded")
                page.goto(base+"/#creative",wait_until="domcontentloaded")
                def open_panel(j):
                    panel=page.locator('[data-creative-job="'+j["id"]+'"]')
                    expect(panel).to_be_visible(timeout=20000)
                    panel.get_by_text("Validation financière propriétaire",exact=True).click()
                    return panel
                def prepare(panel):
                    panel.get_by_label("Identifiant de tâche financière").fill(str(task))
                    panel.get_by_role("button",name="Préparer le devis financier").click()
                    expect(panel).to_contain_text("Consentement : prepared")
                    expect(panel).to_contain_text("Empreinte :")
                    button=panel.get_by_role("button",name="Autoriser le devis financier")
                    expect(button).to_be_disabled()
                    panel.get_by_label("Confirmer le devis financier distinct").check()
                    expect(button).to_be_enabled()
                    button.click()
                    expect(panel).to_contain_text("Consentement : authorized")
                    expect(panel.get_by_role("button",name="Autoriser le devis financier")).to_have_count(0)
                panel=open_panel(job)
                prepare(panel)
                assert db.one("SELECT COUNT(*) FROM budget_operations")[0]==0
                assert db.one("SELECT COUNT(*) FROM costs")[0]==0
                page.reload(wait_until="domcontentloaded")
                panel=open_panel(job)
                panel.get_by_role("button",name="Consulter le consentement financier").click()
                expect(panel).to_contain_text("Consentement : authorized")
                # Test-only local reservation; the browser cannot reserve or submit paid work.
                adapter=FinanceAdapter(cfg,db,repo)
                quote,_=adapter.view(job["id"],session=get_key(cfg))
                adapter.reserve(job["id"],quote.fingerprint)
                adapter.mark_uncertain(job["id"],quote.fingerprint)
                panel.get_by_role("button",name="Consulter le consentement financier").click()
                expect(panel).to_contain_text("état financier : uncertain")
                panel.get_by_label("Facture vérifiée en micro-USD").fill("120000")
                reconcile=panel.get_by_role("button",name="Réconcilier la facture")
                expect(reconcile).to_be_disabled()
                panel.get_by_label("Facture vérifiée",exact=True).check()
                reconcile.click()
                expect(panel).to_contain_text("état financier : settled")
                assert db.one("SELECT COUNT(*) FROM costs")[0]==1
                panel2=open_panel(second)
                prepare(panel2)
                panel2.get_by_role("button",name="Révoquer le consentement").click()
                expect(panel2).to_contain_text("Consentement : revoked")
                page.reload(wait_until="domcontentloaded")
                panel2=open_panel(second)
                panel2.get_by_role("button",name="Consulter le consentement financier").click()
                expect(panel2).to_contain_text("Consentement : revoked")
                expect(panel2.get_by_role("button",name="Autoriser le devis financier")).to_have_count(0)
                for width in (768,375):
                    page.set_viewport_size({"width":width,"height":1000})
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
                    page.screenshot(path=str(out/f"finance-r05-{width}.png"),animations="disabled")
                assert not errors,errors
                assert db.one("SELECT COUNT(*) FROM budget_operations")[0]==1
                browser.close()
                print("Creative R05 : devis, consentement, réconciliation, révocation, persistance et responsive validés")
        finally:
            srv.shutdown()
            srv.server_close()
            db.conn.close()


if __name__=="__main__":
    main()
