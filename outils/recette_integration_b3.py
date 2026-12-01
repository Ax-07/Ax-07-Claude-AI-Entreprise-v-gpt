"""B3 : vrais octets, scope, commandes, concurrence et HTTP sans appel externe."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import hashlib
import http.client
import json
import threading
import unittest

from .recette_integration_b import NativeB, PNG, VIDEO, WAV
from .recette_integration_b2 import draft_body
from test_server import ServerBase
from ai_studio import auth
from ai_studio.db import DB,iso
from ai_studio.studio.repository import Store
from ai_studio.studio.mission import bind_owner,bind_order_owner
from ai_studio.studio.creative_draft import save_creative_draft
from ai_studio.studio.creative_preview import preview_creative
from ai_studio.studio.models import StudioError
from ai_studio.studio.stream import verified_blob
from ai_studio.multimedia.repository import Repository
from ai_studio.multimedia.service import Service
from ai_studio.multimedia.source_authorization import revoke_source
from ai_studio.multimedia.contracts import Conflict


def preview_body(project,asset):
    return {"project_id":project["id"],"asset_id":asset["id"],"expected_revision":project["revision"],
            "version":1,"sha256":asset["sha256"],"confirmed":True}


class NativeB3(NativeB):
    def draft(self,project,asset):
        return save_creative_draft(self.cfg,self.store,self.db,self.repo,session=self.session,
                                  **draft_body(project,asset))

    def preview(self,body,db=None):
        return preview_creative(self.cfg,self.store,db or self.db,self.repo,session=self.session,**body)

    def test_b3_three_formats(self):
        for i,(req,ext) in enumerate(((PNG,"png"),(VIDEO,"mp4"),(WAV,"wav"))):
            if i:
                self.project=self.store.create("Other fixture")
                self.pid=self.project["id"]
                bind_owner(self.cfg,self.store,self.db,self.pid,self.objective,confirmed=True)
            ref=self.done("preview-"+ext,req)
            self.consent(ref)
            asset=self.transfer(ref)["asset"]
            with self.assertRaises(StudioError):
                with self.preview(preview_body(self.project,asset)):
                    self.fail("media before draft")
            project=self.draft(self.project,asset) if ext!="wav" else self.audio_draft(asset)
            with self.preview(preview_body(project,asset)) as (data,mime):
                self.assertEqual(data,self.source_file(ref,ext).read_bytes())
                self.assertEqual(hashlib.sha256(data).hexdigest(),ref["sha256"])
                self.assertEqual(mime,ref["mime"])
            with self.assertRaises(StudioError):
                with verified_blob(self.store,asset["id"]):
                    self.fail("generic stream allowed")

    def audio_draft(self,asset):
        body=draft_body(self.project,asset)
        body["document"]["tracks"][0]["type"]="audio"
        return save_creative_draft(self.cfg,self.store,self.db,self.repo,session=self.session,**body)

    def test_b3_wrong_scope_and_stale(self):
        ref=self.done("preview-scope")
        self.consent(ref)
        asset=self.transfer(ref)["asset"]
        project=self.draft(self.project,asset)
        body=preview_body(project,asset)
        other=self.store.create("Wrong project")
        bind_owner(self.cfg,self.store,self.db,other["id"],self.objective,confirmed=True)
        for bad in (dict(body,project_id=other["id"],expected_revision=1),
                    dict(body,expected_revision=1),dict(body,version=2),dict(body,sha256="0"*64),
                    dict(body,confirmed=False)):
            with self.assertRaises((Conflict,StudioError)):
                with self.preview(bad):
                    self.fail("invalid preview")
        self.assertEqual(self.store.get(self.pid),project)

    def test_b3_corruption_and_revocation(self):
        ref=self.done("preview-integrity")
        self.consent(ref)
        asset=self.transfer(ref)["asset"]
        body=preview_body(self.draft(self.project,asset),asset)
        blob=self.store.blobs/(ref["sha256"]+".png")
        before=blob.read_bytes()
        blob.write_bytes(b"fixture tamper")
        with self.assertRaises(StudioError):
            with self.preview(body):
                self.fail("corrupted local")
        blob.write_bytes(before)
        path=self.source_file(ref,"png")
        data=path.read_bytes()
        path.write_bytes(b"fixture tamper")
        with self.assertRaises(Conflict):
            with self.preview(body):
                self.fail("corrupted cloud")
        path.write_bytes(data)
        revoke_source(self.cfg,self.db,ref,expected_version=1,session=self.session,confirmed=True)
        with self.assertRaises((Conflict,StudioError)):
            with self.preview(body):
                self.fail("revoked")

    def test_b3_order_scope_terminal(self):
        stamp=iso()
        self.db.run("INSERT INTO sales(id,created_at,amount,currency,customer_email,livemode,recorded_at,stage) VALUES (?,?,?,?,?,?,?,?)",
                    ("fixture-b3-order",stamp,1,"EUR","fixture@example.invalid",0,stamp,"a_livrer"))
        order=self.db.one("SELECT rowid FROM sales WHERE id='fixture-b3-order'")[0]
        self.project=self.store.create("Commande fictive")
        self.pid=self.project["id"]
        bind_order_owner(self.cfg,self.store,self.db,self.pid,order,confirmed=True)
        ref=self.done("order-preview")
        self.consent(ref)
        asset=self.transfer(ref)["asset"]
        body=preview_body(self.draft(self.project,asset),asset)
        with self.preview(body) as (data,_):
            self.assertTrue(data)
        self.db.run("UPDATE sales SET stage='terminee' WHERE rowid=?",(order,))
        with self.assertRaises(Conflict):
            with self.preview(body):
                self.fail("closed order")
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM costs")[0],0)

    def test_b3_preview_serializes_revocation(self):
        ref=self.done("preview-race")
        self.consent(ref)
        asset=self.transfer(ref)["asset"]
        body=preview_body(self.draft(self.project,asset),asset)
        ready,go,started=threading.Event(),threading.Event(),threading.Event()
        def revoke():
            db=DB(self.cfg.db_path)
            try:
                ready.set()
                if not go.wait(30):
                    raise RuntimeError("Preview synchronization failed")
                started.set()
                return revoke_source(self.cfg,db,ref,expected_version=1,session=self.session,confirmed=True)
            finally:
                db.conn.close()
        with ThreadPoolExecutor(max_workers=1) as pool:
            future=pool.submit(revoke)
            try:
                self.assertTrue(ready.wait(15))
                with self.preview(body) as (data,_):
                    go.set()
                    self.assertTrue(started.wait(10))
                    self.assertFalse(future.done())
                    self.assertTrue(data)
            finally:
                go.set()
            self.assertEqual(future.result(timeout=45)["state"],"revoked")
        with self.assertRaises((Conflict,StudioError)):
            with self.preview(body):
                self.fail("revoked")


class OwnerB3(ServerBase):
    def test_b3_owner_routes(self):
        self.store=Store(self.cfg)
        self.project=self.store.create("HTTP B3 fixture")
        self.pid=self.project["id"]
        self.objective=self.db.add_objective("HTTP B3 fixture")
        bind_owner(self.cfg,self.store,self.db,self.pid,self.objective,confirmed=True)
        self.repo=Repository(self.cfg.data_dir/"multimedia"/"jobs.sqlite3")
        self.service=Service(self.repo)
        self.session=auth.get_key(self.cfg)
        ref=NativeB.done(self,"owner-b3")
        header={"X-AI-Studio":"1","Origin":f"http://127.0.0.1:{self.port}"}
        def post(action,data,**kw):
            return self.req("POST","/api/studio-creative/"+action,data,header,**kw)
        self.assertEqual(self.req("GET","/studio-creative",session=False)[0],401)
        self.assertEqual(self.req("GET","/studio-creative")[0],200)
        lookup={"project_id":self.pid,"job_id":ref["id"]}
        self.assertEqual(post("inspect",lookup,session=False)[0],401)
        self.assertEqual(self.post("/api/studio-creative/inspect",lookup)[0],403)
        status,result,_=post("inspect",lookup)
        self.assertEqual(status,200,result)
        self.assertEqual(result["reference"],ref)
        base={"project_id":self.pid,"reference":ref,"confirmed":True}
        self.assertEqual(post("authorize",dict(base,expected_version=0))[0],200)
        status,result,_=post("transfer",dict(base,expected_version=1))
        self.assertEqual(status,200,result)
        asset=result["asset"]
        status,result,_=post("draft",draft_body(self.project,asset))
        self.assertEqual(status,200,result)
        body=preview_body(result["project"],asset)
        c=http.client.HTTPConnection("127.0.0.1",self.port,timeout=30)
        try:
            c.request("POST","/api/studio-creative/preview",json.dumps(body),headers={
                **header,"Content-Type":"application/json","Cookie":f"{auth.COOKIE}={self.session}"})
            r=c.getresponse()
            self.assertEqual(r.status,200)
            self.assertEqual(r.getheader("Content-Type"),"image/png")
            self.assertEqual(r.getheader("Cache-Control"),"private, no-store")
            self.assertEqual(hashlib.sha256(r.read()).hexdigest(),ref["sha256"])
        finally:
            c.close()
        self.assertEqual(post("revoke",{"reference":ref,"expected_version":1,"confirmed":True})[0],200)
        self.assertIn(post("preview",body)[0],(400,409))
        self.assertEqual(post("reconcile",{"asset_id":asset["id"],"expected_version":1,"confirmed":True})[0],200)


if __name__=="__main__":
    suite=unittest.TestSuite([NativeB3(n) for n in unittest.defaultTestLoader.getTestCaseNames(NativeB3)
                               if n.startswith("test_b3_")]+[OwnerB3("test_b3_owner_routes")])
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(0 if result.wasSuccessful() and result.testsRun==6 and not result.skipped else 1)
