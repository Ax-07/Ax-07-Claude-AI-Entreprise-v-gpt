"""Autorisation de transport sélectionné : HTTP natif, modèle scripté, zéro réseau."""
import os
from unittest.mock import patch

from test_core import FakeLLM
from test_server import ServerBase


class SelectedTextConsentTest(ServerBase):
    def setUp(self):
        super().setUp()
        self.cfg.data["provider"] = "anthropic"
        os.environ["ANTHROPIC_API_KEY"] = "fixture-only"
        self.tid = self.db.add_task("Note autonome", "data", "Texte synthétique")
        self.path = f"/api/tasks/{self.tid}/execute-text"
        self.headers = {"X-AI-Studio": "1", "Origin": f"http://127.0.0.1:{self.port}"}

    def prepare(self):
        self.cfg.data["runtime"]["selected_text_enabled"] = True
        preview = self.req("GET", f"/api/tasks/{self.tid}")[1]["selected_text_preview"]
        return {"confirm": True, "digest": preview["confirmation_digest"], "max_micros": 50000}

    def test_default_closed_and_session_origin_required(self):
        with patch("ai_studio.llm.make_llm", side_effect=AssertionError("transport interdit")):
            self.assertEqual(self.req("POST", self.path, {}, self.headers)[0], 404)
            body = self.prepare()
            self.assertEqual(self.req("POST", self.path, body, self.headers, session=False)[0], 401)
            self.assertEqual(self.post(self.path, body)[0], 403)
            self.assertEqual(self.req("POST", self.path, {**body, "confirm": False}, self.headers)[0], 400)
        self.assertEqual(self.db.task(self.tid)["status"], "pending")

    def test_confirmed_task_persists_and_no_replay(self):
        body = self.prepare()
        other = self.db.add_task("Autre", "data")
        fake = FakeLLM([[{"type": "text", "text": "Résultat exact"}]])
        with patch("ai_studio.llm.make_llm", return_value=fake), patch(
                "ai_studio.orchestrator.Studio._cycle_locked", side_effect=AssertionError("cycle interdit")):
            status, result, _ = self.req("POST", self.path, body, self.headers)
            self.assertEqual(status, 200)
            self.assertEqual(result["task"]["result"], "Résultat exact")
            self.assertEqual(self.req("POST", self.path, body, self.headers)[0], 409)
        self.assertEqual(len(fake.calls), 1)
        self.assertEqual(fake.calls[0]["tools"], [])
        self.assertEqual(self.db.task(other)["status"], "pending")
        self.assertLessEqual(self.db.one("SELECT reserved_usd FROM budget_operations")[0], 0.05)

    def test_stale_content_or_tariff_refuses_before_claim(self):
        body = self.prepare()
        with patch("ai_studio.llm.make_llm", side_effect=AssertionError("transport interdit")):
            self.db.set_task(self.tid, description="Autre texte")
            self.assertEqual(self.req("POST", self.path, body, self.headers)[0], 409)
            body = self.prepare()
            model = self.req("GET", f"/api/tasks/{self.tid}")[1]["selected_text_preview"]["model"]
            self.cfg.data["prices"][model]["output"] *= 2
            self.assertEqual(self.req("POST", self.path, body, self.headers)[0], 409)
        self.assertEqual(self.db.task(self.tid)["attempts"], 0)

    def test_owner_limit_refuses_before_transport_and_blocks(self):
        body = self.prepare()
        fake = FakeLLM([])
        with patch("ai_studio.llm.make_llm", return_value=fake):
            status, result, _ = self.req("POST", self.path, {**body, "max_micros": 1}, self.headers)
        self.assertEqual(status, 200)
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(fake.calls, [])
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_operations")[0], 0)

    def test_config_snapshot_pins_provider_and_prices(self):
        body = self.prepare()
        preview = self.req("GET", f"/api/tasks/{self.tid}")[1]["selected_text_preview"]
        expected = preview["model"]
        fake = FakeLLM([[{"type": "text", "text": "Résultat figé"}]])

        def factory(snapshot):
            self.assertIsNot(snapshot, self.cfg)
            self.assertEqual(snapshot["provider"], "anthropic")
            self.cfg.data["provider"] = "openai"
            self.cfg.data["prices"][expected]["output"] *= 10000
            return fake

        with patch("ai_studio.llm.make_llm", side_effect=factory):
            status, result, _ = self.req("POST", self.path, body, self.headers)
        self.assertEqual(status, 200)
        self.assertEqual(result["task"]["result"], "Résultat figé")
        self.assertEqual(fake.calls[0]["model"], expected)
        self.assertLessEqual(self.db.one("SELECT reserved_usd FROM budget_operations")[0], 0.05)

    def test_content_changed_at_claim_blocks_without_transport(self):
        from ai_studio.db import DB
        body = self.prepare()
        native = DB.claim_task
        fake = FakeLLM([])

        def changed(db, task_id, attempts):
            db.set_task(task_id, description="Consigne modifiée dans la course")
            return native(db, task_id, attempts)

        with patch("ai_studio.llm.make_llm", return_value=fake), patch.object(DB, "claim_task", changed):
            status, result, _ = self.req("POST", self.path, body, self.headers)
        self.assertEqual(status, 200)
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(fake.calls, [])
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_operations")[0], 0)

    def test_scheduler_conflict_refuses_before_claim(self):
        from ai_studio.process_lock import scheduler_gate
        body = self.prepare()
        fake = FakeLLM([])
        with scheduler_gate(self.cfg.db_path), patch("ai_studio.llm.make_llm", return_value=fake):
            self.assertEqual(self.req("POST", self.path, body, self.headers)[0], 409)
        self.assertEqual(fake.calls, [])
        self.assertEqual(self.db.task(self.tid)["attempts"], 0)

    def test_reservation_survives_requeue_and_refuses_replay(self):
        body = self.prepare()
        fake = FakeLLM([[{"type": "text", "text": "Résultat"}]])
        with patch("ai_studio.llm.make_llm", return_value=fake):
            self.assertEqual(self.req("POST", self.path, body, self.headers)[0], 200)
            # Simule une ancienne remise en attente de la ligne, pas du registre.
            self.db.set_task(self.tid, status="pending", attempts=0)
            plan = self.req("GET", f"/api/tasks/{self.tid}")[1]["selected_text_preview"]
            self.assertFalse(plan["execution_enabled"])
            self.assertEqual(self.req("POST", self.path, body, self.headers)[0], 409)
        self.assertEqual(len(fake.calls), 1)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_operations")[0], 1)
        self.assertEqual(self.db.one("SELECT operation_key FROM budget_operations")[0],
                         f"selected-text:v1:{self.tid}")
