"""B2 : concurrence, interruption, brouillon scoped, restauration et HTTP réels."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import unittest

from .recette_integration_b import NativeB
from test_server import ServerBase
from ai_studio import auth, module_native_backup as native
from ai_studio.db import DB
from ai_studio.config import load_config
from ai_studio.studio.repository import Store, uid, EMPTY_LICENSE
from ai_studio.studio.mission import bind_owner
from ai_studio.studio.creative_transfer import transfer_creative,reconcile_creative
from ai_studio.studio.creative_draft import save_creative_draft
from ai_studio.studio.provenance import history,creative_source,attach
from ai_studio.studio.guard import import_gate
from ai_studio.studio.media import import_locked
from ai_studio.studio.models import StudioError
from ai_studio.studio.render.jobs import Queue
from ai_studio.studio.templates.repository import Catalog
from ai_studio.studio import archive
from ai_studio.multimedia.repository import Repository
from ai_studio.multimedia.service import Service
from ai_studio.multimedia.source_authorization import authorized_source,revoke_source
from ai_studio.multimedia.contracts import Conflict
from ai_studio.module_maintenance import CoordinationError


def draft_body(project,asset):
    doc=deepcopy(project["document"])
    doc["asset_ids"].append(asset["id"])
    doc["tracks"].append({"id":uid(),"type":"video","name":"Fixture","locked":False,
         "muted":False,"hidden":False,"clips":[{"id":uid(),"asset_id":asset["id"],
         "start":0,"source_in":0,"duration":120000}]})
    return {"project_id":project["id"],"expected_revision":project["revision"],"document":doc,
            "sources":[{"asset_id":asset["id"],"sha256":asset["sha256"],"version":1}],"confirmed":True}


class NativeB2(NativeB):
    def draft(self,body,db=None):
        return save_creative_draft(self.cfg,self.store,db or self.db,self.repo,
                                  session=self.session,**body)

    def test_b2_concurrent_import_exact(self):
        ref=self.done("race-import")
        self.consent(ref)
        barrier=threading.Barrier(2)
        def run():
            db=DB(self.cfg.db_path)
            try:
                barrier.wait(timeout=30)
                return transfer_creative(self.cfg,self.store,db,self.repo,self.pid,ref,
                                         expected_version=1,session=self.session)
            finally:
                db.conn.close()
        with ThreadPoolExecutor(max_workers=2) as pool:
            a,b=[pool.submit(run) for _ in range(2)]
            self.assertEqual(a.result(timeout=90),b.result(timeout=90))
        self.assertEqual(len(self.store.media_list()),1)

    def test_b2_interruption_before_local_commit(self):
        ref=self.done("crash-import")
        self.consent(ref)
        result=subprocess.run([sys.executable,"-m","outils.recettes.recette_integration_b2","--crash",
                       str(self.dir),self.pid,json.dumps(ref)],capture_output=True,timeout=90)
        self.assertEqual(result.returncode,79,result.stderr)
        self.assertEqual(self.store.media_list(),[])
        first=self.transfer(ref)
        self.assertEqual(first,self.transfer(ref))
        self.assertEqual(len(self.store.media_list()),1)

    def test_b2_draft_scope_and_refusals(self):
        ref=self.done("draft")
        self.consent(ref)
        asset=self.transfer(ref)["asset"]
        body=draft_body(self.project,asset)
        with self.assertRaises((Conflict,StudioError)):
            self.draft(dict(body,confirmed=False))
        with self.assertRaises(StudioError):
            self.draft(dict(body,sources=[dict(body["sources"][0],sha256="0"*64)]))
        other=self.store.create("Other fixture")
        bind_owner(self.cfg,self.store,self.db,other["id"],self.objective,confirmed=True)
        with self.assertRaises((Conflict,StudioError)):
            self.draft(draft_body(other,asset))
        saved=self.draft(body)
        self.assertEqual(saved["revision"],2)
        self.assertEqual(saved["document"],body["document"])
        with self.assertRaises(StudioError):
            self.store.change(self.pid,2,"save",saved["document"])
        with self.assertRaises(StudioError):
            self.store.duplicate(self.pid,"Copy",2)
        with self.assertRaises(StudioError):
            Queue(self.store).enqueue(self.pid,2,"draft")
        with self.assertRaises(StudioError):
            Catalog(self.store).capture(self.pid,2,"Fixture","autre")
        with self.assertRaises(StudioError):
            archive.snapshot(self.store,pid=self.pid)
        self.assertEqual(self.store.media_list()[0]["license"],EMPTY_LICENSE)
        stale=dict(body,expected_revision=2)
        stale["document"]=deepcopy(saved["document"])
        stale["document"]["name"]="After corruption"
        self.source_file(ref,"png").write_bytes(b"fixture corruption")
        with self.assertRaises(Conflict):
            self.draft(stale)
        self.assertEqual(self.store.get(self.pid),saved)

    def test_b2_revoke_race_and_effect(self):
        ref=self.done("race-revoke")
        self.consent(ref)
        body=draft_body(self.project,self.transfer(ref)["asset"])
        barrier=threading.Barrier(2)
        def run(revoke):
            db=DB(self.cfg.db_path)
            try:
                barrier.wait(timeout=30)
                if revoke:
                    return revoke_source(self.cfg,db,ref,expected_version=1,session=self.session,confirmed=True)
                try:
                    return self.draft(body,db)
                except (Conflict,StudioError):
                    return None
            finally:
                db.conn.close()
        with ThreadPoolExecutor(max_workers=2) as pool:
            a,b=pool.submit(run,False),pool.submit(run,True)
            saved=a.result(timeout=90)
            self.assertEqual(b.result(timeout=90)["state"],"revoked")
        self.assertEqual(self.store.get(self.pid)["revision"],2 if saved is not None else 1)
        body["expected_revision"]=self.store.get(self.pid)["revision"]
        body["document"]["name"]="Forbidden after revocation"
        with self.assertRaises((Conflict,StudioError)):
            self.draft(body)

    def test_b2_revoked_bundle_restore_fixture(self):
        ref=self.done("restore")
        self.consent(ref)
        asset=self.transfer(ref)["asset"]
        saved=self.draft(draft_body(self.project,asset))
        self.db.conn.close()
        _,active_digest=native.capture(self.cfg,"b2-active")
        self.db=DB(self.cfg.db_path)
        revoke_source(self.cfg,self.db,ref,expected_version=1,session=self.session,confirmed=True)
        reconcile_creative(self.cfg,self.store,self.db,asset["id"],expected_version=1,
                           session=self.session,confirmed=True)
        self.db.conn.close()
        try:
            with self.assertRaises(CoordinationError):
                native.restore_missing(self.cfg,"b2-active",active_digest,confirmed=True)
            _,revoked_digest=native.capture(self.cfg,"b2-revoked")
            self.assertEqual(native.verify(self.cfg,"b2-revoked",revoked_digest)["stores"],
                             ["studio-arrangement","multimedia"])
            before=self.cfg.db_path.read_bytes()
            preserved=self.dir/"b2-preserved"
            preserved.mkdir()
            for name in ("studio-arrangement","multimedia"):
                (self.cfg.data_dir/name).rename(preserved/name)
            self.assertEqual(native.restore_missing(self.cfg,"b2-revoked",revoked_digest,confirmed=True),
                             ["studio-arrangement","multimedia"])
            self.assertEqual(self.cfg.db_path.read_bytes(),before)
        finally:
            self.db=DB(self.cfg.db_path)
        self.store=Store(self.cfg)
        self.repo=Repository(self.cfg.data_dir/"multimedia"/"jobs.sqlite3")
        self.assertEqual(self.store.get(self.pid),saved)
        with self.store.transaction() as conn:
            self.assertEqual(history(conn,asset["id"])["versions"][-1]["license"]["status"],"restricted")
        body=draft_body(self.project,asset)
        body["expected_revision"]=saved["revision"]
        with self.assertRaises((Conflict,StudioError)):
            self.draft(body)


class OwnerHTTP(ServerBase):
    def test_b2_owner_http(self):
        from ai_studio.studio.mission import bind_owner
        self.store=Store(self.cfg)
        self.project=self.store.create("HTTP fixture")
        self.pid=self.project["id"]
        self.objective=self.db.add_objective("HTTP fixture")
        bind_owner(self.cfg,self.store,self.db,self.pid,self.objective,confirmed=True)
        self.repo=Repository(self.cfg.data_dir/"multimedia"/"jobs.sqlite3")
        self.service=Service(self.repo)
        self.session=auth.get_key(self.cfg)
        ref=NativeB.done(self,"http-draft")
        NativeB.consent(self,ref)
        asset=NativeB.transfer(self,ref)["asset"]
        payload=draft_body(self.project,asset)
        url="/api/studio-creative/draft"
        hdr={"X-AI-Studio":"1","Origin":f"http://127.0.0.1:{self.port}"}
        self.assertEqual(self.req("POST",url,payload,hdr,session=False)[0],401)
        self.assertEqual(self.req("POST",url,payload,{"X-AI-Studio":"1"})[0],403)
        self.assertEqual(self.req("POST",url,payload,dict(hdr,Origin="http://evil.invalid"))[0],403)
        self.assertEqual(self.req("POST",url,payload,dict(hdr,**{"Sec-Fetch-Site":"cross-site"}))[0],403)
        self.assertEqual(self.req("POST",url,payload,hdr,host="evil.invalid")[0],403)
        self.assertEqual(self.req("POST",url,dict(payload,confirmed=False),hdr)[0],400)
        status,result,_=self.req("POST",url,payload,hdr)
        self.assertEqual(status,200,result)
        self.assertEqual(result["project"]["revision"],2)
        self.assertFalse(result["rights_granted"])
        self.assertFalse(result["render_allowed"])
        self.assertEqual(self.req("POST",url,payload,hdr)[0],409)


def crash(root,pid,raw):
    cfg=load_config(Path(root))
    db=DB(cfg.db_path)
    store=Store(cfg)
    repo=Repository(cfg.data_dir/"multimedia"/"jobs.sqlite3")
    ref=json.loads(raw)
    with authorized_source(cfg,store,db,repo,pid,ref,expected_version=1,session=auth.get_key(cfg)) as (record,data):
        with import_gate(store),store.transaction(True) as conn:
            asset=import_locked(cfg,store,io.BytesIO(data),"crash.png",len(data),ref["sha256"],conn)
            attach(conn,asset["id"],creative_source(record))
            os._exit(79)


if __name__=="__main__":
    if len(sys.argv)>1 and sys.argv[1]=="--crash":
        crash(*sys.argv[2:])
    else:
        suite=unittest.TestSuite([NativeB2(n) for n in unittest.defaultTestLoader.getTestCaseNames(NativeB2)
                                   if n.startswith("test_b2_")]+[OwnerHTTP("test_b2_owner_http")])
        result=unittest.TextTestRunner(verbosity=2).run(suite)
        raise SystemExit(0 if result.wasSuccessful() and result.testsRun==6 and not result.skipped else 1)
