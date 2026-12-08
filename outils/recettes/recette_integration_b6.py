"""B6 : historique natif exact, dossier technique distinct, aucun rendu Creative."""
from copy import deepcopy
import hashlib
import json
import time
import unittest

from .recette_integration_b import NativeB
from .recette_integration_b2 import draft_body
from test_server import ServerBase
from ai_studio import auth
from ai_studio.studio.repository import Store
from ai_studio.studio.mission import bind_owner
from ai_studio.multimedia.repository import Repository
from ai_studio.multimedia.service import Service
from ai_studio.studio.creative_draft import save_creative_draft
from ai_studio.studio.creative_history import history_targets,change_history
from ai_studio.studio.creative_render_review import review
from ai_studio.studio.models import StudioError
from ai_studio.studio.render.jobs import Queue
from ai_studio.multimedia.contracts import Conflict
from ai_studio.multimedia.source_authorization import revoke_source


class NativeB6(NativeB):
    def draft(self,name):
        ref=self.done(name)
        self.consent(ref)
        asset=self.transfer(ref)["asset"]
        saved=save_creative_draft(self.cfg,self.store,self.db,self.repo,session=self.session,
                                  **draft_body(self.project,asset))
        return ref,asset,saved

    def change(self,revision,action,**overrides):
        with self.store.transaction() as local:
            target=history_targets(self.store,local,self.pid)[action]
        args={k:target[k] for k in ("target_revision","document_sha256","sources")}
        args.update(overrides)
        return change_history(self.cfg,self.store,self.db,self.repo,self.pid,
              expected_revision=revision,action=action,session=self.session,confirmed=True,**args)

    def test_b6_native_history_exact_and_revoked_redo(self):
        ref,asset,saved=self.draft("b6-history")
        with self.assertRaises(StudioError):
            self.change(2,"undo",document_sha256="0"*64)
        self.assertEqual(self.store.get(self.pid),saved)
        undone=self.change(2,"undo")
        self.assertEqual(undone["document"],self.project["document"])
        self.assertTrue(undone["can_redo"])
        redone=self.change(3,"redo")
        self.assertEqual(redone["document"],saved["document"])
        with self.assertRaises(StudioError):
            self.change(3,"undo")
        self.change(4,"undo")
        revoke_source(self.cfg,self.db,ref,expected_version=1,session=self.session,confirmed=True)
        before=self.store.get(self.pid)
        with self.assertRaises((Conflict,StudioError)):
            self.change(5,"redo")
        self.assertEqual(self.store.get(self.pid),before)
        self.assertEqual([x["kind"] for x in self.store.history(self.pid)],
                         ["undo","redo","undo","save","create"])

    def test_b6_review_exact_evidence_no_render_authority(self):
        ref,asset,saved=self.draft("b6-review")
        args={"expected_revision":2,"profile":"draft","session":self.session,"confirmed":True}
        def call(**kw):
            return review(self.cfg,self.store,self.db,self.repo,self.pid,**dict(args,**kw))
        before=self.db.conn.total_changes
        reference=call()["reference"]
        aid=asset["id"]
        evidence={aid:b"Fictional independent test document, no legal right."}
        now=int(time.time())
        dossier={"reference":reference,"claims":[{"source":reference["sources"][0],
                   "scope":"local-render-review","evidence_sha256":hashlib.sha256(evidence[aid]).hexdigest(),
                   "valid_from":now-60,"valid_until":now+3600}]}
        result=call(dossier=dossier,evidence=evidence)
        self.assertTrue(result["technical_evidence_verified"])
        self.assertFalse(result["legal_rights_verified"])
        self.assertFalse(result["rights_granted"])
        self.assertFalse(result["render_allowed"])
        self.assertEqual(self.db.conn.total_changes,before)
        self.assertEqual(self.store.get(self.pid),saved)
        with self.assertRaises(StudioError):
            Queue(self.store).enqueue(self.pid,2,"draft")
        for field,value in (("plan_sha256","0"*64),("revision",True),("project_id","0"*32)):
            bad=deepcopy(dossier);bad["reference"][field]=value
            with self.assertRaises(StudioError):
                call(dossier=bad,evidence=evidence)
        bad=deepcopy(dossier);bad["claims"][0]["valid_until"]=now-1
        with self.assertRaises(StudioError):
            call(dossier=bad,evidence=evidence)
        with self.assertRaises(StudioError):
            call(dossier=dossier,evidence={aid:b"tampered"})
        consent=json.dumps(self.consent_record(ref)).encode()
        bad=deepcopy(dossier);bad["claims"][0]["evidence_sha256"]=hashlib.sha256(consent).hexdigest()
        with self.assertRaises(StudioError):
            call(dossier=bad,evidence={aid:consent})
        revoke_source(self.cfg,self.db,ref,expected_version=1,session=self.session,confirmed=True)
        with self.assertRaises((Conflict,StudioError)):
            call(dossier=dossier,evidence=evidence)

    def consent_record(self,ref):
        from ai_studio.multimedia.source_authorization import _read
        return _read(self.db.conn,ref["id"])


