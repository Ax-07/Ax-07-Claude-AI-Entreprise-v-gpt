"""G1 : vrai navigateur, SQLite et rendu CPU, uniquement des médias synthétiques."""
import io
import wave
from playwright.sync_api import expect

from ai_studio.studio import media
from ai_studio.studio.repository import Store, EMPTY_LICENSE
from ai_studio.studio.templates.repository import Catalog
from ai_studio.studio.render.jobs import Queue
from ai_studio.studio.render.worker import run_one


def check_templates(page,cfg,out,base):
    store=Store(cfg)
    source=next(p for p in store.list() if p["document"]["name"]=="Prévisualisation réelle fictive")
    doc=source["document"]
    assert doc["schema_version"]==2 and source["revision"]==6
    vid=doc["tracks"][0]["clips"][0]["asset_id"]
    aid=doc["tracks"][1]["clips"][0]["asset_id"]
    caption_id=doc["tracks"][-1]["clips"][0]["id"]
    for a in store.media_list():
        if a["id"] in (vid,aid):
            store.set_license(a["id"],{**EMPTY_LICENSE,"status":"owned"},a["license"])
    raw=io.BytesIO()
    with wave.open(raw,"wb") as w:
        w.setnchannels(1);w.setsampwidth(2);w.setframerate(8000)
        w.writeframes(b"\0\0"*(5*8000))
    data=raw.getvalue()
    replacement=media.import_stream(cfg,store,io.BytesIO(data),"template-silence.wav",len(data))
    store.set_license(replacement["id"],{**EMPTY_LICENSE,"status":"owned"},EMPTY_LICENSE)
    page.goto(base+"/studio/index.html",wait_until="domcontentloaded")
    expect(page.locator("#status")).to_have_text("Créer ou ouvrir un projet")
    page.locator("#projects li").filter(has_text=source["document"]["name"]).get_by_role("button",name="Ouvrir",exact=True).click()
    expect(page.locator("#status")).to_have_text("Enregistré · Révision 6")
    page.get_by_label("Nom du template",exact=True).fill("Template G1 fictif")
    page.get_by_label("Catégorie du template",exact=True).select_option("social")
    page.get_by_role("button",name="Créer le template",exact=True).click()
    expect(page.locator("#template-status")).to_have_text("Template créé · version 1.")
    catalog=Catalog(store)
    t=catalog.list("Template G1 fictif")[0]
    tid=t["template_id"]
    before=catalog.get(tid,1)
    page.get_by_label("Nom du template",exact=True).fill("Template G1 version deux")
    page.get_by_role("button",name="Nouvelle version depuis le projet ouvert").click()
    expect(page.locator("#template-status")).to_have_text("Nouvelle version créée.")
    expect(page.locator("#template-title")).to_contain_text("v2")
    page.get_by_label("Version du template").select_option("1")
    expect(page.locator("#template-title")).to_have_text("Template G1 fictif · v1")
    expect(page.locator("#template-append")).to_be_disabled()
    page.get_by_label("Nom du template dupliqué").fill("Template G1 copie")
    page.get_by_role("button",name="Dupliquer le template").click()
    expect(page.locator("#template-status")).to_have_text("Template dupliqué.")
    page.get_by_label("Nom du nouveau montage").fill("Montage depuis G1")
    page.locator("#param-media_"+aid).select_option(replacement["id"])
    page.locator("#param-text_"+caption_id).fill("Texte G1 %{literal}")
    video_clip=doc["tracks"][0]["clips"][0]["id"]
    page.locator("#param-opacity_"+video_clip).fill("55")
    page.get_by_role("button",name="Créer depuis cette version").click()
    expect(page.locator("#template-status")).to_have_text("Nouveau montage créé · révision 1.")
    expect(page.get_by_label("Nom du projet",exact=True)).to_have_value("Montage depuis G1")
    project=next(p for p in store.list() if p["document"]["name"]=="Montage depuis G1")
    pid=project["id"]
    assert pid!=source["id"] and project["revision"]==1
    assert project["document"]["tracks"][0]["clips"][0]["effects"]["opacity"]==55
    assert project["document"]["tracks"][1]["clips"][0]["asset_id"]==replacement["id"]
    assert project["document"]["tracks"][-1]["clips"][0]["text"]=="Texte G1 %{literal}"
    assert store.get(source["id"])==source and catalog.get(tid,1)==before
    page.screenshot(path=str(out/"studio-templates-1440.png"),animations="disabled",full_page=True)
    page.reload(wait_until="domcontentloaded")
    expect(page.locator("#status")).to_have_text("Créer ou ouvrir un projet")
    expect(page.locator("#template-list")).to_contain_text("Template G1 version deux")
    page.get_by_label("Rechercher un template").fill("copie")
    page.get_by_label("Filtrer les catégories").select_option("social")
    page.get_by_role("button",name="Rechercher",exact=True).click()
    expect(page.locator("#template-list li")).to_have_count(1)
    expect(page.locator("#template-list")).to_contain_text("Template G1 copie")
    page.locator("#projects li").filter(has_text="Montage depuis G1").get_by_role("button",name="Ouvrir",exact=True).click()
    expect(page.locator("#status")).to_have_text("Enregistré · Révision 1")
    page.get_by_role("button",name="Ouvrir le montage",exact=True).click()
    expect(page.locator("#status")).to_have_text("Enregistré · Révision 1")
    page.locator("#export-panel summary").click()
    page.get_by_label("Qualité",exact=True).select_option("draft")
    page.get_by_role("button",name="Mettre en file",exact=True).click()
    expect(page.locator("#export-jobs")).to_contain_text("En attente")
    result=run_one(cfg,Queue(store))
    assert result["status"]=="succeeded",result
    page.get_by_role("button",name="Actualiser les exports",exact=True).click()
    expect(page.locator('[data-export-id="'+result["id"]+'"]')).to_contain_text("Export validé")
    assert store.get(pid)==project
    assert store.get(source["id"])==source
    page.screenshot(path=str(out/"studio-template-export-1440.png"),animations="disabled",full_page=True)
