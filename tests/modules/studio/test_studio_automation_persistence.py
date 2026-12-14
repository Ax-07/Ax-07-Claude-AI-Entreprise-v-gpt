import io
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from ai_studio.studio import media
from ai_studio.studio.repository import Store
from ai_studio.studio.models import Conflict,StudioError,TICKS
from ai_studio.studio.automation_persistence import load,save

class PersistenceTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cfg=SimpleNamespace(data_dir=Path(tmp.name))
        self.s=Store(self.cfg)
        with patch.object(media,"probe",return_value=("image",0,160,90,"png")):
            asset=media.import_stream(self.cfg,self.s,io.BytesIO(b"candidate fixture"),"fixture.png",17)
        p=self.s.create("Fixture")
        self.pid=p["id"]
        self.cid="b"*32
        doc=deepcopy(p["document"])
        doc["asset_ids"]=[asset["id"]]
        doc["tracks"]=[{"id":"a"*32,"type":"overlay","name":"V1","locked":False,"muted":False,"hidden":False,
            "clips":[{"id":self.cid,"asset_id":asset["id"],"start":0,"source_in":0,"duration":2*TICKS}]}]
        self.base=self.s.change(self.pid,1,"save",doc)
        self.doc=deepcopy(doc)
        self.doc["schema_version"]=3
        self.doc["tracks"][0]["clips"][0]["automation"]={"x":{"interpolation":"bezier","points":[
            {"offset":0,"value":0,"in_value":0,"out_value":10000},
            {"offset":TICKS,"value":30000,"in_value":20000,"out_value":30000}]}}
    def test_persistent_and_legacy_unchanged(self):
        self.assertEqual(load(self.s,self.pid,2,self.cid)["version"],0)
        result=save(self.s,self.pid,2,self.cid,0,self.doc)
        self.assertEqual(result["version"],1)
        self.assertEqual(load(Store(self.cfg),self.pid,2,self.cid),result)
        self.assertEqual(self.s.get(self.pid),self.base)
        self.assertEqual(save(self.s,self.pid,2,self.cid,1,self.doc),result)
    def test_conflict_and_no_structural_edit(self):
        save(self.s,self.pid,2,self.cid,0,self.doc)
        with self.assertRaises(Conflict):save(self.s,self.pid,2,self.cid,0,self.doc)
        bad=deepcopy(self.doc)
        bad["name"]="Different"
        with self.assertRaises(StudioError):save(self.s,self.pid,2,self.cid,1,bad)
        self.assertEqual(load(self.s,self.pid,2,self.cid)["document"],self.doc)
        self.s.change(self.pid,2,"save",{**self.base["document"],"name":"New"})
        with self.assertRaises(Conflict):load(self.s,self.pid,2,self.cid)
        carried=load(self.s,self.pid,3,self.cid)["document"]
        self.assertEqual(carried["name"],"New")
        self.assertEqual(carried["tracks"][0]["clips"][0]["automation"],self.doc["tracks"][0]["clips"][0]["automation"])
    def test_move_history_and_duplicate(self):
        save(self.s,self.pid,2,self.cid,0,self.doc)
        moved=deepcopy(self.base["document"])
        moved["tracks"][0]["clips"][0]["start"]=TICKS
        self.s.change(self.pid,2,"save",moved)
        self.assertEqual(load(self.s,self.pid,3,self.cid)["document"]["tracks"][0]["clips"][0]["automation"],
                         self.doc["tracks"][0]["clips"][0]["automation"])
        self.s.change(self.pid,3,"undo")
        self.assertEqual(load(self.s,self.pid,4,self.cid)["document"],self.doc)
        self.s.change(self.pid,4,"redo")
        self.assertEqual(load(self.s,self.pid,5,self.cid)["document"]["tracks"][0]["clips"][0]["start"],TICKS)
        copy=self.s.duplicate(self.pid,"Copie",5)
        self.assertEqual(load(self.s,copy["id"],1,self.cid)["document"]["name"],"Copie")
    def test_ambiguous_still_trim_is_atomic(self):
        save(self.s,self.pid,2,self.cid,0,self.doc)
        changed=deepcopy(self.base["document"])
        changed["tracks"][0]["clips"][0]["duration"]=TICKS
        with self.assertRaises(Conflict):self.s.change(self.pid,2,"save",changed)
        self.assertEqual(self.s.get(self.pid),self.base)
        self.assertEqual(load(self.s,self.pid,2,self.cid)["document"],self.doc)


    def test_monitor_curves_are_revision_bound(self):
        from ai_studio.studio.automation_persistence import monitor_curves
        self.assertEqual(monitor_curves(self.s,self.pid,2),{})
        save(self.s,self.pid,2,self.cid,0,self.doc)
        expected=self.doc["tracks"][0]["clips"][0]["automation"]
        self.assertEqual(monitor_curves(self.s,self.pid,2),{self.cid:expected})
        self.assertEqual(self.s.get(self.pid),self.base)
        moved=deepcopy(self.base["document"])
        moved["tracks"][0]["clips"][0]["start"]=TICKS
        self.s.change(self.pid,2,"save",moved)
        self.assertEqual(monitor_curves(self.s,self.pid,3),{self.cid:expected})
        with self.assertRaises(Conflict):monitor_curves(self.s,self.pid,2)

    def test_export_refuses_active_curves_but_accepts_removed_curves(self):
        from ai_studio.studio.render.planner import snapshot
        from ai_studio.studio.render.jobs import Queue
        self.assertTrue(snapshot(self.s,self.pid,2,"standard")["clips"])
        animated=deepcopy(self.doc)
        # Exceed the qualified rotated frame budget (120 frames).
        base=deepcopy(self.base["document"])
        base["schema_version"]=2  # Static effects are a v2 feature.
        base["tracks"][0]["clips"][0]["effects"]={"rotation":90}
        base["tracks"][0]["clips"][0]["duration"]=5*TICKS
        self.s.change(self.pid,2,"save",base)
        animated["tracks"][0]["clips"][0]["effects"]={"rotation":90}
        animated["tracks"][0]["clips"][0]["duration"]=5*TICKS
        save(self.s,self.pid,3,self.cid,0,animated)
        with self.assertRaisesRegex(Conflict,"automations actives"):
            Queue(self.s).enqueue(self.pid,3,"standard")
        self.assertEqual(Queue(self.s).list(self.pid),[])
        cleared=deepcopy(animated)
        del cleared["tracks"][0]["clips"][0]["automation"]
        save(self.s,self.pid,3,self.cid,1,cleared)
        self.assertTrue(snapshot(self.s,self.pid,3,"standard")["clips"])

    def test_export_guard_ignores_inactive_ids(self):
        from ai_studio.studio.automation_persistence import require_static_export
        save(self.s,self.pid,2,self.cid,0,self.doc)
        with self.s.transaction() as conn:
            require_static_export(conn,self.pid,2,set())
            with self.assertRaises(Conflict):
                require_static_export(conn,self.pid,2,{self.cid})

    def test_revisioned_automation_undo_redo_and_branch(self):
        from ai_studio.studio.automation_persistence import monitor_curves
        first=save(self.s,self.pid,2,self.cid,0,self.doc,history=True)
        self.assertEqual(first["revision"],3)
        self.assertTrue(first["project"]["can_undo"])
        self.assertEqual(first["project"]["document"],self.base["document"])
        self.assertEqual(save(self.s,self.pid,3,self.cid,1,self.doc,history=True),first)
        changed=deepcopy(self.doc)
        changed["tracks"][0]["clips"][0]["automation"]["x"]["points"][0]["out_value"]=15000
        second=save(self.s,self.pid,3,self.cid,1,changed,history=True)
        self.assertEqual(second["revision"],4)
        self.s.change(self.pid,4,"undo")
        self.assertEqual(load(self.s,self.pid,5,self.cid)["document"],self.doc)
        self.s.change(self.pid,5,"undo")
        self.assertEqual(monitor_curves(self.s,self.pid,6),{})
        self.s.change(self.pid,6,"redo")
        self.assertEqual(load(self.s,self.pid,7,self.cid)["document"],self.doc)
        self.s.change(self.pid,7,"redo")
        self.assertEqual(load(self.s,self.pid,8,self.cid)["document"],changed)
        self.s.change(self.pid,8,"undo")
        cleared=deepcopy(self.doc)
        del cleared["tracks"][0]["clips"][0]["automation"]
        branch=save(self.s,self.pid,9,self.cid,1,cleared,history=True)
        self.assertFalse(branch["project"]["can_redo"])
        self.assertEqual(monitor_curves(self.s,self.pid,10),{})
        self.s.change(self.pid,10,"undo")
        self.assertEqual(load(self.s,self.pid,11,self.cid)["document"],self.doc)


    def test_monitor_snapshot_reuses_curves_but_rechecks_rights_and_revision(self):
        from ai_studio.studio.native_projects import monitor_snapshot
        from ai_studio.studio import automation_persistence as persistence
        save(self.s,self.pid,2,self.cid,0,self.doc)
        snap,key,curves=monitor_snapshot(self.s,self.pid)
        with patch.object(persistence,"_monitor_curves",wraps=persistence._monitor_curves) as validate:
            with patch("ai_studio.studio.native_projects.require_no_creative_use") as rights:
                again,key2,reused=monitor_snapshot(self.s,self.pid,key,curves)
                self.assertEqual(again,snap)
                self.assertEqual(key2,key)
                self.assertIs(reused,curves)
                validate.assert_not_called()
                rights.assert_called_once()
            changed=deepcopy(self.doc)
            changed["tracks"][0]["clips"][0]["automation"]["x"]["points"][0]["out_value"]=15000
            save(self.s,self.pid,2,self.cid,1,changed)
            _,key3,new=monitor_snapshot(self.s,self.pid,key,curves)
            self.assertNotEqual(key3,key)
            self.assertNotEqual(new,curves)
            validate.assert_called_once()
            self.s.change(self.pid,2,"save",{**self.base["document"],"name":"New"})
            latest,key4,carried=monitor_snapshot(self.s,self.pid,key3,new)
            self.assertEqual(latest["revision"],3)
            self.assertNotEqual(key4,key3)
            self.assertEqual(carried,new)
            self.assertEqual(validate.call_count,2)
