"""Recette D1 : décodage natif de vrais médias synthétiques, sans réseau externe."""
import io
import math
import struct
import subprocess
import tempfile
import wave
from pathlib import Path

from playwright.sync_api import expect

from ai_studio.studio import media
from ai_studio.studio.repository import Store, uid
from ai_studio.video import _which


def check_preview(page,cfg,out,base):
    store = Store(cfg)
    ffmpeg = _which(cfg,"ffmpeg")
    assert ffmpeg and _which(cfg,"ffprobe"), "FFmpeg/FFprobe obligatoires pour la recette D1"
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)/"synthetic.webm"
        subprocess.run([ffmpeg,"-v","error","-f","lavfi","-i","testsrc2=size=128x72:rate=25:duration=5",
                        "-c:v","libvpx","-pix_fmt","yuv420p","-an",str(path)],check=True,timeout=30)
        with path.open("rb") as f:
            v = media.import_stream(cfg,store,f,path.name,path.stat().st_size)
    data = io.BytesIO()
    with wave.open(data,"wb") as w:
        w.setnchannels(1);w.setsampwidth(2);w.setframerate(8000)
        w.writeframes(b"".join(struct.pack("<h",int(3000*math.sin(2*math.pi*220*i/8000))) for i in range(5*8000)))
    raw = data.getvalue()
    a = media.import_stream(cfg,store,io.BytesIO(raw),"synthetic.wav",len(raw))
    p = store.create("Prévisualisation réelle fictive")
    pid = p["id"]
    def track(kind,name,aid,start,source,duration):
        return {"id":uid(),"type":kind,"name":name,"locked":False,"muted":False,"hidden":False,
                "clips":[{"id":uid(),"asset_id":aid,"start":start*240000,
                          "source_in":source*240000,"duration":duration*240000}]}
    p["document"]["asset_ids"] = [v["id"],a["id"]]
    p["document"]["tracks"] = [track("video","Vidéo réelle",v["id"],1,1,3),
                                 track("audio","Audio réel",a["id"],1,2,2)]
    p = store.change(pid,1,"save",p["document"])
    response_codes = []
    def record(response):
        if "/stream" in response.url:
            response_codes.append(response.status)
    page.on("response",record)
    try:
        page.goto(base+"/studio/montage.html?project="+pid,wait_until="domcontentloaded")
        expect(page.locator("#status")).to_have_text("Enregistré · Révision 2")
        expect(page.locator("#monitor")).to_contain_text("Aucun clip")
        def seek(seconds):
            page.locator("#time").fill(str(seconds))
            page.locator("#time").press("Tab")
        seek(1.5)
        video = page.locator("#monitor video")
        audio = page.locator("#monitor audio")
        expect(video).to_be_visible()
        expect(audio).to_have_count(1)
        page.wait_for_function("""() => {
            const v=document.querySelector('#monitor video'),a=document.querySelector('#monitor audio');
            return v&&a&&v.readyState>=2&&a.readyState>=2&&!v.seeking&&!a.seeking
              &&Math.abs(v.currentTime-1.5)<.12&&Math.abs(a.currentTime-2.5)<.12
              &&v.videoWidth===128&&v.videoHeight===72;
        }""",timeout=15000)
        page.get_by_role("button",name="Lire",exact=True).click()
        page.wait_for_function("""() => {
            const v=document.querySelector('#monitor video'),a=document.querySelector('#monitor audio');
            const t=Number(document.querySelector('#time').value);
            return v&&a&&!v.paused&&!a.paused&&t>1.7&&t<2.8
              &&Math.abs(v.currentTime-t)<.25&&Math.abs(a.currentTime-(t+1))<.25;
        }""",timeout=15000)
        page.get_by_role("button",name="Pause",exact=True).click()
        expect(page.get_by_role("button",name="Lire",exact=True)).to_be_visible()
        assert video.evaluate("(e)=>e.paused") and audio.evaluate("(e)=>e.paused")
        frozen = page.locator("#time").input_value()
        page.wait_for_timeout(300)
        assert page.locator("#time").input_value() == frozen
        # Le saut au-delà du clip audio décharge son élément ; la vidéo reste active.
        seek(3.2)
        expect(audio).to_have_count(0)
        page.wait_for_function("() => {const v=document.querySelector('#monitor video');return v&&!v.seeking&&Math.abs(v.currentTime-3.2)<.12;}",timeout=15000)
        seek(2)
        page.wait_for_function("() => document.querySelector('#monitor video')?.readyState>=2",timeout=15000)
        page.get_by_role("button",name="Muet Audio réel",exact=True).click()
        expect(page.locator("#status")).to_have_text("Enregistré · Révision 3")
        expect(audio).to_have_count(0)
        page.screenshot(path=str(out/"studio-preview-real-1440.png"),animations="disabled")
        seek(4.5)
        expect(video).to_have_count(0)
        expect(page.locator("#monitor")).to_contain_text("Aucun clip")
        assert store.get(pid)["revision"] == 3
        expected_document = store.get(pid)["document"]
        assert expected_document["tracks"][1]["muted"]
        page.reload(wait_until="domcontentloaded")
        expect(page.locator("#status")).to_have_text("Enregistré · Révision 3")
        assert store.get(pid)["document"] == expected_document
        seek(1.5)
        page.wait_for_function("() => {const v=document.querySelector('#monitor video');return v&&v.readyState>=2&&!v.seeking&&Math.abs(v.currentTime-1.5)<.12;}",timeout=15000)
        expect(audio).to_have_count(0)
        assert 206 in response_codes, f"Aucune réponse Range native : {response_codes}"
        # Test Range explicite depuis le navigateur authentifié.
        result = page.evaluate("""async id => {
           const r=await fetch('/api/studio-edit/assets/'+id+'/stream',{headers:{Range:'bytes=0-15'}});
           return {status:r.status,size:(await r.arrayBuffer()).byteLength};
        }""",v["id"])
        assert result == {"status":206,"size":16}
        # E1 : file persistante depuis l'interface, pas de worker HTTP.
        from ai_studio.studio.render.jobs import Queue
        from ai_studio.studio.render.worker import run_one
        page.locator("#export-panel summary").click()
        page.get_by_label("Qualité",exact=True).select_option("draft")
        page.get_by_role("button",name="Mettre en file",exact=True).click()
        expect(page.locator("#export-jobs")).to_contain_text("En attente")
        page.get_by_role("button",name="Annuler l’export",exact=False).click()
        expect(page.locator("#export-jobs")).to_contain_text("Annulé")
        page.get_by_role("button",name="Mettre en file",exact=True).click()
        expect(page.locator("#export-jobs")).to_contain_text("En attente")
        queue=Queue(store)
        exported=run_one(cfg,queue)
        assert exported["status"]=="succeeded", exported
        page.get_by_role("button",name="Actualiser les exports",exact=True).click()
        expect(page.locator("#export-jobs")).to_contain_text("Export validé")
        expect(page.locator("#export-jobs")).to_contain_text("100 %")
        page.screenshot(path=str(out/"studio-export-real-1440.png"),animations="disabled",full_page=True)
        page.reload(wait_until="domcontentloaded")
        expect(page.locator("#status")).to_have_text("Enregistré · Révision 3")
        page.locator("#export-panel summary").click()
        expect(page.locator("#export-jobs")).to_contain_text("Export validé")
        expect(page.locator("#export-jobs")).to_contain_text("Annulé")
        assert store.get(pid)["document"] == expected_document
        # F1 : modifier un clip v1 et vérifier la promotion du document, sans réécriture du passé.
        old=store.get(pid)
        page.locator('[data-clip="'+old["document"]["tracks"][0]["clips"][0]["id"]+'"]').click()
        page.get_by_label("Volume (%)",exact=True).fill("50")
        page.get_by_label("Gain (dB)",exact=True).fill("-3")
        page.get_by_label("Fondu audio entrée (s)",exact=True).fill(".25")
        page.get_by_label("Échelle (%)",exact=True).fill("75")
        page.get_by_label("Opacité (%)",exact=True).fill("70")
        page.get_by_label("Fondu vidéo entrée (s)",exact=True).fill(".5")
        page.get_by_role("button",name="Appliquer les propriétés").click()
        expect(page.locator("#status")).to_have_text("Enregistré · Révision 4")
        doc=store.get(pid)["document"]
        assert doc["schema_version"]==2
        assert doc["tracks"][0]["clips"][0]["effects"]=={"volume":50,"gain_db":-3,"audio_in":60000,"scale":75,"opacity":70,"video_in":120000}
        page.get_by_label("Nouvelle piste").select_option("subtitle")
        page.get_by_role("button",name="Ajouter une piste").click()
        expect(page.locator("#status")).to_have_text("Enregistré · Révision 5")
        seek(1.5)
        literal="Sous-titre : %{literal}"
        page.get_by_label("Nouveau texte",exact=True).fill(literal)
        page.get_by_label("Durée du texte (s)",exact=True).fill("1")
        page.get_by_role("button",name="Ajouter à la tête de lecture").click()
        expect(page.locator("#status")).to_have_text("Enregistré · Révision 6")
        expect(page.locator("#monitor .subtitle")).to_have_text(literal)
        expect(page.get_by_label("Texte du clip",exact=True)).to_have_value(literal)
        final_doc=store.get(pid)["document"]
        assert final_doc["tracks"][-1]["clips"][0]["asset_id"] is None
        page.reload(wait_until="domcontentloaded")
        expect(page.locator("#status")).to_have_text("Enregistré · Révision 6")
        seek(1.5)
        expect(page.locator("#monitor .subtitle")).to_have_text(literal)
        assert store.get(pid)["document"]==final_doc
        page.locator("#export-panel summary").click()
        page.get_by_label("Qualité",exact=True).select_option("draft")
        page.get_by_role("button",name="Mettre en file",exact=True).click()
        expect(page.locator("#export-jobs")).to_contain_text("En attente")
        result=run_one(cfg,queue)
        assert result["status"]=="succeeded", result
        page.get_by_role("button",name="Actualiser les exports",exact=True).click()
        expect(page.locator('[data-export-id="'+result["id"]+'"]')).to_contain_text("Export validé")
        page.screenshot(path=str(out/"studio-effects-real-1440.png"),animations="disabled",full_page=True)
    finally:
        page.remove_listener("response",record)
