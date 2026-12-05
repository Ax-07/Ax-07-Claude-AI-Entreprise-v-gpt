"""G1 : persistance, concurrence, droits, intégrité, rendu réel."""
import copy
import io
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from ai_studio.studio import media
from ai_studio.studio.models import Conflict, StudioError, TICKS
from ai_studio.studio.repository import Store, EMPTY_LICENSE, uid
from ai_studio.studio.templates.repository import Catalog
from ai_studio.studio.templates import repository
from ai_studio.studio.render.jobs import Queue
from ai_studio.studio.render.worker import run_one
import test_studio_render as base


def grant(store,asset):
    store.set_license(asset["id"],{**EMPTY_LICENSE,"status":"owned"},EMPTY_LICENSE)


def caption(text):
    return {"id":uid(),"type":"subtitle","name":"Sous-titres","locked":False,"muted":False,"hidden":False,
            "clips":[{"id":uid(),"asset_id":None,"start":0,"source_in":0,"duration":TICKS,"text":text}]}


class CatalogTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cfg=SimpleNamespace(data_dir=Path(tmp.name),get=lambda *k,default=None:default)
        self.store=Store(self.cfg)
        self.catalog=Catalog(self.store)
        with patch.object(media,"probe",return_value=("audio",3*TICKS,None,None,"pcm_s16le")):
            self.a=media.import_stream(self.cfg,self.store,io.BytesIO(b"first"),"a.wav",5)
            self.b=media.import_stream(self.cfg,self.store,io.BytesIO(b"other"),"b.wav",5)
        grant(self.store,self.a)
        grant(self.store,self.b)
        p=self.store.create("Source")
        p["document"]["schema_version"]=2
        p["document"]["asset_ids"]=[self.a["id"],self.b["id"]]
        p["document"]["tracks"]=[base.track("audio",self.a,duration=2),caption("Original")]
        self.p=self.store.change(p["id"],1,"save",p["document"])

    def capture(self):
        return self.catalog.capture(self.p["id"],2,"Démo","social")

    def values(self,t):
        values={}
        for s in t["parameters"]:
            if s["kind"]=="media": values[s["key"]]=self.b["id"]
            elif s["kind"]=="text": values[s["key"]]="Nouveau %{literal}"
            elif s["key"].startswith("volume_"): values[s["key"]]=40
        return values

    def test_versions_duplicate_and_independent_project(self):
        t=self.capture()
        tid=t["template_id"]
        self.assertEqual(t["document"]["asset_ids"],[self.a["id"]])
        self.assertEqual(self.catalog.list("DÉMO","social")[0]["template_id"],tid)
        self.assertEqual(self.catalog.list("","produit"),[])
        self.assertEqual(self.catalog.get(tid,1),t)
        d=copy.deepcopy(self.p["document"])
        d["tracks"][1]["clips"][0]["text"]="V2"
        p=self.store.change(self.p["id"],2,"save",d)
        with self.assertRaises(Conflict):
            self.catalog.capture(p["id"],2,"Obsolète","social",tid,1)
        second=self.catalog.capture(p["id"],3,"Démo 2","produit",tid,1)
        self.assertEqual(second["version"],2)
        with self.assertRaises(Conflict):
            self.catalog.capture(p["id"],3,"Obsolète","social",tid,1)
        c=Catalog(Store(self.cfg))
        self.assertEqual([x["version"] for x in c.versions(tid)],[2,1])
        self.assertEqual(c.get(tid,1),t)
        duplicate=c.duplicate(tid,1,"Copie")
        self.assertNotEqual(duplicate["template_id"],tid)
        self.assertEqual(duplicate["document"],t["document"])
        project=c.create_project(tid,1,"Nouveau",self.values(t))
        doc=project["document"]
        self.assertEqual(project["revision"],1)
        self.assertFalse(project["can_undo"])
        self.assertNotEqual(project["id"],p["id"])
        self.assertEqual(doc["asset_ids"],[self.b["id"]])
        self.assertEqual(doc["tracks"][0]["clips"][0]["effects"]["volume"],40)
        self.assertEqual(doc["tracks"][1]["clips"][0]["text"],"Nouveau %{literal}")
        self.assertNotEqual(doc["tracks"][0]["id"],t["document"]["tracks"][0]["id"])
        self.assertNotEqual(doc["tracks"][0]["clips"][0]["id"],t["document"]["tracks"][0]["clips"][0]["id"])
        self.assertEqual(self.store.get(p["id"]),p)
        self.assertEqual(c.get(tid,1),t)
        self.assertEqual(len(self.store.media_list()),2)
        self.assertEqual(len(list(self.store.blobs.iterdir())),2)

    def test_reject_unknown_parameters_wrong_media_and_corruption(self):
        t=self.capture()
        tid=t["template_id"]
        before=self.store.list()
        key="media_"+self.a["id"]
        volume=next(x["key"] for x in t["parameters"] if x["key"].startswith("volume_"))
        for bad in ({"command":"ffmpeg"},{key:"../../x.wav"},{key:"0"*32},{volume:True},{volume:101}):
            with self.subTest(bad=bad), self.assertRaises(StudioError):
                self.catalog.create_project(tid,1,"Refus",bad)
        with patch.object(media,"probe",return_value=("video",3*TICKS,64,64,"h264")):
            video=media.import_stream(self.cfg,self.store,io.BytesIO(b"video"),"video.mp4",5)
        grant(self.store,video)
        with self.assertRaises(StudioError):
            self.catalog.create_project(tid,1,"Refus",{key:video["id"]})
        # Remplacement trop court ; aucune écriture de projet.
        with patch.object(media,"probe",return_value=("audio",TICKS,None,None,"pcm_s16le")):
            short=media.import_stream(self.cfg,self.store,io.BytesIO(b"short"),"short.wav",5)
        grant(self.store,short)
        with self.assertRaises(StudioError):
            self.catalog.create_project(tid,1,"Refus",{key:short["id"]})
        self.store.set_license(self.a["id"],EMPTY_LICENSE,{**EMPTY_LICENSE,"status":"owned"})
        with self.assertRaises(StudioError):
            self.catalog.create_project(tid,1,"Refus",{})
        self.store.set_license(self.a["id"],{**EMPTY_LICENSE,"status":"owned"},EMPTY_LICENSE)
        self.store.set_license(self.b["id"],{**EMPTY_LICENSE,"status":"restricted"},{**EMPTY_LICENSE,"status":"owned"})
        with self.assertRaises(StudioError):
            self.catalog.create_project(tid,1,"Refus",{key:self.b["id"]})
        self.store.set_license(self.b["id"],{**EMPTY_LICENSE,"status":"owned"},{**EMPTY_LICENSE,"status":"restricted"})
        (self.store.blobs/(self.b["sha256"]+".wav")).write_bytes(b"bad!!")
        with self.assertRaises(StudioError):
            self.catalog.create_project(tid,1,"Refus",{key:self.b["id"]})
        self.assertEqual(self.store.list(),before)
        self.assertEqual(self.catalog.get(tid,1),t)

    def test_license_rechecked_after_verification(self):
        t=self.capture()
        before=self.store.list()
        original=repository.verified_blob
        @contextmanager
        def revoke(store,aid):
            with original(store,aid) as value:
                store.set_license(aid,{**EMPTY_LICENSE,"status":"restricted"},{**EMPTY_LICENSE,"status":"owned"})
                yield value
        with patch.object(repository,"verified_blob",side_effect=revoke):
            with self.assertRaises(StudioError):
                self.catalog.create_project(t["template_id"],1,"Refus",{})
        self.assertEqual(self.store.list(),before)

    def test_concurrent_append_cas_and_instances(self):
        t=self.capture()
        tid=t["template_id"]
        def append(i):
            try:
                return Catalog(Store(self.cfg)).capture(self.p["id"],2,"Version "+str(i),"social",tid,1)["version"]
            except Conflict:
                return "conflict"
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(list(pool.map(append,range(2))),[2,"conflict"])
        def instantiate(i):
            return Catalog(Store(self.cfg)).create_project(tid,1,"Copie "+str(i),{})["id"]
        with ThreadPoolExecutor(max_workers=2) as pool:
            ids=list(pool.map(instantiate,range(2)))
        self.assertEqual(len(set(ids)),2)
        self.assertEqual(self.catalog.get(tid,1),t)
        self.assertEqual(len(self.store.list()),3)

    def test_v1_template_remains_v1_without_non_neutral_parameter(self):
        p=self.store.create("Ancien")
        doc=p["document"]
        doc["asset_ids"]=[self.a["id"]]
        doc["tracks"]=[base.track("audio",self.a)]
        p=self.store.change(p["id"],1,"save",doc)
        t=self.catalog.capture(p["id"],2,"V1","autre")
        c=self.catalog.create_project(t["template_id"],1,"Copie",{})
        self.assertEqual(c["document"]["schema_version"],1)


