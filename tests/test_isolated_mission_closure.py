"""Clôture de mission avec preuves isolées : scénarios locaux fictifs."""
from unittest.mock import patch

from ai_studio import missions, isolated_evidence as evidence
from ai_studio.workspace_io import isolated_root
from ai_studio.agents import ROLES
from ai_studio.tools import ToolContext, run_tool
from test_core import Base


class IsolatedMissionClosureTest(Base):
    def setUp(self):
        super().setUp()
        self.oid = self.db.add_objective("Objectif documentaire fictif")
        self.pm = missions.assign_pm(self.db, "objectif", self.oid)
        self.tid = self.db.add_task("Document", "atelier", objective_id=self.oid,
                                    created_by="chef_projet", execution_scope="isolated_document")
        self.assertIsNotNone(self.db.claim_task(self.tid, 0))
        self.rel = isolated_root(self.tid)+"/note.md"
        self.path = self.cfg.workspace/self.rel
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_bytes(b"Document fictif")
        self.summary = "Document fictif produit et relu, disponible dans le dossier de la tâche."

    def finish(self):
        proof = evidence.capture(self.cfg,self.db,self.tid,self.oid,[self.rel])
        evidence.finish_with_manifest(self.cfg,self.db,self.tid,self.oid,1,proof,self.summary,0)

    def close(self):
        return missions.close(self.db,"objectif",self.oid,self.summary,cfg=self.cfg)

    def confirm(self):
        return missions.verify(self.cfg,self.db,"objectif",self.oid,"ok")

    def status(self):
        return self.db.one("SELECT status,owner_check FROM objectives WHERE id=?",(self.oid,))

    def test_complete_and_owner_confirm_require_verified_files(self):
        self.finish()
        self.assertIn("refusée",self.confirm())
        self.db.set_task(self.pm,status="running")
        ctx=ToolContext(self.cfg,self.db,"chef_projet",self.db.task(self.pm),list(ROLES))
        self.assertIn("clôturée",run_tool("close_mission",ctx,{"summary":self.summary}))
        self.assertEqual(self.status()["status"],"done")
        self.assertIsNone(self.status()["owner_check"])
        self.assertIn("confirmée",self.confirm())
        self.assertEqual(self.status()["owner_check"],"ok")
        self.assertEqual(self.db.task(self.tid)["outcome"],"verified")

    def test_incomplete_blocked_failed_or_rejected_task_refuses_success(self):
        for status,outcome in (("blocked",None),("failed",None),("done","partial"),
                               ("done","answered"),("done","rejected"),("done","completed")):
            self.db.set_task(self.tid,status=status,outcome=outcome)
            self.assertIn("refusée",self.close())
            self.assertIn("refusée",self.confirm())
            self.assertEqual(self.status()["status"],"active")

    def test_changed_file_blocks_both_confirmation_levels(self):
        self.finish()
        self.path.write_bytes(b"Document modifie")
        self.assertIn("preuve matérielle",self.close())
        self.path.write_bytes(b"Document fictif")
        self.assertIn("clôturée",self.close())
        self.path.unlink()
        self.assertIn("preuve matérielle",self.confirm())
        self.assertIsNone(self.status()["owner_check"])

    def test_unresolved_finance_blocks_both_confirmation_levels(self):
        self.finish()
        self.db.run("INSERT INTO budget_operations(reservation_id,agent,task_id,model,reserved_usd,state,updated_at) "
                    "VALUES (99,'atelier',?,'fictif',0.01,'uncertain','2026-01-01')",(self.tid,))
        self.assertIn("financière",self.close())
        self.assertIn("financière",self.confirm())
        self.db.run("UPDATE budget_operations SET state='released' WHERE reservation_id=99")
        self.assertIn("clôturée",self.close())
        self.db.run("INSERT INTO budget_reservations(agent,task_id,model,usd,created_at) VALUES ('atelier',?,'fictif',0.01,'2026-01-01')",(self.tid,))
        self.assertIn("financière",self.confirm())
        self.assertIsNone(self.status()["owner_check"])

    def test_internal_close_without_config_refuses_and_pause_remains_possible(self):
        self.finish()
        self.assertIn("contrôle matériel",missions.close(self.db,"objectif",self.oid,self.summary))
        self.db.set_task(self.tid,status="blocked",outcome=None)
        self.assertIn("suspendue",missions.close(self.db,"objectif",self.oid,self.summary,outcome="paused"))
        self.assertEqual(self.status()["status"],"paused")
        self.assertIn("refusée",self.confirm())

    def test_other_objective_not_blocked_by_isolated_failure(self):
        self.db.set_task(self.tid,status="failed")
        other=self.db.add_objective("Objectif historique indépendant")
        self.assertIn("clôturée",missions.close(self.db,"objectif",other,self.summary))
        self.assertIn("confirmée",missions.verify(self.cfg,self.db,"objectif",other,"ok"))

    def test_state_change_after_evidence_read_refuses_atomic_close(self):
        self.finish()
        original=evidence.load_verified
        def changed(*args):
            proof=original(*args)
            self.db.set_task(self.tid,outcome="rejected")
            return proof
        with patch.object(evidence,"load_verified",side_effect=changed):
            self.assertIn("modifié pendant",self.close())
        self.assertEqual(self.status()["status"],"active")
