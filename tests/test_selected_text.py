"""Port interne borné : vrais stores, claim natif, modèle scripté, zéro réseau."""
from unittest.mock import patch

from test_core import Base, FakeLLM, tu
from ai_studio.db import DB
from ai_studio.llm import LLMError
from ai_studio.orchestrator import Studio


class SelectedTextTest(Base):
    def test_selected_text_persists_without_general_cycle(self):
        other = self.db.add_task("Autre tâche", "data", priority=1)
        tid = self.db.add_task("Rédiger une note", "recherche", "Texte synthétique uniquement")
        self.db.remember("proprietaire", "note", "MEMOIRE-PRIVEE-FIXTURE")
        llm = FakeLLM([[{"type": "text", "text": "Résultat de la note."}]])
        with patch.object(Studio, "_cycle_locked", side_effect=AssertionError("cycle interdit")), \
             patch("ai_studio.runner._tools_for", side_effect=AssertionError("outils interdits")):
            studio = Studio(self.cfg, self.db, llm)
            self.assertEqual(studio.run_selected_text(tid), "done")
            self.assertEqual(studio.run_selected_text(tid), "skipped")
        self.assertEqual(len(llm.calls), 1)
        self.assertEqual(llm.calls[0]["tools"], [])
        self.assertNotIn("MEMOIRE-PRIVEE-FIXTURE", repr(llm.calls))
        self.assertEqual(self.db.task(other)["status"], "pending")
        reopened = DB(self.cfg.db_path)
        try:
            row = reopened.task(tid)
            self.assertEqual(row["result"], "Résultat de la note.")
            self.assertEqual(row["outcome"], "answered")
            self.assertEqual(row["attempts"], 1)
            self.assertGreater(reopened.task_cost(tid), 0)
        finally:
            reopened.conn.close()

    def test_unexpected_tools_are_never_dispatched(self):
        tid = self.db.add_task("Rédiger", "ventes")
        llm = FakeLLM([[{"type": "text", "text": "Brouillon"}, 
                        tu("send_email", {"to": "personne@example.invalid", "subject": "x", "body": "x"})]])
        with patch("ai_studio.runner.run_tool", side_effect=AssertionError("dispatch interdit")), \
             patch("ai_studio.legal.queue_reviews", side_effect=AssertionError("revue interdite")):
            self.assertEqual(Studio(self.cfg, self.db, llm).run_selected_text(tid), "done")
        self.assertEqual(len(llm.calls), 1)
        self.assertEqual(self.db.task(tid)["outcome"], "partial")
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM approvals")[0], 0)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM tasks")[0], 1)

    def test_refuses_linked_or_previously_attempted_tasks(self):
        oid = self.db.add_objective("Mission liée")
        linked = self.db.add_task("Liée", "data", objective_id=oid)
        attempted = self.db.add_task("Déjà tentée", "data")
        self.db.set_task(attempted, attempts=1)
        delegated = self.db.add_task("Déléguée", "data", created_by="pdg")
        llm = FakeLLM([])
        studio = Studio(self.cfg, self.db, llm)
        for tid in (linked, attempted, delegated, 999999):
            self.assertEqual(studio.run_selected_text(tid), "skipped")
        self.assertEqual(llm.calls, [])
        self.assertEqual(self.db.task(linked)["status"], "pending")
        self.assertEqual(self.db.task(attempted)["attempts"], 1)

    def test_uncertain_transport_blocks_without_replay(self):
        tid = self.db.add_task("Note", "data")
        llm = FakeLLM([])
        with patch.object(llm, "complete", side_effect=LLMError("fixture", uncertain=True)) as complete:
            studio = Studio(self.cfg, self.db, llm)
            self.assertEqual(studio.run_selected_text(tid), "blocked")
            self.assertEqual(studio.run_selected_text(tid), "skipped")
            self.assertEqual(complete.call_count, 1)
        self.assertEqual(self.db.task(tid)["status"], "blocked")
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_operations WHERE state='uncertain'")[0], 1)
