"""Raccordements opérationnels de mission, sans fournisseur ni réseau."""
from unittest.mock import patch
from ai_studio import missions
from ai_studio.agents import ROLES
from ai_studio.tools import ToolContext, run_tool
from test_core import Base


class MissionOperationsTest(Base):
    def setUp(self):
        super().setUp()
        self.oid = self.db.add_objective("Catalogue interne")
        self.pm = missions.assign_pm(self.db, "objectif", self.oid)
        self.db.set_task(self.pm, status="running")
        self.ctx = ToolContext(self.cfg, self.db, "chef_projet", self.db.task(self.pm), list(ROLES))

    def delegate(self, title="Diagnostic", description="Relire les documents"):
        return run_tool("delegate_task", self.ctx, {"agent": "atelier", "title": title, "description": description})

    def test_exact_duplicate_and_distinct_steps(self):
        self.assertIn("créée", self.delegate())
        self.assertIn("Doublon", self.delegate("  DIAGNOSTIC ", "Relire  les documents"))
        self.assertIn("créée", self.delegate("Diagnostic", "Autre document"))
        self.assertEqual(len(self.db.q("SELECT id FROM tasks WHERE agent='atelier'")), 2)

    def test_cancel_only_unstarted_duplicate_same_mission(self):
        self.delegate()
        self.delegate("Diagnostic bis")
        a, b = [row[0] for row in self.db.q("SELECT id FROM tasks WHERE agent='atelier' ORDER BY id")]
        other = self.db.add_objective("Autre")
        c = self.db.add_task("Diagnostic", "atelier", objective_id=other, created_by="chef_projet")
        def cancel(target, keep):
            return run_tool("cancel_duplicate_task", self.ctx, {"task_id": target, "keep_id": keep, "reason": "Même travail documentaire"})
        self.assertIn("Refusé", cancel(c, a))
        self.assertIn("Refusé", cancel(a, a))
        self.db.set_task(a, status="running", attempts=1)
        self.assertIn("Refusé", cancel(a, b))
        self.assertIn("annulé", cancel(b, a))
        self.assertEqual(self.db.task(b)["status"], "cancelled")
        self.assertEqual(self.db.task(a)["status"], "running")
        self.assertEqual(self.db.task(c)["status"], "pending")

    def test_cancellation_preserves_approval(self):
        self.delegate()
        self.delegate("Diagnostic bis")
        a, b = [row[0] for row in self.db.q("SELECT id FROM tasks WHERE agent='atelier' ORDER BY id")]
        self.db.add_approval("atelier", b, "decision", {"question": "Continuer ?"}, "Test")
        out = run_tool("cancel_duplicate_task", self.ctx, {"task_id": b, "keep_id": a, "reason": "Même travail documentaire"})
        self.assertIn("Refusé", out)
        self.assertEqual(self.db.task(b)["status"], "pending")

    def test_costs_and_capabilities(self):
        self.delegate()
        aid = self.db.one("SELECT id FROM tasks WHERE agent='atelier'")[0]
        self.db.add_cost("atelier", aid, "test", 100, 100, 0, .012345)
        self.assertIn("0.012345", run_tool("mission_status", self.ctx, {}))
        self.assertIn("0.012345", run_tool("list_tasks", self.ctx, {"agent": "atelier"}))
        detail = run_tool("get_task_result", self.ctx, {"task_id": aid})
        self.assertIn("Relire les documents", detail)
        self.assertIn("0.012345", detail)
        self.assertIn("Solde global disponible", run_tool("budget_status", self.ctx, {}))
        self.assertIn("create_pdf", run_tool("list_agent_capabilities", self.ctx, {"agent": "atelier"}))
        self.assertIn("save_offer", run_tool("list_agent_capabilities", self.ctx, {"agent": "finance"}))
        self.assertNotIn("save_offer", ROLES["chef_projet"].all_tools())

    def test_new_instruction_read_stays_in_mission_scope(self):
        other = self.db.add_objective("Autre mission")
        tid = self.db.add_task("Diagnostic", "atelier", "Consigne privée hors mission", objective_id=other)
        out = run_tool("get_task_result", self.ctx, {"task_id": tid})
        self.assertIn("hors périmètre", out)
        self.assertNotIn("Consigne privée hors mission", out)

    def test_pdf_native_local_no_overwrite_and_scope(self):
        aid = self.db.add_task("PDF", "atelier", objective_id=self.oid)
        ctx = ToolContext(self.cfg, self.db, "atelier", self.db.task(aid), list(ROLES))
        src = self.cfg.workspace / "catalogue.html"
        src.write_text("<html><body>Catalogue</body></html>", encoding="utf-8")
        def render(cfg, local, dest):
            self.assertNotEqual(local, src)
            self.assertEqual(local.read_bytes(), src.read_bytes())
            dest.write_bytes(b"%PDF-1.4\n" + b"x" * 1500)
            return dest
        with patch("ai_studio.pdf.html_to_pdf", side_effect=render) as convert:
            self.assertIn("PDF créé", run_tool("create_pdf", ctx, {"path": "catalogue.html"}))
            self.assertIn("déjà présent", run_tool("create_pdf", ctx, {"path": "catalogue.html"}))
            self.assertIn("hors de l'espace", run_tool("create_pdf", ctx, {"path": "../config.html"}))
            self.assertIn("Refusé", run_tool("create_pdf", self.ctx, {"path": "catalogue.html"}))
            self.assertEqual(convert.call_count, 1)
        self.assertTrue(src.with_suffix(".pdf").read_bytes().startswith(b"%PDF-"))
        self.assertEqual(self.db.q("SELECT id FROM approvals"), [])