class OwnerB6(ServerBase):
    def test_b6_http_exact_history_refusals(self):
        self.store=Store(self.cfg)
        self.project=self.store.create("Fixture B6")
        self.pid=self.project["id"]
        self.objective=self.db.add_objective("Fixture B6")
        bind_owner(self.cfg,self.store,self.db,self.pid,self.objective,confirmed=True)
        self.repo=Repository(self.cfg.data_dir/"multimedia"/"jobs.sqlite3")
        self.service=Service(self.repo)
        self.session=auth.get_key(self.cfg)
        ref=NativeB.done(self,"b6-http")
        NativeB.consent(self,ref)
        asset=NativeB.transfer(self,ref)["asset"]
        saved=save_creative_draft(self.cfg,self.store,self.db,self.repo,session=self.session,
                                  **draft_body(self.project,asset))
        headers={"X-AI-Studio":"1","Origin":f"http://127.0.0.1:{self.port}"}
        def post(action,body,**kw):
            return self.req("POST","/api/studio-creative/"+action,body,headers,**kw)
        lookup={"project_id":self.pid,"job_id":ref["id"]}
        status,value,_=post("inspect",lookup)
        self.assertEqual(status,200)
        target=value["history_targets"]["undo"]
        payload={"project_id":self.pid,"expected_revision":2,"action":"undo","confirmed":True,
                 **{k:target[k] for k in ("target_revision","document_sha256","sources")}}
        self.assertEqual(post("history",payload,session=False)[0],401)
        self.assertEqual(self.post("/api/studio-creative/history",payload)[0],403)
        self.assertEqual(post("history",payload,host="evil.invalid")[0],403)
        self.assertEqual(post("history",dict(payload,document_sha256="0"*64))[0],409)
        self.assertIn(post("history",dict(payload,confirmed=False))[0],(400,409))
        self.assertEqual(self.store.get(self.pid),saved)
        status,value,_=post("history",payload)
        self.assertEqual(status,200)
        self.assertEqual(value["project"]["document"],self.project["document"])
        self.assertFalse(value["rights_granted"])
        self.assertFalse(value["render_allowed"])
        self.assertEqual(post("history",payload)[0],409)
        status,value,_=post("inspect",lookup)
        self.assertEqual(status,200)
        target=value["history_targets"]["redo"]
        redo={"project_id":self.pid,"expected_revision":3,"action":"redo","confirmed":True,
              **{k:target[k] for k in ("target_revision","document_sha256","sources")}}
        revoke_source(self.cfg,self.db,ref,expected_version=1,session=self.session,confirmed=True)
        self.assertIn(post("history",redo)[0],(400,409))
        self.assertEqual(self.store.get(self.pid)["revision"],3)
        self.assertEqual(self.store.get(self.pid)["document"],self.project["document"])


if __name__=="__main__":
    suite=unittest.TestSuite([NativeB6(n) for n in unittest.defaultTestLoader.getTestCaseNames(NativeB6)
                              if n.startswith("test_b6_")]+[OwnerB6("test_b6_http_exact_history_refusals")])
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(0 if result.wasSuccessful() and result.testsRun==3 and not result.skipped else 1)
