"""H1 : fournisseur injecté fictif, validation stricte, CAS et anti-rejeu."""
import copy
import io
import multiprocessing
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from ai_studio.studio import media
from ai_studio.studio.models import Conflict, Missing, StudioError, TICKS
from ai_studio.studio.repository import Store, EMPTY_LICENSE
from ai_studio.studio.arrangement.repository import Arrangement
from ai_studio.studio.arrangement import repository
from ai_studio.studio.arrangement.providers import LocalSimulation
from test_studio_templates import grant


class FakeProvider:
    def __init__(self,plan=None):
        self.plan=plan
        self.context=None

    def propose(self,context):
        self.context=copy.deepcopy(context)
        return copy.deepcopy(self.plan) if self.plan is not None else LocalSimulation().propose(context)


def apply_process(root,pid,aid,revision,digest,ready,start,out):
    try:
        service=Arrangement(Store(SimpleNamespace(data_dir=Path(root))))
        ready.put(True)
        if not start.wait(20):
            raise RuntimeError("barrière non libérée")
        project=service.apply(pid,aid,revision,digest)["project"]
        out.put(("applied",project["revision"]))
    except Conflict:
        out.put(("conflict",None))
    except BaseException as e:
        out.put(("error",repr(e)))


class ArrangementTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cfg=SimpleNamespace(data_dir=Path(tmp.name),get=lambda *k,default=None:default)
        self.store=Store(self.cfg)
        self.provider=FakeProvider()
        self.service=Arrangement(self.store,self.provider)
        with patch.object(media,"probe",return_value=("audio",3*TICKS,None,None,"pcm_s16le")):
            self.a=media.import_stream(self.cfg,self.store,io.BytesIO(b"fake audio"),"a.wav",10)
            self.b=media.import_stream(self.cfg,self.store,io.BytesIO(b"other tone"),"b.wav",10)
        grant(self.store,self.a)
        self.p=self.store.create("Projet H1")
        self.pid=self.p["id"]

    def propose(self):
        return self.service.propose(self.pid,1,"Montage fictif",2*TICKS,[self.a["id"]])

    def decision(self,p):
        return (self.pid,p["id"],p["revision"],p["digest"])

    def test_persistent_distinct_approval_apply_undo_and_no_replay(self):
        proposal=self.propose()
        self.assertEqual(self.provider.context["media"][0]["id"],self.a["id"])
        self.assertNotIn("filename",self.provider.context["media"][0])
        self.assertNotIn("sha256",self.provider.context["media"][0])
        self.assertEqual(set(self.provider.context),{"brief","duration_ticks","end_ticks","settings","media"})
        self.assertEqual(proposal["before"],self.p["document"])
        self.assertEqual(proposal["after"]["tracks"][0]["clips"][0]["duration"],2*TICKS)
        self.assertEqual(self.store.get(self.pid),self.p)
        service=Arrangement(Store(self.cfg))
        self.assertEqual(service.get(self.pid,proposal["id"]),proposal)
        with self.assertRaises(Conflict):
            service.apply(*self.decision(proposal))
        with self.assertRaises(Conflict):
            service.approve(self.pid,proposal["id"],1,"0"*64)
        approved=service.approve(*self.decision(proposal))
        self.assertEqual(approved["status"],"approved")
        self.assertIsNotNone(approved["approved"])
        self.assertEqual(self.store.get(self.pid),self.p)
        service=Arrangement(Store(self.cfg))
        result=service.apply(*self.decision(proposal))
        self.assertEqual(result["project"]["document"],proposal["after"])
        self.assertEqual(result["project"]["revision"],2)
        self.assertEqual(result["proposal"]["applied_revision"],2)
        self.assertEqual(result["proposal"]["status"],"applied")
        self.assertEqual(self.store.history(self.pid)[0]["kind"],"save")
        self.assertEqual(self.store.change(self.pid,2,"undo")["document"],self.p["document"])
        self.assertEqual(self.store.change(self.pid,3,"redo")["document"],proposal["after"])
        service=Arrangement(Store(self.cfg))
        for op in (service.apply,service.approve,service.reject):
            with self.assertRaises(Conflict):
                op(*self.decision(proposal))
        self.assertEqual(self.store.get(self.pid)["revision"],4)
        self.assertEqual(service.list(self.pid)[0]["status"],"applied")

    def test_reject_stale_cross_project_and_licence_changes(self):
        proposal=self.propose()
        other=self.store.create("Autre")
        with self.assertRaises(Missing):
            self.service.approve(other["id"],proposal["id"],1,proposal["digest"])
        self.service.approve(*self.decision(proposal))
        self.store.set_license(self.a["id"],EMPTY_LICENSE,{**EMPTY_LICENSE,"status":"owned"})
        with self.assertRaises(StudioError):
            self.service.apply(*self.decision(proposal))
        grant(self.store,self.a)
        doc=copy.deepcopy(self.p["document"]);doc["name"]="Modification humaine"
        self.store.change(self.pid,1,"save",doc)
        with self.assertRaises(Conflict):
            self.service.apply(*self.decision(proposal))
        self.assertEqual(self.service.reject(*self.decision(proposal))["status"],"rejected")
        self.assertEqual(self.store.get(self.pid)["document"],doc)
        with self.assertRaises(Conflict):
            self.service.approve(*self.decision(proposal))

    def test_provider_output_closed_and_bounded(self):
        c={"asset_id":self.a["id"],"start":0,"source_in":0,"duration":TICKS}
        plan={"schema":1,"tracks":[{"type":"audio","name":"Audio","clips":[c]}]}
        variants=[]
        for key,value in (("asset_id",self.b["id"]),("asset_id","../../x"),("duration",True),
                          ("duration",3*TICKS),("start",-1),("source_in",3*TICKS),("command","ffmpeg")):
            v=copy.deepcopy(plan);v["tracks"][0]["clips"][0][key]=value;variants.append(v)
        v=copy.deepcopy(plan);v["tracks"][0]["clips"].append(copy.deepcopy(c));variants.append(v)
        v=copy.deepcopy(plan);v["tracks"][0]["type"]="video";variants.append(v)
        variants.extend([{"schema":True,"tracks":plan["tracks"]},{**plan,"approval":True},{"schema":1,"tracks":[]}])
        for bad in variants:
            self.provider.plan=bad
            with self.subTest(bad=bad),self.assertRaises(StudioError):
                self.propose()
        with self.assertRaises(StudioError):
            self.service.propose(self.pid,1,"Droits",TICKS,[self.b["id"]])
        self.assertEqual(self.service.list(self.pid),[])
        self.assertEqual(self.store.get(self.pid),self.p)

    def test_preserve_locked_tracks_and_detect_corrupt_media(self):
        from test_studio_render import track
        doc=copy.deepcopy(self.p["document"])
        doc["asset_ids"]=[self.a["id"]]
        t=track("audio",self.a);t["locked"]=True
        doc["tracks"]=[t]
        self.store.change(self.pid,1,"save",doc)
        p=self.service.propose(self.pid,2,"Suite",TICKS,[self.a["id"]])
        self.assertEqual(p["after"]["tracks"][0],t)
        self.assertEqual(p["after"]["tracks"][1]["clips"][0]["start"],TICKS)
        self.service.approve(*self.decision(p))
        (self.store.blobs/(self.a["sha256"]+".wav")).write_bytes(b"bad audio!")
        with self.assertRaises(StudioError):
            self.service.apply(*self.decision(p))
        self.assertEqual(self.store.get(self.pid)["revision"],2)
        self.assertEqual(self.service.get(self.pid,p["id"])["status"],"approved")

    def test_revoke_during_verification_and_atomic_rollback(self):
        p=self.propose();self.service.approve(*self.decision(p))
        original=repository.verified_blob
        @contextmanager
        def revoke(store,aid):
            with original(store,aid) as v:
                store.set_license(aid,EMPTY_LICENSE,{**EMPTY_LICENSE,"status":"owned"})
                yield v
        with patch.object(repository,"verified_blob",side_effect=revoke):
            with self.assertRaises(StudioError):
                self.service.apply(*self.decision(p))
        self.assertEqual(self.store.get(self.pid),self.p)
        grant(self.store,self.a)
        original_change=self.store._change
        def fail(*args):
            original_change(*args)
            raise RuntimeError("crash simulé avant consommation")
        with patch.object(self.store,"_change",side_effect=fail):
            with self.assertRaises(RuntimeError):
                self.service.apply(*self.decision(p))
        self.assertEqual(self.store.get(self.pid),self.p)
        self.assertEqual(self.service.get(self.pid,p["id"])["status"],"approved")
        self.assertEqual(self.service.apply(*self.decision(p))["project"]["revision"],2)

    def test_competing_approved_proposals_and_provider_failure(self):
        p,q=self.propose(),self.propose()
        self.assertNotEqual(p["digest"],q["digest"])
        self.service.approve(*self.decision(p))
        self.service.approve(*self.decision(q))
        self.service.apply(*self.decision(p))
        with self.assertRaises(Conflict):
            self.service.apply(*self.decision(q))
        self.assertEqual(self.store.get(self.pid)["revision"],2)
        with patch.object(self.provider,"propose",side_effect=RuntimeError("secret interne")):
            with self.assertRaisesRegex(Conflict,"Fournisseur d’arrangement indisponible"):
                self.service.propose(self.pid,2,"Fictif",TICKS,[self.a["id"]])
        self.assertEqual(len(self.service.list(self.pid)),2)
        doc=self.store.get(self.pid)["document"];doc["archived"]=True
        self.store.change(self.pid,2,"save",doc)
        with self.assertRaises(StudioError):
            self.service.propose(self.pid,3,"Fictif",TICKS,[self.a["id"]])

    def test_backup_keeps_applied_edit_but_never_restores_authorization(self):
        from ai_studio.studio import archive
        p=self.propose();self.service.approve(*self.decision(p))
        applied=self.service.apply(*self.decision(p))["project"]
        pending=self.service.propose(self.pid,2,"Suite",TICKS,[self.a["id"]])
        self.service.approve(*self.decision(pending))
        with tempfile.TemporaryDirectory() as root:
            root=Path(root)
            path=root/"studio.zip"
            archive.export(self.store,path)
            dest=root/"restored"
            with patch.object(media,"probe",return_value=("audio",3*TICKS,None,None,"pcm_s16le")):
                archive.restore_backup(self.cfg,path,dest)
            restored=Store(SimpleNamespace(data_dir=dest,get=self.cfg.get))
            service=Arrangement(restored)
            self.assertEqual(restored.get(self.pid),applied)
            self.assertEqual(service.list(self.pid),[])
            for old in (p,pending):
                with self.assertRaises(Missing):
                    service.apply(*self.decision(old))
            self.assertEqual(restored.change(self.pid,2,"undo")["document"],self.p["document"])

    def test_interprocess_atomic_apply(self):
        p=self.propose();self.service.approve(*self.decision(p))
        ctx=multiprocessing.get_context("spawn")
        ready,start,out=ctx.Queue(),ctx.Event(),ctx.Queue()
        workers=[ctx.Process(target=apply_process,args=(str(self.cfg.data_dir),*self.decision(p),ready,start,out)) for _ in range(2)]
        try:
            for proc in workers: proc.start()
            for _ in workers: self.assertTrue(ready.get(timeout=30))
            start.set()
            result=[out.get(timeout=40) for _ in workers]
            self.assertCountEqual(result,[("applied",2),("conflict",None)])
        finally:
            start.set()
            for proc in workers:
                proc.join(10)
                if proc.is_alive(): proc.terminate();proc.join(10)
            ready.close();out.close()
        self.assertEqual(self.store.get(self.pid)["revision"],2)
        self.assertEqual(self.service.get(self.pid,p["id"])["status"],"applied")
