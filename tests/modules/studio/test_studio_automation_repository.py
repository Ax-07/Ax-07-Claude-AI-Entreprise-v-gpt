"""Real SQLite qualification in a private temporary candidate namespace."""
import io
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from ai_studio.studio import media
from ai_studio.studio.models import Conflict,StudioError,TICKS
from ai_studio.studio.repository import Store
from ai_studio.studio.automation_repository import CandidateStore


class CandidateRepositoryTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cfg=SimpleNamespace(data_dir=Path(tmp.name))
        self.store=CandidateStore(self.cfg)
        with patch.object(media,"probe",return_value=("image",0,160,90,"png")):
            asset=media.import_stream(self.cfg,self.store,io.BytesIO(b"candidate fixture"),"fixture.png",17)
        self.p=self.store.create("Fixture")
        self.pid=self.p["id"]
        self.doc=deepcopy(self.p["document"])
        self.doc["schema_version"]=3
        self.doc["asset_ids"]=[asset["id"]]
        self.doc["tracks"]=[{"id":"a"*32,"type":"overlay","name":"V1","locked":False,
            "muted":False,"hidden":False,"clips":[{"id":"b"*32,"asset_id":asset["id"],
            "start":0,"source_in":0,"duration":2*TICKS,"automation":{"x":{
            "interpolation":"linear","points":[{"offset":0,"value":-20000},{"offset":TICKS,"value":20000}]}}}]}]

    def test_roundtrip_reopen_and_history(self):
        saved=self.store.change(self.pid,1,"save",self.doc)
        self.assertEqual(saved["document"],self.doc)
        s=CandidateStore(self.cfg)
        self.assertEqual(s.get(self.pid),saved)
        self.assertEqual(s.change(self.pid,2,"undo")["document"],self.p["document"])
        self.assertEqual(s.change(self.pid,3,"redo")["document"],self.doc)
        self.assertEqual(s.change(self.pid,4,"restore",2)["document"],self.doc)
        copy=s.duplicate(self.pid,"Copie",5)
        self.assertEqual(copy["document"],{**self.doc,"name":"Copie"})
        self.assertEqual(len(s.history(self.pid)),5)

    def test_invalid_stale_and_noop_are_atomic(self):
        saved=self.store.change(self.pid,1,"save",self.doc)
        self.assertEqual(self.store.change(self.pid,2,"save",self.doc),saved)
        with self.assertRaises(Conflict):
            self.store.change(self.pid,1,"save",self.doc)
        bad=deepcopy(self.doc)
        bad["tracks"][0]["clips"][0]["automation"]["x"]["points"][1]["value"]=100001
        with self.assertRaises(StudioError):
            self.store.change(self.pid,2,"save",bad)
        with self.assertRaises(StudioError):
            self.store.change(self.pid,2,"save",self.p["document"])
        self.assertEqual(self.store.get(self.pid),saved)
        self.assertEqual(len(self.store.history(self.pid)),2)

    def test_production_namespace_and_schema_remain_closed(self):
        normal=Store(self.cfg)
        self.assertNotEqual(normal.path,self.store.path)
        self.assertEqual(normal.list(),[])
        p=normal.create("Production")
        with self.assertRaises(StudioError):
            normal.change(p["id"],1,"save",{**p["document"],"schema_version":3})
        self.assertEqual(normal.get(p["id"]),p)
        self.assertEqual(self.store.get(self.pid),self.p)
