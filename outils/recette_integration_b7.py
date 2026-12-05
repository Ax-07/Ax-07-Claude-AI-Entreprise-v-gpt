"""B7 : contexte de l'éditeur réel, refus natifs sans nouveau moteur."""
import unittest
from .recette_integration_b import NativeB
from .recette_integration_b2 import draft_body
from test_server import ServerBase
from ai_studio import auth
from ai_studio.studio.repository import Store
from ai_studio.studio.mission import bind_owner
from ai_studio.studio.creative_draft import save_creative_draft
from ai_studio.multimedia.repository import Repository
from ai_studio.multimedia.service import Service
from ai_studio.multimedia.source_authorization import revoke_source


class OwnerB7(ServerBase):
    def test_b7_editor_context_exact_project_and_revocation(self):
        self.store=Store(self.cfg)
        self.project=self.store.create("Fixture B7")
        self.pid=self.project["id"]
        self.objective=self.db.add_objective("Fixture B7")
        bind_owner(self.cfg,self.store,self.db,self.pid,self.objective,confirmed=True)
        self.repo=Repository(self.cfg.data_dir/"multimedia"/"jobs.sqlite3")
        self.service=Service(self.repo)
        self.session=auth.get_key(self.cfg)
        ref=NativeB.done(self,"b7-editor")
        NativeB.consent(self,ref)
        asset=NativeB.transfer(self,ref)["asset"]
        saved=save_creative_draft(self.cfg,self.store,self.db,self.repo,session=self.session,
                                  **draft_body(self.project,asset))
        other=self.store.create("Other fixture")
        bind_owner(self.cfg,self.store,self.db,other["id"],self.objective,confirmed=True)
        path="/api/studio-creative/editor-context"
        headers={"X-AI-Studio":"1","Origin":f"http://127.0.0.1:{self.port}"}
        payload={"project_id":self.pid,"job_id":ref["id"]}
        self.assertEqual(self.req("POST",path,payload,headers,session=False)[0],401)
        self.assertEqual(self.post(path,payload)[0],403)
        status,value,_=self.req("POST",path,payload,headers)
        self.assertEqual(status,200)
        self.assertEqual(value["project"],saved)
        self.assertEqual([a["id"] for a in value["assets"]],[asset["id"]])
        self.assertEqual(value["assets"][0]["license"],{"status":"unknown"})
        self.assertEqual(value["sources"],[{"asset_id":asset["id"],"sha256":asset["sha256"],"version":1}])
        self.assertFalse(value["rights_granted"])
        self.assertFalse(value["render_allowed"])
        self.assertIn(self.req("POST",path,dict(payload,project_id=other["id"]),headers)[0],(400,409))
        revoke_source(self.cfg,self.db,ref,expected_version=1,session=self.session,confirmed=True)
        self.assertIn(self.req("POST",path,payload,headers)[0],(400,409))
        self.assertEqual(self.store.get(self.pid),saved)


if __name__=="__main__":
    result=unittest.TextTestRunner(verbosity=2).run(unittest.TestSuite([OwnerB7("test_b7_editor_context_exact_project_and_revocation")]))
    raise SystemExit(0 if result.wasSuccessful() and result.testsRun==1 and not result.skipped else 1)