class TemplateRenderTest(base.RealRenderTest):
    test_real_composition_audio_mix_and_ffprobe=None
    test_real_cancellation_does_not_publish=None
    test_real_embedded_audio_and_hidden_track=None
    test_unconfirmed_stop_blocks_queue_and_preserves_inputs=None

    def test_real_render_from_template_replacement_and_gain(self):
        a,b=self.tone(440),self.tone(880)
        grant(self.store,a);grant(self.store,b)
        p=self.project([base.track("audio",a,duration=2)],[a])
        catalog=Catalog(self.store)
        t=catalog.capture(p["id"],2,"Audio","autre")
        volume=next(x["key"] for x in t["parameters"] if x["key"].startswith("volume_"))
        c=catalog.create_project(t["template_id"],1,"880 Hz",{"media_"+a["id"]:b["id"],volume:50})
        job=self.queue.enqueue(c["id"],1,"draft")
        result=run_one(self.cfg,self.queue)
        self.assertEqual(result["status"],"succeeded",str(result))
        output=self.queue.root/result["result"]["filename"]
        x,y,_=self.amplitudes(output,.5)
        self.assertLess(x,150)
        self.assertGreater(y,600)
        self.assertLess(y,2000)
        self.assertEqual(self.store.get(p["id"]),p)
        self.assertEqual(catalog.get(t["template_id"],1),t)
