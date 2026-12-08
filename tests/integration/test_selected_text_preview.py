"""Lecture du plan de tâche dans la vraie session propriétaire, sans transport."""
import os
import unittest
from unittest.mock import patch

from test_server import ServerBase


class SelectedTextPreviewTest(ServerBase):
    def test_owner_preview_is_read_only_and_uses_effective_role_cap(self):
        self.cfg.data["provider"] = "openai"
        tid = self.db.add_task("Note de travail", "atelier", "Texte autonome")
        before = dict(self.db.task(tid))
        with patch.dict(os.environ, {"OPENAI_API_KEY": "SECRET-FIXTURE-PREVIEW"}), \
             patch("ai_studio.provider_registry.create_llm", side_effect=AssertionError("transport interdit")), \
             patch("ai_studio.llm.BudgetGuard.reserve", side_effect=AssertionError("réservation interdite")):
            os.environ.pop("OPENAI_BASE_URL", None)
            self.assertEqual(self.req("GET", f"/api/tasks/{tid}", session=False)[0], 401)
            status, body, _ = self.req("GET", f"/api/tasks/{tid}")
            self.assertEqual(status, 200)
            plan = body["selected_text_preview"]
            self.assertTrue(plan["eligible"])
            self.assertTrue(plan["credential_present"])
            self.assertTrue(plan["configuration_ready"])
            self.assertTrue(plan["budget_not_exhausted"])
            self.assertEqual(plan["provider"], "openai")
            self.assertEqual(plan["task_cap_usd"], 0.40)
            self.assertGreater(plan["estimated_usd"], 0)
            self.assertFalse(plan["execution_enabled"])
            self.assertNotIn("SECRET-FIXTURE-PREVIEW", repr(body))
        self.assertEqual(dict(self.db.task(tid)), before)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_operations")[0], 0)

    def test_invalid_tariff_custom_endpoint_and_exhausted_budget(self):
        self.cfg.data["provider"] = "openai"
        tid = self.db.add_task("Note", "data")
        with patch.dict(os.environ, {"OPENAI_API_KEY": "fixture",
                                     "OPENAI_BASE_URL": "https://private.invalid/secret"}):
            plan = self.req("GET", f"/api/tasks/{tid}")[1]["selected_text_preview"]
            self.assertTrue(plan["custom_endpoint"])
            self.assertFalse(plan["configuration_ready"])
            self.assertNotIn("private.invalid", repr(plan))
            os.environ.pop("OPENAI_BASE_URL")
            self.cfg.data["budget"]["daily_usd"] = 0.000001
            self.db.add_cost("data", None, "fixture", 0, 0, 0, 0.01)
            plan = self.req("GET", f"/api/tasks/{tid}")[1]["selected_text_preview"]
            self.assertFalse(plan["budget_not_exhausted"])
            self.cfg.data["prices"].pop(plan["model"])
            plan = self.req("GET", f"/api/tasks/{tid}")[1]["selected_text_preview"]
            self.assertFalse(plan["configuration_ready"])
            self.assertNotIn("estimated_usd", plan)
            self.assertFalse(plan["execution_enabled"])

    def test_linked_and_old_tasks_not_eligible_no_execution_route(self):
        oid = self.db.add_objective("Objectif")
        linked = self.db.add_task("Liée", "data", objective_id=oid)
        attempted = self.db.add_task("Ancienne", "data")
        self.db.set_task(attempted, attempts=1)
        for tid in (linked, attempted):
            status, body, _ = self.req("GET", f"/api/tasks/{tid}")
            self.assertEqual(status, 200)
            self.assertEqual(body["selected_text_preview"], {"eligible": False, "execution_enabled": False})
        self.assertEqual(self.post(f"/api/tasks/{linked}/execute-text", {})[0], 404)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_operations")[0], 0)


if __name__ == "__main__":
    unittest.main()
