"""H2 : vrai décodage vidéo des deux instantanés sans application préalable."""
from playwright.sync_api import expect
from ai_studio.studio.repository import Store,uid
from ai_studio.studio.arrangement.repository import Arrangement
from ai_studio.studio.models import TICKS


def check_h2(page,cfg,out,base):
    store=Store(cfg)
    v=next(a for a in store.media_list() if a["filename"]=="synthetic.webm")
    assert v["license"]["status"]=="owned"
    p=store.create("H2 comparaison réelle")
    doc=p["document"]
    doc["asset_ids"]=[v["id"]]
    doc["tracks"]=[{"id":uid(),"type":"video","name":"Vidéo H2","locked":False,"hidden":False,"muted":True,
                    "clips":[{"id":uid(),"asset_id":v["id"],"start":TICKS,"source_in":TICKS,"duration":2*TICKS}]}]
    p=store.change(p["id"],1,"save",doc)
    pid=p["id"]
    page.goto(base+"/studio/montage.html?project="+pid,wait_until="domcontentloaded")
    expect(page.locator("#status")).to_have_text("Enregistré · Révision 2")
    page.locator("#arrangement-panel > summary").click()
    page.locator("#arrangement-mode").select_option("reorganize")
    page.get_by_label("Objectif du montage").fill("Réorganisation fictive")
    page.locator("#arrangement-media").select_option(v["id"])
    page.locator("#arrangement-duration").fill("1")
    page.locator("#arrangement-generate").click()
    expect(page.locator("#arrangement-status")).to_have_text("Proposition créée · montage inchangé.",timeout=90000)
    service=Arrangement(store)
    q=service.get(pid,service.list(pid)[0]["id"])
    assert q["after"]["tracks"][0]["clips"][0]["start"]==0
    assert q["analysis"][0]["technical"]["video"]["sample_ticks"]>0
    assert store.get(pid)==p
    # Avant à 1,5 s => source 1,5 s ; après à 0,5 s => source 1,5 s.
    for side,position in (("before",1.5),("after",.5)):
        page.locator("#arrangement-seek-"+side).evaluate("(e,v)=>{e.value=String(v);e.dispatchEvent(new Event('input',{bubbles:true}));}",position)
        page.wait_for_function("""side=>{const v=document.querySelector('#arrangement-video-'+side+' video');
          return v&&v.readyState>=2&&!v.seeking&&Math.abs(v.currentTime-1.5)<.12&&v.videoWidth===128;}""",arg=side,timeout=15000)
    page.locator("#arrangement-play-after").click()
    page.wait_for_function("""()=>{const v=document.querySelector('#arrangement-video-after video');
      return v&&!v.paused&&v.currentTime>1.65&&v.currentTime<2.8;}""",timeout=15000)
    page.locator("#arrangement-play-after").click()
    assert store.get(pid)==p
    expect(page.locator("#arrangement-apply")).to_be_disabled()
    page.screenshot(path=str(out/"studio-h2-video-comparison.png"),animations="disabled",full_page=True)
    page.locator("#arrangement-confirm").check()
    page.locator("#arrangement-approve").click()
    expect(page.locator("#arrangement-status")).to_contain_text("Approbation enregistrée")
    assert store.get(pid)==p
    # Ajuster une proposition déjà approuvée exige une nouvelle approbation.
    original=q
    page.locator("#arrangement-adjust-clip").select_option(doc["tracks"][0]["clips"][0]["id"])
    page.locator("#arrangement-adjust-op").select_option("move")
    page.locator("#arrangement-adjust-time").fill("0.250")
    page.locator("#arrangement-adjust-submit").click()
    expect(page.locator("#arrangement-status")).to_have_text("Proposition ajustée · ancienne proposition rejetée · montage inchangé.",timeout=90000)
    q=service.get(pid,service.list(pid)[0]["id"])
    assert q["id"]!=original["id"] and q["status"]=="pending"
    assert q["after"]["tracks"][0]["clips"][0]["start"]==TICKS//4
    assert service.get(pid,original["id"])["status"]=="rejected"
    assert store.get(pid)==p
    expect(page.locator("#arrangement-apply")).to_be_disabled()
    expect(page.locator("#arrangement-confirm")).not_to_be_checked()
    page.locator("#arrangement-confirm").check()
    page.locator("#arrangement-approve").click()
    expect(page.locator("#arrangement-status")).to_contain_text("Approbation enregistrée")
    page.locator("#arrangement-apply").click()
    expect(page.locator("#status")).to_have_text("Enregistré · Révision 3")
    assert store.get(pid)["document"]==q["after"]
    page.locator("#arrangement-panel > details > summary").click()
    page.locator("#arrangement-audit-refresh").click()
    expect(page.locator("#arrangement-audit")).to_contain_text("Appliquée")
    assert service.audit(pid)[0]["status"]=="applied"
