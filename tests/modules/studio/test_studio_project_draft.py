"""08B.2 : brouillon atomique, grille réelle et conservation de la base."""
from copy import deepcopy
import unittest

from ai_studio.studio.models import TICKS, StudioError, new_document
from ai_studio.studio.project_draft import Draft

VID="a"*32
AUD="b"*32
IMG="c"*32


def media(aid,kind,duration):
    suffix={"video":".mp4","audio":".wav","image":".png"}[kind]
    return {"id":aid,"sha256":aid*2,"filename":kind+suffix,"size":100,"kind":kind,
            "duration_ticks":duration,"width":None if kind=="audio" else 1920,
            "height":None if kind=="audio" else 1080,"codec":{"video":"h264","audio":"pcm_s16le","image":"png"}[kind],
            "created":"2026-12-10T12:00:00+00:00","license_status":"unknown","creative_reserved":False}


def snapshot():
    doc=new_document("Montage réel")
    doc["settings"].update(fps_num=30000,fps_den=1001)
    return {"schema":1,"id":"d"*32,"revision":7,"document":doc,"assets":{}}


class DraftTest(unittest.TestCase):
    def setUp(self):
        self.snap=snapshot()
        self.original=deepcopy(self.snap)
        self.d=Draft(self.snap)
        self.video=media(VID,"video",10*TICKS)
        self.audio=media(AUD,"audio",20*TICKS)
        self.image=media(IMG,"image",0)

    def test_place_edit_remove_and_history(self):
        d=self.d
        self.assertEqual(d.step,8008)
        v=d.add_track("video")
        a=d.add_track("audio")
        i=d.add_track("image")
        cid=d.add_media(self.video,v,2,30,3)
        d.add_media(self.audio,a,0,50)
        image=d.add_media(self.image,i,0)
        self.assertEqual(d.document["tracks"][2]["clips"][0]["id"],image)
        self.assertEqual(d.document["tracks"][2]["clips"][0]["duration"],(3*TICKS//d.step)*d.step)
        d.edit_clip(cid,v,60,8,20)
        edited=d.document
        self.assertEqual(edited["tracks"][0]["clips"][0]["start"],60*d.step)
        self.assertEqual(edited["tracks"][0]["clips"][0]["source_in"],8*d.step)
        d.remove_clip(cid)
        self.assertIn(VID,d.document["asset_ids"])
        self.assertIn(VID,d.assets)
        self.assertTrue(d.undo())
        self.assertEqual(d.document,edited)
        self.assertTrue(d.redo())
        self.assertEqual(d.document["tracks"][0]["clips"],[])
        self.assertEqual(self.snap,self.original)
        self.assertEqual(d.base,self.original)

    def test_rejects_conflicts_atomically(self):
        d=self.d
        v=d.add_track("video")
        a=d.add_track("audio")
        cid=d.add_media(self.video,v,0,50)
        before=(d.document,d.assets,d.revision)
        operations=[
            lambda:d.add_media(self.video,v,49,10),
            lambda:d.add_media(self.video,a,0,10),
            lambda:d.add_media(self.audio,a,0,10000),
            lambda:d.add_media({**self.image,"creative_reserved":True},v,80,10),
            lambda:d.add_media(self.image,v,80,10,1),
            lambda:d.edit_clip(cid,a,0,0,50),
            lambda:d.edit_clip(cid,v,-1,0,50),
            lambda:d.edit_clip(cid,v,0,0,0),
        ]
        for op in operations:
            with self.assertRaises(StudioError):
                op()
            self.assertEqual((d.document,d.assets,d.revision),before)

    def test_undo_references_and_redo_branch(self):
        d=self.d
        v=d.add_track("video")
        d.add_media(self.video,v,0,20)
        self.assertTrue(d.undo())
        self.assertEqual(d.assets,{})
        self.assertTrue(d.redo())
        self.assertIn(VID,d.assets)
        self.assertTrue(d.undo())
        d.add_media(self.image,v,0,10)
        self.assertFalse(d.can_redo)
        self.assertNotIn(VID,d.assets)
        self.assertTrue(d.undo())
        self.assertTrue(d.undo())
        self.assertFalse(d.dirty)

    def test_locked_archived_and_existing_effects(self):
        d=self.d
        v=d.add_track("video")
        cid=d.add_media(self.video,v,0,20)
        base={**self.snap,"document":d.document,"assets":d.assets}
        base["document"]["tracks"][0]["locked"]=True
        locked=Draft(base)
        for op in (lambda:locked.remove_clip(cid),lambda:locked.add_media(self.video,v,30,20)):
            with self.assertRaisesRegex(StudioError,"verrouillée"):
                op()
        base["document"]["tracks"][0]["locked"]=False
        base["document"]["schema_version"]=2
        base["document"]["tracks"][0]["clips"][0]["effects"]={"scale":50}
        fx=Draft(base)
        with self.assertRaisesRegex(StudioError,"Rognage"):
            fx.edit_clip(cid,v,0,0,10)
        self.assertTrue(fx.edit_clip(cid,v,30,0,20))
        self.assertEqual(fx.document["tracks"][0]["clips"][0]["effects"],{"scale":50})
        base["document"]["archived"]=True
        with self.assertRaisesRegex(StudioError,"archivé"):
            Draft(base)

    def test_long_project_without_fixture_limit(self):
        v=self.d.add_track("video")
        self.d.add_media(self.video,v,10000,100)
        self.assertGreater(self.d.document["tracks"][0]["clips"][0]["start"],12*TICKS)


    def test_confirmed_save_keeps_local_undo_and_conflicts(self):
        d=self.d
        track=d.add_track("video")
        d.add_media(self.video,track,0,20)
        candidate=d.candidate()
        self.assertEqual(d.verify_current(d.base),"unchanged")
        result={**candidate,"revision":8}
        invalid={**result,"revision":9}
        with self.assertRaisesRegex(StudioError,"divergente"):
            d.accept_saved(invalid)
        self.assertTrue(d.dirty)
        self.assertEqual(d.verify_current(result),"confirmed")
        self.assertFalse(d.dirty)
        self.assertTrue(d.undo())
        self.assertTrue(d.dirty)
        self.assertEqual(d.base,result)
        self.assertTrue(d.redo())
        self.assertFalse(d.dirty)
        d.add_track("audio")
        before=d.candidate()
        self.assertEqual(d.verify_current({**result,"revision":9}),"conflict")
        self.assertEqual(d.candidate(),before)
