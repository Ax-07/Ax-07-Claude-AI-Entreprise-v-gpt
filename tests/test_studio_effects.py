"""F1 : contrat strict, révisions et rendu réel de propriétés avancées."""
import copy
from pathlib import Path
import tempfile
import unittest

from ai_studio.studio.models import StudioError, TICKS, validate
from ai_studio.studio.repository import uid
from ai_studio.studio.render.composition import video_filters
from ai_studio.video import find_font

import test_studio_render as base


def caption(text,kind="text",start=0,duration=1):
    return {"id":uid(),"type":kind,"name":kind,"locked":False,"muted":False,"hidden":False,
            "clips":[{"id":uid(),"asset_id":None,"start":round(start*TICKS),"source_in":0,
                      "duration":round(duration*TICKS),"text":text}]}


class EffectsContractTest(unittest.TestCase):
    def setUp(self):
        from ai_studio.studio.models import new_document
        self.a={"id":"a"*32,"kind":"audio","duration_ticks":3*TICKS}
        self.assets={self.a["id"]:self.a}
        self.doc=new_document("V1")
        self.doc["asset_ids"]=[self.a["id"]]
        self.doc["tracks"]=[base.track("audio",self.a,duration=2)]

    def test_v1_unchanged_and_v2_strict(self):
        old=copy.deepcopy(self.doc)
        validate(self.doc,self.assets)
        self.assertEqual(old,self.doc)
        c=self.doc["tracks"][0]["clips"][0]
        c["effects"]={"volume":50,"gain_db":-6,"audio_in":TICKS}
        with self.assertRaises(StudioError):
            validate(self.doc,self.assets)
        self.doc["schema_version"]=2
        validate(self.doc,self.assets)
        for bad in ({"volume":True},{"gain_db":13},{"volume":-1},{"x":0},{"command":"file"},
                    {"audio_in":TICKS*2,"audio_out":1},{"audio_out":1.5}):
            c["effects"]=bad
            with self.subTest(bad=bad), self.assertRaises(StudioError):
                validate(self.doc,self.assets)
        c.pop("effects")
        self.doc["schema_version"]=3
        with self.assertRaises(StudioError):
            validate(self.doc,self.assets)

    def test_text_literal_and_closed_contract(self):
        self.doc["schema_version"]=2
        t=caption("Bonjour : %{literal} ' [x] ;")
        self.doc["tracks"].append(t)
        validate(self.doc,self.assets)
        c=t["clips"][0]
        for bad in (""," ","a"*161,"a\nb","a\x00b",None):
            c["text"]=bad
            with self.subTest(bad=bad),self.assertRaises(StudioError):
                validate(self.doc,self.assets)
        c["text"]="OK"
        c["asset_id"]=self.a["id"]
        with self.assertRaises(StudioError):
            validate(self.doc,self.assets)


class EffectsRenderTest(base.RealRenderTest):
    # Hériter seulement des utilitaires et de la configuration ; éviter de relancer les anciens tests.
    test_real_composition_audio_mix_and_ffprobe=None
    test_real_cancellation_does_not_publish=None
    test_real_embedded_audio_and_hidden_track=None
    test_unconfirmed_stop_blocks_queue_and_preserves_inputs=None

    def v2(self,tracks,assets):
        p=self.project([],assets)
        doc=p["document"]
        doc["schema_version"]=2
        doc["tracks"]=tracks
        return self.store.change(p["id"],p["revision"],"save",doc)

    def render(self,p):
        job=self.queue.enqueue(p["id"],p["revision"],"draft")
        result=base.worker.run_one(self.cfg,self.queue)
        self.assertEqual(result["status"],"succeeded",str(result))
        self.assertEqual(result["progress"],100)
        self.assertEqual(self.store.get(p["id"]),p)
        return self.queue.root/result["result"]["filename"]

    def test_real_gain_volume_and_fades(self):
        a=self.tone(440)
        t=base.track("audio",a,duration=3)
        original=self.render(self.v2([copy.deepcopy(t)],[a]))
        t["clips"][0]["effects"]={"volume":50,"gain_db":-6,"audio_in":TICKS,"audio_out":TICKS}
        out=self.render(self.v2([t],[a]))
        normal=self.amplitudes(original,1.3)[0]
        middle=self.amplitudes(out,1.3)[0]
        self.assertGreater(normal,1000)
        self.assertAlmostEqual(middle/normal,.25,delta=.06)
        self.assertLess(self.amplitudes(out,.1)[0],middle*.5)
        self.assertLess(self.amplitudes(out,2.65)[0],middle*.5)

    def test_real_opacity_transform_and_crossfade(self):
        blue,red=self.video("blue"),self.video("red")
        background=base.track("video",blue,duration=3)
        top=base.track("overlay",red,source=1,duration=2)
        top["clips"][0]["effects"]={"opacity":50,"video_in":TICKS//2,"video_out":TICKS//2}
        out=self.render(self.v2([background,top],[blue,red]))
        early=self.rgb(out,.08)
        middle=self.rgb(out,1)
        late=self.rgb(out,1.92)
        self.assertGreater(early[2],early[0]+70)
        self.assertTrue(70<middle[0]<180 and 70<middle[2]<180,middle)
        self.assertGreater(late[2],late[0]+50)
        # Echelle 50%, translation positive : centre droit rouge, gauche bleu.
        top["clips"][0]["effects"]={"scale":50,"x":25,"rotation":90}
        out=self.render(self.v2([background,top],[blue,red]))
        def pixel(x,y):
            return list(self.ff("-ss","1","-i",str(out),"-frames:v","1","-vf",
                      f"crop=2:2:{x}:{y},scale=1:1","-pix_fmt","rgb24","-f","rawvideo","-"))
        left,right=pixel(8,32),pixel(48,32)
        self.assertGreater(left[2],200)
        self.assertGreater(right[0],200)

    def test_real_titles_and_subtitles_literal(self):
        self.assertTrue(find_font(self.cfg),"Police locale obligatoire dans la recette F1")
        # Aucune source média : noir, texte en haut et sous-titre en bas.
        text="%{x}:'"
        t=caption(text,duration=1)
        sub=caption("OK",kind="subtitle",start=1,duration=1)
        p=self.v2([t,sub],[])
        out=self.render(p)
        plan={"settings":{"width":64,"height":64,"fps_num":25,"fps_den":1},
              "clips":[{**t["clips"][0],"kind":"text"}]}
        graph=";".join(video_filters(plan,{}))
        self.assertNotIn(text,graph)
        self.assertIn("expansion=none",graph)
        self.assertIn("textfile=inputs-work/caption-0.txt",graph)
        def white_rows(ts):
            raw=self.ff("-ss",str(ts),"-i",str(out),"-frames:v","1","-pix_fmt","rgb24","-f","rawvideo","-")
            self.assertEqual(len(raw),64*64*3)
            return [sum(1 for x in range(64) if min(raw[(y*64+x)*3:(y*64+x+1)*3])>140) for y in range(64)]
        first,second=white_rows(.5),white_rows(1.5)
        self.assertGreater(sum(first[:32]),5)
        self.assertEqual(sum(first[32:]),0)
        self.assertGreater(sum(second[32:]),5)
        self.assertEqual(sum(second[:32]),0)
        self.assertEqual(list(out.parent.glob("inputs-*")),[])
        self.assertFalse((out.parent/"caption-font.ttf").exists())
