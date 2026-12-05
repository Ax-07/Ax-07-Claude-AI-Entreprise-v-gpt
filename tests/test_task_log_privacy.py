"""Les événements techniques ne dupliquent pas les contenus des tâches."""
from test_core import Base, FakeLLM, tu
from ai_studio.runner import run_task
from ai_studio.tools import ToolContext
from ai_studio.tools.core import create_objective
from ai_studio.agents import ROLES


class TaskLogPrivacyTest(Base):
    def test_task_title_stays_in_task_not_events(self):
        title = "Titre commercial fictif très confidentiel"
        tid = self.db.add_task(title, "recherche", "Test sans réseau")
        llm = FakeLLM([[tu("complete_task", {"result": "Résultat fictif"})]])
        self.assertEqual(run_task(self.cfg, self.db, llm, self.guard, self.db.task(tid)), "done")
        self.assertEqual(self.db.task(tid)["title"], title)
        messages = [r["message"] for r in self.db.q("SELECT message FROM events WHERE task_id=?", (tid,))]
        self.assertTrue(any("Début" in m for m in messages))
        self.assertTrue(any("Terminé" in m for m in messages))
        self.assertNotIn(title, "\n".join(messages))

    def test_objective_text_stays_in_objective_not_events(self):
        confidential = "Objectif fictif confidentiel à ne pas dupliquer"
        ctx = ToolContext(self.cfg, self.db, "pdg", self.db.task(self.db.add_task("Test", "pdg")), list(ROLES))
        result = create_objective(ctx, confidential)
        self.assertIn("enregistré", result)
        self.assertTrue(self.db.one("SELECT 1 FROM objectives WHERE text=?", (confidential,)))
        event = self.db.one("SELECT message FROM events WHERE kind='objective' ORDER BY id DESC LIMIT 1")[0]
        self.assertIn("Nouvel objectif #", event)
        self.assertNotIn(confidential, event)
