"""Consentement historique exact, même après perte du store, sans autorité nouvelle."""
import unittest
from .recette_integration_b import NativeB
from .recette_integration_b3 import preview_body
from .recette_integration_b2 import draft_body
from test_server import ServerBase
from ai_studio import auth
from ai_studio.studio.repository import Store
from ai_studio.studio.mission import bind_owner
from ai_studio.studio.creative_draft import save_creative_draft
from ai_studio.studio.creative_owner import recover_consent
from ai_studio.studio.models import StudioError
from ai_studio.multimedia.repository import Repository
from ai_studio.multimedia.service import Service
from ai_studio.multimedia.source_authorization import revoke_source
from ai_studio.multimedia.contracts import Conflict


class RecoveryB5(NativeB):
    def test_b5_historical_consent_without_stores(self):
        ref=self.done("b5-recover")
        consent=self.consent(ref)
        self.transfer(ref)
        before=self.db.conn.total_changes
        for scope in ("studio-arrangement","multimedia"):
            folder=self.cfg.data_dir/scope
            folder.rename(folder.with_name(scope+"-preserved"))
        with self.assertRaises(Conflict):
            recover_consent(self.cfg,self.db,self.pid,ref["id"],"invalid-fixture-session")
        with self.assertRaises(StudioError):
            recover_consent(self.cfg,self.db,"0"*32,ref["id"],self.session)
        result=recover_consent(self.cfg,self.db,self.pid,ref["id"],self.session)
        self.assertEqual(result["consent"],consent)
        self.assertTrue(result["historical_only"])
        self.assertFalse(result["rights_granted"])
        self.assertFalse(result["render_allowed"])
        self.assertEqual(self.db.conn.total_changes,before)
        self.assertEqual(revoke_source(self.cfg,self.db,ref,expected_version=1,
                            session=self.session,confirmed=True)["version"],2)
        self.assertEqual(recover_consent(self.cfg,self.db,self.pid,ref["id"],self.session)["consent"]["state"],"revoked")
        with self.assertRaises(Conflict):
            revoke_source(self.cfg,self.db,ref,expected_version=1,session=self.session,confirmed=True)
        for scope in ("studio-arrangement","multimedia"):
            self.assertFalse((self.cfg.data_dir/scope).exists())


class OwnerB5(ServerBase):
    def test_b5_http_recovery_restrictive(self):
        self.store=Store(self.cfg)
        self.project=self.store.create("Fixture B5")
        self.pid=self.project["id"]
        self.objective=self.db.add_objective("Fixture B5")
        bind_owner(self.cfg,self.store,self.db,self.pid,self.objective,confirmed=True)
        self.repo=Repository(self.cfg.data_dir/"multimedia"/"jobs.sqlite3")
        self.service=Service(self.repo)
        self.session=auth.get_key(self.cfg)
        ref=NativeB.done(self,"b5-http")
        NativeB.consent(self,ref)
        asset=NativeB.transfer(self,ref)["asset"]
        project=save_creative_draft(self.cfg,self.store,self.db,self.repo,session=self.session,**draft_body(self.project,asset))
        source=self.repo.path.with_name(self.repo.path.name+".media")/ref["token"]/"result.png"
        source.rename(source.with_name("preserved.png"))
        headers={"X-AI-Studio":"1","Origin":f"http://127.0.0.1:{self.port}"}
        def post(action,body,**kw):
            return self.req("POST","/api/studio-creative/"+action,body,headers,**kw)
        lookup={"project_id":self.pid,"job_id":ref["id"]}
        self.assertEqual(post("recover-consent",lookup,session=False)[0],401)
        self.assertEqual(self.post("/api/studio-creative/recover-consent",lookup)[0],403)
        self.assertIn(post("inspect",lookup)[0],(400,409))
        self.assertEqual(post("recover-consent",dict(lookup,project_id="0"*32))[0],400)
        status,result,_=post("recover-consent",lookup)
        self.assertEqual(status,200)
        self.assertEqual(result["consent"]["reference"],ref)
        self.assertTrue(result["historical_only"])
        self.assertFalse(result["rights_granted"])
        self.assertFalse(result["render_allowed"])
        self.assertIn(post("preview",preview_body(project,asset))[0],(400,409))
        self.assertEqual(post("revoke",{"reference":ref,"expected_version":1,"confirmed":True})[0],200)
        self.assertEqual(post("recover-consent",lookup)[1]["consent"]["state"],"revoked")


if __name__=="__main__":
    suite=unittest.TestSuite([RecoveryB5("test_b5_historical_consent_without_stores"),
                             OwnerB5("test_b5_http_recovery_restrictive")])
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(0 if result.wasSuccessful() and result.testsRun==2 and not result.skipped else 1)
