"""Lecture des productions attestées, sans copie ni autorisation de publication."""
from ai_studio import missions, isolated_evidence as evidence
from ai_studio.agents import ROLES
from ai_studio.tools import ToolContext, run_tool
from ai_studio.workspace_io import isolated_root
from test_core import Base


class IsolatedReviewAccessTest(Base):
    def setUp(self):
        super().setUp()
        self.oid = self.db.add_objective("Objectif documentaire fictif")
        missions.assign_pm(self.db,"objectif",self.oid)
        self.tid = self.db.add_task("Document isolé confidentiel","atelier",objective_id=self.oid,
                                    created_by="chef_projet",execution_scope="isolated_document")
        self.db.claim_task(self.tid,0)
        self.rel = isolated_root(self.tid)+"/note.md"
        self.path = self.cfg.workspace/self.rel
        self.path.parent.mkdir(parents=True,exist_ok=True)
        self.path.write_bytes(b"Document fictif")
        self.hidden = self.path.with_name("brouillon.md")
        self.hidden.write_bytes(b"Brouillon non atteste")
        manifest = evidence.capture(self.cfg,self.db,self.tid,self.oid,[self.rel])
        evidence.finish_with_manifest(self.cfg,self.db,self.tid,self.oid,1,manifest,"Resultat confidentiel",0)

    def ctx(self, agent="chef_projet", oid=None):
        tid=self.db.add_task("Controle fictif",agent,objective_id=self.oid if oid is None else oid)
        self.db.claim_task(tid,0)
        return ToolContext(self.cfg,self.db,agent,self.db.task(tid),list(ROLES),claimed_attempt=1)

    def test_same_mission_review_reads_attested_file_and_manifest(self):
        for role in ("chef_projet","pdg","juridique","securite"):
            ctx=self.ctx(role)
            self.assertEqual(run_tool("read_file",ctx,{"path":self.rel}),"Document fictif")
            out=run_tool("get_task_result",ctx,{"task_id":self.tid})
            self.assertIn("SHA-256",out)
            self.assertIn(self.rel,out)
            self.assertNotIn("brouillon.md",out)

    def test_other_mission_and_nonreviewer_refused(self):
        other=self.db.add_objective("Autre objectif fictif")
        for ctx in (self.ctx("chef_projet",other), self.ctx("pdg",other), self.ctx("atelier")):
            self.assertIn("Refusé",run_tool("read_file",ctx,{"path":self.rel}))
            self.assertIn("Refusé",run_tool("get_task_result",ctx,{"task_id":self.tid}))
            self.assertNotIn("Resultat confidentiel",run_tool("list_tasks",ctx,{}))

    def test_unattested_and_raw_directory_refused(self):
        ctx=self.ctx()
        self.assertIn("Refusé",run_tool("read_file",ctx,{"path":isolated_root(self.tid)+"/brouillon.md"}))
        self.assertIn("Refusé",run_tool("list_files",ctx,{"folder":isolated_root(self.tid)}))
        self.assertNotIn("travaux-isoles",run_tool("list_files",ctx,{}))

    def test_changed_file_refused_even_for_manager(self):
        self.path.write_bytes(b"Modifie")
        ctx=self.ctx()
        self.assertIn("modifié",run_tool("read_file",ctx,{"path":self.rel}))
        self.assertIn("invalide",run_tool("get_task_result",ctx,{"task_id":self.tid}))

    def test_stale_and_finished_context_refused(self):
        ctx=self.ctx()
        self.db.set_task(ctx.task["id"],attempts=2)
        self.assertIn("Refusé",run_tool("read_file",ctx,{"path":self.rel}))
        ctx.claimed_attempt=2
        self.db.set_task(ctx.task["id"],status="done")
        self.assertIn("Refusé",run_tool("read_file",ctx,{"path":self.rel}))

    def test_other_mission_dossier_refused(self):
        other=self.db.add_objective("Autre objectif")
        ctx=self.ctx("pdg",other)
        self.assertIn("Refusé",run_tool("mission_status",ctx,{"kind":"objectif","id":self.oid}))
        self.assertNotIn("Resultat confidentiel",run_tool("list_tasks",ctx,{}))
        self.assertIn("mode documentaire isolé",run_tool("mission_status",self.ctx(),{}))

    def test_review_cannot_write_source_or_scan_workspace_root(self):
        ctx=self.ctx("chef_projet")
        self.assertIn("Refusé",run_tool("write_file",ctx,{"path":self.rel,"content":"Intrusion"}))
        self.assertIn("Refusé",run_tool("check_deliverable",ctx,{"path":"."}))
        self.assertEqual(self.path.read_bytes(),b"Document fictif")
        self.assertEqual(self.db.pending_approvals(),[])
