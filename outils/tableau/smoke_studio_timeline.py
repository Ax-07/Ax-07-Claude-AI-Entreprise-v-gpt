"""Recette Chromium phase C ; médias fictifs, analyse simulée, vraie API et vraie persistance."""
import io
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import expect

from ai_studio.studio import media
from ai_studio.studio.repository import Store


def check_timeline(page, cfg, out: Path):
    store = Store(cfg)
    # La CI Python couvre FFprobe réel séparément. Ici, aucun décodage de média.
    with patch.object(media,"probe",return_value=("video", 4*240000, 64, 64, "h264")):
        v = media.import_stream(cfg,store,io.BytesIO(b"video synthetic"),"demo.mp4",15)
    with patch.object(media,"probe",return_value=("audio", 3*240000, None, None, "pcm_s16le")):
        a = media.import_stream(cfg,store,io.BytesIO(b"audio synthetic"),"demo.wav",15)
    project = next(p for p in store.list() if p["document"]["name"] == "Montage sauvegardé")
    pid = project["id"]

    def saved(revision):
        expect(page.locator("#status")).to_have_text("Enregistré · Révision "+str(revision),timeout=15000)
        return store.get(pid)["document"]

    page.get_by_role("button",name="Ouvrir le montage",exact=True).click()
    expect(page.get_by_role("heading",name="Timeline multipiste")).to_be_visible()
    saved(4)
    page.get_by_role("button",name="Plein écran",exact=True).click()
    expect(page.get_by_role("button",name="Quitter le plein écran",exact=True)).to_be_visible()
    page.get_by_role("button",name="Quitter le plein écran",exact=True).click()
    expect(page.get_by_role("button",name="Plein écran",exact=True)).to_be_visible()
    expect(page.get_by_text("demo.mp4",exact=True)).to_be_visible()
    page.get_by_label("Rechercher un média").fill("demo.wav")
    expect(page.get_by_text("demo.mp4",exact=True)).to_have_count(0)
    expect(page.get_by_text("demo.wav",exact=True)).to_be_visible()
    page.get_by_label("Rechercher un média").fill("")
    page.get_by_label("Type de média").select_option("image")
    expect(page.get_by_text("Aucun média correspondant.",exact=True)).to_be_visible()
    page.get_by_label("Type de média").select_option("")
    page.get_by_label("Nouvelle piste").select_option("video")
    page.get_by_role("button",name="Ajouter une piste").click()
    doc = saved(5)
    v1 = doc["tracks"][0]["id"]
    page.get_by_label("Nouvelle piste").select_option("audio")
    page.get_by_role("button",name="Ajouter une piste").click()
    doc = saved(6)
    a1 = doc["tracks"][1]["id"]
    page.get_by_label("Nouvelle piste").select_option("video")
    page.get_by_role("button",name="Ajouter une piste").click()
    doc = saved(7)
    v2 = doc["tracks"][2]["id"]

    def lane(tid):
        return page.locator('[data-track="'+tid+'"]')

    def clip(cid):
        return page.locator('[data-clip="'+cid+'"]')

    # Glisser-déposer natif depuis le catalogue vers une piste vidéo.
    page.locator('[data-asset="'+v["id"]+'"]').drag_to(lane(v1),source_position={"x":12,"y":12},target_position={"x":80,"y":22})
    doc = saved(8)
    c = doc["tracks"][0]["clips"][0]
    cid = c["id"]
    assert c["asset_id"] == v["id"] and c["start"] == 240000
    # Déplacement natif vers une autre piste compatible.
    clip(cid).drag_to(lane(v2),source_position={"x":8,"y":16},target_position={"x":248,"y":24})
    doc = saved(9)
    assert not doc["tracks"][0]["clips"]
    assert doc["tracks"][2]["clips"][0]["id"] == cid
    assert doc["tracks"][2]["clips"][0]["start"] == 3*240000
    # Position et zoom de la tête de lecture : zoom ne crée pas de révision.
    page.locator("[data-ruler]").click(position={"x":320,"y":12})
    expect(page.locator("#timecode")).to_have_text("00:00:04.000")
    before = clip(cid).bounding_box()["width"]
    page.locator("#zoom").focus()
    page.keyboard.press("End")
    expect(page.locator("#zoom-value")).to_have_text("160 px/s")
    assert clip(cid).bounding_box()["width"] > before*1.9
    assert store.get(pid)["revision"] == 9
    # Scission : conservation des durées et de l'entrée source.
    clip(cid).click()
    page.get_by_role("button",name="Scinder à la tête de lecture").click()
    doc = saved(10)
    left,right = sorted(doc["tracks"][2]["clips"],key=lambda c:c["start"])
    assert left["duration"] == 240000 and right["duration"] == 3*240000
    assert right["source_in"] == 240000 and right["start"] == 4*240000
    # Inspecteur : raccourcir puis déplacer le clip de droite, sans changer l'original.
    page.get_by_label("Durée (s)",exact=True).fill("2")
    page.get_by_label("Position du clip (s)",exact=True).fill("5")
    page.get_by_role("button",name="Appliquer les propriétés").click()
    doc = saved(11)
    assert next(c for c in doc["tracks"][2]["clips"] if c["id"]==right["id"])["duration"] == 2*240000
    # Une durée hors source est rejetée sans révision.
    page.get_by_label("Durée (s)",exact=True).fill("100")
    page.get_by_role("button",name="Appliquer les propriétés").click()
    expect(page.locator("#status")).to_contain_text("Limite du média source")
    assert store.get(pid)["revision"] == 11
    page.get_by_label("Position du clip (s)",exact=True).fill("3")
    page.get_by_role("button",name="Appliquer les propriétés").click()
    expect(page.locator("#status")).to_contain_text("Chevauchement")
    assert store.get(pid)["revision"] == 11
    # Ajout accessible sans drag & drop : média audio à la tête de lecture.
    page.get_by_role("button",name="Ajouter demo.wav",exact=True).click()
    doc = saved(12)
    assert doc["tracks"][1]["clips"][0]["asset_id"] == a["id"]
    page.get_by_role("button",name="Verrouiller Vidéo 2",exact=True).click()
    saved(13)
    clip(right["id"]).click()
    expect(page.get_by_role("button",name="Scinder à la tête de lecture")).to_be_disabled()
    expect(page.get_by_role("button",name="Appliquer les propriétés")).to_be_disabled()
    page.get_by_role("button",name="Annuler",exact=True).click()
    assert not saved(14)["tracks"][2]["locked"]
    page.get_by_role("button",name="Rétablir",exact=True).click()
    assert saved(15)["tracks"][2]["locked"]
    # Rechargement puis concurrence : refus d'écraser une modification externe.
    expected_document = store.get(pid)["document"]
    page.reload(wait_until="domcontentloaded")
    assert saved(15) == expected_document
    expect(clip(right["id"])).to_be_visible()
    external = store.get(pid)
    external["document"]["name"] = "Montage concurrent"
    store.change(pid,15,"save",external["document"])
    page.get_by_role("button",name="Ajouter une piste").click()
    expect(page.locator("#status")).to_contain_text("Recharger le projet")
    expect(page.get_by_role("button",name="Ajouter une piste")).to_be_disabled()
    page.get_by_role("button",name="Recharger",exact=True).click()
    saved(16)
    expect(page.get_by_role("heading",name="Montage concurrent")).to_be_visible()
    page.screenshot(path=str(out/"studio-timeline-1440.png"),animations="disabled")
    page.set_viewport_size({"width":375,"height":900})
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), "Débordement de la page montage"
    page.screenshot(path=str(out/"studio-timeline-375.png"),animations="disabled",full_page=True)
    page.set_viewport_size({"width":1440,"height":900})
