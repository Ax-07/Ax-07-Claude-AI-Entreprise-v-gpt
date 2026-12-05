"""Dépendances persistantes : aucun modèle réel, aucune action externe."""
import sqlite3

from ai_studio import missions, schema_migrations as schema
from ai_studio.agents import ROLES
from ai_studio.db import DB
from ai_studio.runner import run_task
from ai_studio.tools import ToolContext, run_tool
from test_core import Base, FakeLLM


class TaskDependenciesTest(Base):
    def setUp(self):
        super().setUp()
        self.oid = self.db.add_objective("Mission fictive")
        self.pm = missions.assign_pm(self.db, "objectif", self.oid)
        self.db.set_task(self.pm, status="running")
        self.ctx = ToolContext(self.cfg, self.db, "chef_projet", self.db.task(self.pm), list(ROLES))

    def task(self, title="Recherche", agent="recherche", **kw):
        return self.db.add_task(title, agent, objective_id=self.oid, created_by="chef_projet", **kw)

    def ready(self):
        return [t["id"] for t in self.db.next_tasks(50)]

    def test_only_complete_or_verified_releases(self):
        a = self.task()
        b = self.task("Synthèse", depends_on=[a], priority=1)
        for status, outcome in [("pending", None), ("running", None), ("failed", None),
                                ("blocked", None), ("done", "partial"), ("done", "answered"),
                                ("done", "rejected"), ("done", None), ("cancelled", None)]:
            self.db.set_task(a, status=status, outcome=outcome)
            self.assertNotIn(b, self.ready())
            self.assertIsNone(self.db.claim_task(b, 0))
        for outcome in ("completed", "verified"):
            self.db.set_task(a, status="done", outcome=outcome)
            self.assertIn(b, self.ready())
        self.assertIsNotNone(self.db.claim_task(b, 0))

    def test_two_prerequisites_and_parent_not_implicit(self):
        a, b = self.task("A"), self.task("B")
        c = self.task("C", depends_on=[a, b], priority=1)
        d = self.task("D", parent_id=self.pm)
        e = self.task("E", depends_on=[c])
        self.assertIn(d, self.ready())
        self.assertNotIn(c, self.ready())
        self.db.set_task(a, status="done", outcome="completed")
        self.assertNotIn(c, self.ready())
        self.db.set_task(b, status="done", outcome="completed")
        self.assertEqual(self.ready()[0], c)
        self.assertNotIn(e, self.ready())

    def test_tool_scope_and_invalid_inputs(self):
        a = self.task()
        other = self.db.add_objective("Autre")
        outside = self.db.add_task("Privé", "recherche", objective_id=other)
        base = {"agent": "atelier", "title": "Production", "description": "Document fictif"}
        count = self.db.one("SELECT COUNT(*) FROM tasks")[0]
        for deps in ([outside], [999999], [True], [a, a], "1", [0]):
            self.assertIn("Refusé", run_tool("delegate_task", self.ctx, {**base, "depends_on": deps}))
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM tasks")[0], count)
        out = run_tool("delegate_task", self.ctx, {**base, "depends_on": [a]})
        self.assertIn("créée", out)
        b = self.db.one("SELECT id FROM tasks WHERE title='Production'")[0]
        self.assertNotIn(b, self.ready())
        self.assertIn("non satisfait", run_tool("get_task_result", self.ctx, {"task_id": b}))
        self.assertIn("Prérequis", run_tool("mission_status", self.ctx, {}))
        self.assertIn("Prérequis", run_tool("list_tasks", self.ctx, {"agent": "atelier"}))

    def test_stale_selection_refuses_runner_without_model_or_cost(self):
        a = self.task()
        b = self.task("Après", depends_on=[a])
        self.db.set_task(a, status="done", outcome="completed")
        selected = next(t for t in self.db.next_tasks(50) if t["id"] == b)
        db2 = DB(self.cfg.db_path)
        try:
            db2.set_task(a, outcome="partial")
        finally:
            db2.conn.close()
        llm = FakeLLM([])
        self.assertEqual(run_task(self.cfg, self.db, llm, self.guard, selected), "skipped")
        self.assertEqual(llm.calls, [])
        self.assertEqual(self.db.task(b)["attempts"], 0)
        self.assertEqual(self.db.task_cost(b), 0)

    def test_deleted_prerequisite_never_releases_and_dependent_cleanup(self):
        a = self.task()
        b = self.task("Après", depends_on=[a])
        self.db.run("DELETE FROM tasks WHERE id=?", (a,))
        self.assertNotIn(b, self.ready())
        self.assertIn("absent", self.db.dependency_summaries([b])[b])
        self.db.run("DELETE FROM tasks WHERE id=?", (b,))
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM task_dependencies")[0], 0)

    def test_duplicate_cancellation_cannot_remove_prerequisite(self):
        a = self.task("A")
        keep = self.task("B")
        self.task("Après", depends_on=[a], agent="atelier")
        out = run_tool("cancel_duplicate_task", self.ctx,
                       {"task_id": a, "keep_id": keep, "reason": "Doublon fictif confirmé"})
        self.assertIn("Refusé", out)
        self.assertEqual(self.db.task(a)["status"], "pending")

    def test_atomic_creation_rolls_back_on_insert_failure(self):
        a = self.task()
        count = self.db.one("SELECT COUNT(*) FROM tasks")[0]
        self.db.run("CREATE TRIGGER fictive_failure BEFORE INSERT ON task_dependencies "
                    "BEGIN SELECT RAISE(ABORT,'fictif'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.task("Ne doit pas rester", depends_on=[a])
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM tasks")[0], count)
        self.assertFalse(self.db.conn.in_transaction)

    def test_version_one_upgrade_preserves_tasks_and_rejects_downgrade(self):
        a = self.task()
        self.db.run("DROP TRIGGER task_dependencies_cleanup")
        self.db.run("DROP TABLE task_dependencies")
        self.db.run("DELETE FROM _hq_schema_migrations WHERE version>=2")
        self.db.run("PRAGMA user_version=1")
        other = DB(self.cfg.db_path)
        try:
            self.assertEqual(schema.check_version(other.conn, schema.STUDIO_MIGRATIONS), len(schema.STUDIO_MIGRATIONS))
            self.assertEqual(other.task(a)["title"], "Recherche")
            self.assertEqual(other.one("SELECT COUNT(*) FROM task_dependencies")[0], 0)
            with self.assertRaises(schema.SchemaError):
                schema.check_version(other.conn, ("studio-baseline-r09",))
        finally:
            other.conn.close()

    def correction(self, status="done", outcome="completed", agent="recherche"):
        a = self.task("Source", agent=agent)
        self.db.set_task(a, status="done", outcome="partial", result="Première tentative incomplète")
        b = self.task("Correction", agent=agent)
        self.db.set_task(b, status=status, outcome=outcome, result="Document corrigé")
        return a, b

    def replan(self, a, b, ctx=None):
        return run_tool("replan_dependency", ctx or self.ctx,
                        {"prerequisite_id": a, "replacement_id": b, "reason": "Correction complète du même livrable documentaire"})

    def test_replan_rebuilds_chain_and_keeps_other_dependencies(self):
        a = self.task("Source")
        self.db.set_task(a, status="done", outcome="partial", result="Ancien résultat")
        other = self.task("Autre étude")
        first = self.task("Production", agent="atelier", depends_on=[a, other])
        second = self.task("Contrôle", agent="juridique", depends_on=[first])
        last = self.task("Synthèse", agent="atelier", depends_on=[first, second])
        b = self.task("Correction")
        self.db.set_task(b, status="done", outcome="completed", result="Document corrigé")
        self.assertIn("Plan reconstitué", self.replan(a, b))
        new = [self.db.one("SELECT id FROM tasks WHERE title=? AND status='pending'", (self.db.task(t)["title"],))[0]
               for t in (first, second, last)]
        def deps(tid):
            return {r[0] for r in self.db.q("SELECT prerequisite_id FROM task_dependencies WHERE task_id=?", (tid,))}
        self.assertEqual(deps(new[0]), {b, other})
        self.assertEqual(deps(new[1]), {new[0]})
        self.assertEqual(deps(new[2]), {new[0], new[1]})
        self.assertEqual(deps(first), {a, other})
        self.assertEqual(self.db.task(a)["result"], "Ancien résultat")
        self.assertTrue(all(self.db.task(t)["status"] == "cancelled" for t in (first, second, last)))
        self.assertNotIn(new[0], self.ready())
        self.db.set_task(other, status="done", outcome="completed")
        self.assertIn(new[0], self.ready())
        self.assertNotIn(new[1], self.ready())
        self.assertIn("Refusé", self.replan(a, b))

    def test_replan_refuses_partial_correction_and_live_source(self):
        a, b = self.correction(outcome="partial")
        c = self.task("Production", depends_on=[a])
        self.assertIn("Refusé", self.replan(a, b))
        self.db.set_task(b, outcome="completed")
        self.db.set_task(a, status="running")
        self.assertIn("Refusé", self.replan(a, b))
        self.assertEqual(self.db.task(c)["status"], "pending")

    def test_replan_refuses_attempted_descendant_and_approval(self):
        a, b = self.correction()
        c = self.task("Production", depends_on=[a])
        self.db.set_task(c, attempts=1)
        self.assertIn("Refusé", self.replan(a, b))
        self.db.set_task(c, attempts=0)
        self.db.add_approval("recherche", a, "decision", {"question": "Fictif"}, "Test")
        self.assertIn("Refusé", self.replan(a, b))
        self.assertEqual(self.db.task(c)["status"], "pending")

    def test_replan_refuses_other_objective_and_wrong_actor(self):
        a, b = self.correction()
        c = self.task("Production", depends_on=[a])
        other = self.db.add_objective("Autre")
        outside = self.db.add_task("Correction extérieure", "recherche", objective_id=other)
        self.db.set_task(outside, status="done", outcome="completed", result="Fictif")
        self.assertIn("Refusé", self.replan(a, outside))
        ctx = ToolContext(self.cfg, self.db, "atelier", self.db.task(c), list(ROLES))
        self.assertIn("Refusé", self.replan(a, b, ctx))
        self.assertEqual(self.db.task(c)["status"], "pending")

    def test_replan_refuses_correction_depending_on_source(self):
        a = self.task("Source")
        b = self.task("Correction dépendante", depends_on=[a])
        self.db.set_task(a, status="done", outcome="partial", result="Incomplet")
        self.db.set_task(b, status="done", outcome="completed", result="Fictif")
        c = self.task("Production", depends_on=[a])
        self.assertIn("Refusé", self.replan(a, b))
        self.assertEqual(self.db.task(c)["status"], "pending")

    def test_replan_transaction_rolls_back_all_steps(self):
        a, b = self.correction()
        c = self.task("Production", depends_on=[a])
        self.task("Suite", depends_on=[c])
        count = self.db.one("SELECT COUNT(*) FROM tasks")[0]
        self.db.run("CREATE TRIGGER fictive_replan_failure BEFORE INSERT ON tasks "
                    "WHEN NEW.title='Suite' BEGIN SELECT RAISE(ABORT,'fictif'); END")
        out = self.replan(a, b)
        self.assertIn("Erreur", out)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM tasks")[0], count)
        self.assertEqual(self.db.task(c)["status"], "pending")
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM events WHERE message LIKE 'Replanification%'")[0], 0)
        self.assertFalse(self.db.conn.in_transaction)

    def test_isolated_prerequisite_requires_current_internal_manifest(self):
        from ai_studio import isolated_evidence as evidence
        from ai_studio.workspace_io import isolated_root
        import json
        a=self.task("Source isolée",execution_scope="isolated_document")
        b=self.task("Suite",depends_on=[a])
        self.assertIsNotNone(self.db.claim_task(a,0))
        rel=isolated_root(a)+"/note.md"
        path=self.cfg.workspace/rel
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_bytes(b"Fictif")
        proof=evidence.capture(self.cfg,self.db,a,self.oid,[rel])
        self.db.set_task(a,status="done",outcome="completed")
        key=evidence.manifest_key(a,1)
        for raw in (None,"invalide","{}",json.dumps({**proof,"attempt":2}),
                    json.dumps({**proof,"objective_id":self.oid+1}),
                    json.dumps({**proof,"files":[]})):
            if raw is None:
                self.db.run("DELETE FROM kv WHERE k=?",(key,))
            else:
                self.db.kv_set(key,raw)
            self.assertNotIn(b,self.ready())
            self.assertIsNone(self.db.claim_task(b,0))
            self.assertIn("manifeste",self.db.dependency_summaries([b])[b])
        self.db.run("DELETE FROM kv WHERE k=?",(key,))
        self.db.set_task(a,status="running",outcome=None)
        evidence.finish_with_manifest(self.cfg,self.db,a,self.oid,1,proof,"Fictif",0)
        self.assertIn(b,self.ready())
        self.assertIn("[satisfait]",self.db.dependency_summaries([b])[b])
        self.assertIsNotNone(self.db.claim_task(b,0))

    def test_manifest_removed_after_selection_refuses_model_and_cost(self):
        from ai_studio import isolated_evidence as evidence
        from ai_studio.workspace_io import isolated_root
        a=self.task("Source isolée",execution_scope="isolated_document")
        b=self.task("Suite",depends_on=[a])
        self.assertIsNotNone(self.db.claim_task(a,0))
        rel=isolated_root(a)+"/note.md"
        path=self.cfg.workspace/rel
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_bytes(b"Fictif")
        proof=evidence.capture(self.cfg,self.db,a,self.oid,[rel])
        evidence.finish_with_manifest(self.cfg,self.db,a,self.oid,1,proof,"Fictif",0)
        selected=next(t for t in self.db.next_tasks(50) if t["id"]==b)
        self.db.run("DELETE FROM kv WHERE k=?",(evidence.manifest_key(a,1),))
        llm=FakeLLM([])
        self.assertEqual(run_task(self.cfg,self.db,llm,self.guard,selected),"skipped")
        self.assertEqual(llm.calls,[])
        self.assertEqual(self.db.task(b)["attempts"],0)
        self.assertEqual(self.db.task_cost(b),0)
