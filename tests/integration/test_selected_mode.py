"""Mode individuel natif : profils temporaires, aucune API réelle."""
from argparse import Namespace
from unittest.mock import patch

from ai_studio import __main__ as cli
from ai_studio.llm import LLMError
from ai_studio.orchestrator import Studio
from ai_studio.runner import run_task
from test_core import Base, FakeLLM
from test_server import ServerBase


class SelectedModeHTTPTest(ServerBase):
    def setUp(self):
        super().setUp()
        self.cfg.data["runtime"]["selected_text_enabled"] = True
        self.headers = {"X-AI-Studio": "1", "Origin": f"http://127.0.0.1:{self.port}"}

    def test_create_autonomous_task_without_provider(self):
        body = {"agent": "data", "title": "Note", "description": "Exemple synthétique"}
        with patch("ai_studio.llm.make_llm", side_effect=AssertionError("transport interdit")):
            self.assertEqual(self.req("POST", "/api/tasks", body, self.headers, session=False)[0], 401)
            self.assertEqual(self.post("/api/tasks", body)[0], 403)
            self.assertEqual(self.req("POST", "/api/tasks", {**body, "objective_id": 1}, self.headers)[0], 400)
            status, row, _ = self.req("POST", "/api/tasks", body, self.headers)
            self.assertEqual(status, 200)
        self.assertEqual(row["created_by"], "owner")
        self.assertEqual(row["selected_text_only"], 1)
        self.assertEqual(row["status"], "pending")
        self.assertIsNone(row["objective_id"])
        self.assertIsNone(row["order_ref"])
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM tasks")[0], 1)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_operations")[0], 0)

    def test_individual_task_cannot_escape_after_mode_switch(self):
        import os
        import sqlite3
        from ai_studio.llm import BudgetGuard
        from ai_studio.task_retry import retry_legacy
        self.cfg.data["provider"] = "anthropic"
        with patch.dict(os.environ, {"ANTHROPIC_API_KEY": "fixture-only"}):
            body = {"agent": "data", "title": "Automation", "description": "Fixture"}
            status, row, _ = self.req("POST", "/api/tasks", body, self.headers)
            self.assertEqual(status, 200)
            tid = row["id"]
            ordinary = self.db.add_task("Ordinaire", "data")
            fake = FakeLLM([[{"type": "text", "text": "Résultat borné"}]])
            self.cfg.data["runtime"]["selected_text_enabled"] = False
            self.assertEqual([t["id"] for t in self.db.next_tasks(20)], [ordinary])
            self.assertIsNone(self.db.claim_task(tid, 0))
            guard = BudgetGuard(self.cfg, self.db)
            self.assertEqual(run_task(self.cfg, self.db, fake, guard, self.db.task(tid)), "skipped")
            self.assertEqual(Studio(self.cfg, self.db, fake).run_selected_text(tid), "skipped")
            self.assertEqual(fake.calls, [])
            self.assertEqual(self.db.task(tid)["attempts"], 0)
            with self.assertRaises(sqlite3.IntegrityError):
                self.db.set_task(tid, selected_text_only=0)
            self.db.conn.rollback()
            self.db.set_task(tid, status="blocked")
            self.assertEqual(retry_legacy(self.cfg, self.db, tid), 0)
            self.assertEqual(retry_legacy(self.cfg, self.db), 0)
            self.assertEqual(self.db.task(tid)["status"], "blocked")
            # Remise en attente de fixture seulement ; le port historique la refuse.
            self.db.set_task(tid, status="pending")
            self.cfg.data["runtime"]["selected_text_enabled"] = True
            plan = self.req("GET", f"/api/tasks/{tid}")[1]["selected_text_preview"]
            consent = {"confirm": True, "digest": plan["confirmation_digest"], "max_micros": 50000}
            with patch("ai_studio.llm.make_llm", return_value=fake):
                code, result, _ = self.req("POST", f"/api/tasks/{tid}/execute-text", consent, self.headers)
                self.assertEqual(code, 200)
                self.assertEqual(result["task"]["result"], "Résultat borné")
                self.assertEqual(self.req("POST", f"/api/tasks/{tid}/execute-text", consent, self.headers)[0], 409)
            self.assertEqual(len(fake.calls), 1)
            self.assertEqual(fake.calls[0]["tools"], [])
            self.assertEqual(self.db.task(ordinary)["status"], "pending")

    def test_reject_other_effect_routes_before_native_dispatch(self):
        tid = self.db.add_task("Ancienne tâche", "data")
        self.db.set_task(tid, status="blocked", attempts=1)
        with patch("ai_studio.automation.native_entry.http_hook", side_effect=AssertionError("automation interdite")), patch(
                "ai_studio.server._chat_send", side_effect=AssertionError("chat interdit")):
            for path in ("/api/chat", "/api/automation", "/api/approvals/1",
                         "/api/video/sample", f"/api/tasks/{tid}/retry"):
                self.assertEqual(self.req("POST", path, {}, self.headers)[0], 403, path)
            self.assertEqual(self.req("GET", "/api/video/voices")[0], 403)
            self.assertEqual(self.req("GET", "/api/tasks")[0], 200)
        self.assertEqual(self.db.task(tid)["status"], "blocked")

    def test_disabled_creation_is_not_implicit_activation(self):
        self.cfg.data["runtime"]["selected_text_enabled"] = False
        body = {"agent": "data", "title": "Note", "description": "Fixture"}
        self.assertEqual(self.req("POST", "/api/tasks", body, self.headers)[0], 404)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM tasks")[0], 0)


