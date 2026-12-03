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
        self.db.run("DELETE FROM _hq_schema_migrations WHERE version=2")
        self.db.run("PRAGMA user_version=1")
        other = DB(self.cfg.db_path)
        try:
            self.assertEqual(schema.check_version(other.conn, schema.STUDIO_MIGRATIONS), 2)
            self.assertEqual(other.task(a)["title"], "Recherche")
            self.assertEqual(other.one("SELECT COUNT(*) FROM task_dependencies")[0], 0)
            with self.assertRaises(schema.SchemaError):
                schema.check_version(other.conn, ("studio-baseline-r09",))
        finally:
            other.conn.close()
