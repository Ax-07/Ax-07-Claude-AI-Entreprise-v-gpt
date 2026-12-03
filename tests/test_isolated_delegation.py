"""Délégation explicite et bornée ; aucune activation fournisseur."""
from ai_studio import missions
from ai_studio.agents import ROLES
from ai_studio.tools import ToolContext, run_tool
from test_core import Base


class IsolatedDelegationTest(Base):
    def setUp(self):
        super().setUp()
        self.oid = self.db.add_objective("Objectif documentaire fictif")
        self.pm = missions.assign_pm(self.db, "objectif", self.oid)
        self.db.set_task(self.pm, status="running")
        self.ctx = ToolContext(self.cfg, self.db, "chef_projet", self.db.task(self.pm), list(ROLES))

    def enable(self):
        self.cfg.data["runtime"]["isolated_documents_enabled"] = True

    def delegate(self, ctx=None, **kw):
        args = {"agent":"atelier","title":"Document autonome","description":"Matière fictive complète ; rédiger note.md.",
                "execution_scope":"isolated_document",**kw}
        return run_tool("delegate_task",ctx or self.ctx,args)

    def test_default_refusal_and_historical_compatibility(self):
        n = self.db.open_task_count()
        self.assertIn("non activé",self.delegate())
        self.assertEqual(self.db.open_task_count(),n)
        self.assertIn("créée", self.delegate(execution_scope="legacy"))
        row = self.db.one("SELECT * FROM tasks WHERE title='Document autonome'")
        self.assertEqual(row["execution_scope"],"legacy")

    def test_manager_creates_isolated_and_scope_visible(self):
        self.enable()
        out = self.delegate()
        row = self.db.one("SELECT * FROM tasks WHERE title='Document autonome'")
        self.assertEqual(row["execution_scope"],"isolated_document")
        self.assertEqual(row["parent_id"],self.pm)
        self.assertEqual(row["objective_id"],self.oid)
        self.assertIn(f"travaux-isoles/tache-{row['id']}/",out)
        for name,args in (("list_tasks",{"agent":"atelier"}),("get_task_result",{"task_id":row["id"]}),("mission_status",{})):
            self.assertIn("documentaire isolé",run_tool(name,self.ctx,args))
        self.assertFalse(self.db.pending_approvals())
        self.assertEqual(self.db.task_cost(row["id"]),0)

    def test_pdg_may_delegate_in_running_managed_objective(self):
        self.enable()
        tid = self.db.add_task("Arbitrage fictif","pdg",objective_id=self.oid)
        self.db.set_task(tid,status="running")
        ctx = ToolContext(self.cfg,self.db,"pdg",self.db.task(tid),list(ROLES))
        self.assertIn("créée",self.delegate(ctx,agent="developpement"))
        row = self.db.one("SELECT * FROM tasks WHERE title='Document autonome'")
        self.assertEqual(row["created_by"],"pdg")
        self.assertEqual(row["execution_scope"],"isolated_document")

    def test_nonmanager_stale_finished_and_invalid_scope_refused(self):
        self.enable()
        tid = self.db.add_task("Recherche","recherche",objective_id=self.oid)
        self.db.set_task(tid,status="running")
        ctx = ToolContext(self.cfg,self.db,"recherche",self.db.task(tid),list(ROLES))
        n = self.db.open_task_count()
        self.assertIn("Refusé",self.delegate(ctx))
        self.assertIn("Refusé",self.delegate(execution_scope="parallel"))
        self.assertIn("Refusé",self.delegate(agent="juridique"))
        self.assertIn("Refusé",self.delegate(description=" "))
        self.ctx.finished = True
        self.assertIn("Refusé",self.delegate())
        self.ctx.finished = False
        self.ctx.claimed_attempt = 99
        self.assertIn("Refusé",self.delegate())
        self.assertEqual(self.db.open_task_count(),n)

    def test_paused_objective_and_individual_mode_refused(self):
        self.enable()
        self.db.run("UPDATE objectives SET status='paused' WHERE id=?",(self.oid,))
        self.assertIn("Refusé",self.delegate())
        self.db.run("UPDATE objectives SET status='active' WHERE id=?",(self.oid,))
        self.cfg.data["runtime"]["selected_text_enabled"]=True
        self.assertIn("Refusé",self.delegate())
        self.assertIsNone(self.db.one("SELECT id FROM tasks WHERE execution_scope='isolated_document'"))

    def test_dependencies_and_duplicate_preserve_original_mode(self):
        self.enable()
        source = self.db.add_task("Source fictive","recherche",objective_id=self.oid)
        self.assertIn("créée",self.delegate(depends_on=[source]))
        row = self.db.one("SELECT * FROM tasks WHERE title='Document autonome'")
        self.assertNotIn(row["id"],[t["id"] for t in self.db.next_tasks(50)])
        self.assertIn("Doublon",self.delegate(execution_scope="legacy"))
        self.assertEqual(self.db.task(row["id"])["execution_scope"],"isolated_document")
        self.db.set_task(source,status="done",outcome="completed")
        self.assertIn(row["id"],[t["id"] for t in self.db.next_tasks(50)])
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM tasks WHERE title='Document autonome'")[0],1)

    def test_cancel_duplicate_cannot_swap_execution_scope(self):
        self.enable()
        self.assertIn("créée",self.delegate())
        target = self.db.one("SELECT id FROM tasks WHERE title='Document autonome'")[0]
        keep = self.db.add_task("Autre version","atelier",objective_id=self.oid,created_by="chef_projet")
        out = run_tool("cancel_duplicate_task",self.ctx,{"task_id":target,"keep_id":keep,"reason":"Doublon fictif à vérifier"})
        self.assertIn("Refusé",out)
        self.assertEqual(self.db.task(target)["status"],"pending")