class SelectedModeEngineTest(Base):
    def test_general_engine_refused_before_any_effect(self):
        self.cfg.data["runtime"]["selected_text_enabled"] = True
        tid = self.db.add_task("Note", "data")
        fake = FakeLLM([])
        studio = Studio(self.cfg, self.db, fake)
        with patch.object(cli, "_studio", side_effect=AssertionError("client interdit")), patch.object(
                Studio, "recover", side_effect=AssertionError("recovery interdit")), patch.object(
                Studio, "_cycle_locked", side_effect=AssertionError("cycle interdit")):
            with self.assertRaises(RuntimeError):
                cli.cmd_run(self.cfg, self.db, Namespace())
            with self.assertRaises(RuntimeError):
                studio.run_forever()
            with self.assertRaises(RuntimeError):
                studio.cycle()
        self.assertEqual(run_task(self.cfg, self.db, fake, self.guard, self.db.task(tid)), "skipped")
        self.assertEqual(studio.run_selected_text(tid), "skipped")
        self.assertEqual(fake.calls, [])
        self.assertEqual(self.db.task(tid)["attempts"], 0)

    def test_recovery_blocks_interrupted_claim_without_automatic_transport(self):
        self.cfg.data["runtime"]["selected_text_enabled"] = True
        tid = self.db.add_task("Interrompue", "data")
        self.assertIsNotNone(self.db.claim_task(tid, 0))
        fake = FakeLLM([])
        studio = Studio(self.cfg, self.db, fake)
        studio.recover()
        self.assertEqual(self.db.task(tid)["status"], "blocked")
        with self.assertRaises(RuntimeError):
            cli.cmd_relancer(self.cfg, self.db, Namespace(id=tid))
        self.assertEqual(studio.run_selected_text(tid), "skipped")
        self.assertEqual(fake.calls, [])

    def test_historical_requeue_refused_after_selected_reservation(self):
        from ai_studio.runner import selected_text_preview
        import os
        self.cfg.data["runtime"]["selected_text_enabled"] = True
        self.cfg.data["provider"] = "anthropic"
        os.environ["ANTHROPIC_API_KEY"] = "fixture"
        tid = self.db.add_task("Note", "data")
        fake = FakeLLM([])
        plan = selected_text_preview(self.cfg, self.db, self.db.task(tid))
        body = {"digest": plan["confirmation_digest"], "max_micros": 50000}
        with patch.object(fake, "complete", side_effect=LLMError("fixture", uncertain=True)) as complete:
            self.assertEqual(Studio(self.cfg, self.db, fake).run_selected_text(tid, confirmation=body), "blocked")
            self.assertEqual(complete.call_count, 1)
        self.cfg.data["runtime"]["selected_text_enabled"] = False
        from ai_studio.server import retry_task, ApiError
        before = dict(self.db.task(tid))
        with patch.object(cli, "_out") as output:
            cli.cmd_relancer(self.cfg, self.db, Namespace(id=tid))
            output.assert_called_once_with("0 tâche(s) remise(s) en attente.")
        with self.assertRaises(ApiError) as refusal:
            retry_task(self.cfg, self.db, tid)
        self.assertEqual(refusal.exception.status, 400)
        self.assertEqual(dict(self.db.task(tid)), before)
        self.assertFalse(self.db.conn.in_transaction)
        self.assertEqual(self.db.task(tid)["status"], "blocked")
        self.db.set_task(tid, status="pending", attempts=0)
        self.assertEqual(run_task(self.cfg, self.db, fake, self.guard, self.db.task(tid)), "skipped")
        self.assertEqual(fake.calls, [])
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_operations")[0], 1)
        self.assertEqual(self.db.one("SELECT state FROM budget_operations")[0], "uncertain")
