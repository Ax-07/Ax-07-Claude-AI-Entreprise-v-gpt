"""H1 : navigateur et SQLite réels, simulateur local sans réseau, export synthétique."""
from playwright.sync_api import expect

from ai_studio.studio.repository import Store
from ai_studio.studio.arrangement.repository import Arrangement
from ai_studio.studio.render.jobs import Queue
from ai_studio.studio.render.worker import run_one


def check_arrangement(page,cfg,out,base):
    store=Store(cfg)
    # Média WAV réel créé par la recette G1 et droits fictifs déjà déclarés.
    asset=next(a for a in store.media_list() if a["filename"]=="template-silence.wav")
    assert asset["license"]["status"]=="owned"
    initial=store.create("Montage arrangement H1 fictif")
    pid=initial["id"]
    service=Arrangement(store)
    page.goto(base+"/studio/montage.html?project="+pid,wait_until="domcontentloaded")
    expect(page.locator("#status")).to_have_text("Enregistré · Révision 1")
    page.locator("#arrangement-panel > summary").click()
    def generate():
        page.get_by_label("Objectif du montage").fill("Suite locale fictive")
        page.get_by_label("Durée maximale ajoutée (s)").fill("1")
        page.locator("#arrangement-media").select_option(asset["id"])
        page.get_by_role("button",name="Proposer un arrangement").click()
        expect(page.locator("#arrangement-status")).to_have_text("Proposition créée · montage inchangé.")
        return service.get(pid,service.list(pid)[0]["id"])
    p=generate()
    assert p["status"]=="pending" and store.get(pid)==initial
    expect(page.locator("#arrangement-before")).to_contain_text("0 piste(s)")
    expect(page.locator("#arrangement-after")).to_contain_text("1 piste(s)")
    expect(page.locator("#arrangement-after")).to_contain_text(asset["filename"])
    expect(page.locator("#arrangement-approve")).to_be_disabled()
    expect(page.locator("#arrangement-apply")).to_be_disabled()
    page.screenshot(path=str(out/"studio-arrangement-before-after-1440.png"),animations="disabled",full_page=True)
    page.locator("#arrangement-confirm").check()
    page.get_by_role("button",name="Approuver la proposition",exact=True).click()
    expect(page.locator("#arrangement-status")).to_have_text("Approbation enregistrée · montage inchangé.")
    assert store.get(pid)==initial
    assert service.get(pid,p["id"])["status"]=="approved"
    page.reload(wait_until="domcontentloaded")
    expect(page.locator("#status")).to_have_text("Enregistré · Révision 1")
    page.locator("#arrangement-panel > summary").click()
    page.get_by_role("button",name="Actualiser les propositions").click()
    expect(page.locator("#arrangement-status")).to_have_text("Historique actualisé.")
    page.locator("#arrangement-list").select_option(p["id"])
    expect(page.locator("#arrangement-heading")).to_have_text("Approuvée · Révision source 1")
    expect(page.locator("#arrangement-apply")).to_be_enabled()
    page.get_by_role("button",name="Appliquer la proposition approuvée").click()
    expect(page.locator("#arrangement-status")).to_have_text("Proposition appliquée · nouvelle révision.")
    expect(page.locator("#status")).to_have_text("Enregistré · Révision 2")
    expect(page.locator("#arrangement-apply")).to_be_disabled()
    assert store.get(pid)["document"]==p["after"]
    assert service.get(pid,p["id"])["applied_revision"]==2
    page.get_by_role("button",name="Annuler",exact=True).click()
    expect(page.locator("#status")).to_have_text("Enregistré · Révision 3")
    assert store.get(pid)["document"]==initial["document"]
    page.get_by_role("button",name="Rétablir",exact=True).click()
    expect(page.locator("#status")).to_have_text("Enregistré · Révision 4")
    assert store.get(pid)["document"]==p["after"]
    rejected=generate()
    page.get_by_role("button",name="Rejeter la proposition").click()
    expect(page.locator("#arrangement-status")).to_have_text("Proposition rejetée.")
    assert service.get(pid,rejected["id"])["status"]=="rejected"
    expect(page.locator("#arrangement-apply")).to_be_disabled()
    assert store.get(pid)["revision"]==4
    stale=generate()
    page.get_by_label("Nouvelle piste").select_option("audio")
    page.get_by_role("button",name="Ajouter une piste").click()
    expect(page.locator("#status")).to_have_text("Enregistré · Révision 5")
    expect(page.locator("#arrangement-heading")).to_contain_text("Obsolète")
    expect(page.locator("#arrangement-approve")).to_be_disabled()
    assert service.get(pid,stale["id"])["status"]=="pending"
    page.get_by_role("button",name="Rejeter la proposition").click()
    expect(page.locator("#arrangement-status")).to_have_text("Proposition rejetée.")
    final=store.get(pid)
    page.locator("#export-panel summary").click()
    page.get_by_label("Qualité",exact=True).select_option("draft")
    page.get_by_role("button",name="Mettre en file",exact=True).click()
    expect(page.locator("#export-jobs")).to_contain_text("En attente")
    result=run_one(cfg,Queue(store))
    assert result["status"]=="succeeded",result
    page.get_by_role("button",name="Actualiser les exports",exact=True).click()
    expect(page.locator('[data-export-id="'+result["id"]+'"]')).to_contain_text("Export validé")
    assert store.get(pid)==final
    page.screenshot(path=str(out/"studio-arrangement-applied-1440.png"),animations="disabled",full_page=True)
