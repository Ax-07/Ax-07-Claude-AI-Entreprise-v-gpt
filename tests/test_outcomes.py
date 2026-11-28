"""Terminée ≠ réussie (audit IA-02) : résultat réel de chaque tâche et taux de réussite vérifié (faux modèle)."""
import unittest

from ai_studio import audit, missions
from ai_studio.llm import BudgetExceeded
from ai_studio.runner import run_task
from ai_studio.server import agents
from test_core import Base, FakeLLM, tu


class OutcomeTest(Base):
    def run_one(self, script, agent="recherche", **task):
        tid = self.db.add_task("Étude", agent, "x", **task)
        run_task(self.cfg, self.db, FakeLLM(script), self.guard, self.db.task(tid))
        return self.db.task(tid)

    def test_explicit_completion_vs_text_answer(self):
        t = self.run_one([[tu("complete_task", {"result": "Étude livrée dans recherche/etude.md"})]])
        self.assertEqual((t["status"], t["outcome"]), ("done", "completed"))
        t = self.run_one([[{"type": "text", "text": "Voilà, c'est fait."}]])
        self.assertEqual((t["status"], t["outcome"]), ("done", "answered"))

    def test_step_limit_gives_partial_even_if_closed_afterwards(self):
        self.cfg.data["runtime"]["max_steps_per_task"] = 2
        self.cfg.data["budget"]["per_task_usd"] = 5; self.cfg.data["budget"]["daily_usd"] = 5; self.cfg.data["budget"]["monthly_usd"] = 50
        t = self.run_one([[tu("recall", {"query": "a"})], [tu("recall", {"query": "b"})],
                          [tu("complete_task", {"result": "Ce que j'ai pu faire."})]])
        self.assertEqual((t["status"], t["outcome"]), ("done", "partial"))
        self.assertIn("Résultat partiel", t["result"])

    def test_task_budget_stop_is_partial(self):
        self.cfg.data["budget"]["per_task_usd"] = 0.0001
        t = self.run_one([[tu("recall", {"query": "a"})], [tu("recall", {"query": "b"})]])
        self.assertEqual((t["status"], t["outcome"]), ("done", "partial"))

    def test_owner_check_marks_tasks_verified_or_rejected(self):
        oid = self.db.add_objective("Mission A")
        a = self.db.add_task("Étape", "recherche", "x", objective_id=oid)
        self.db.set_task(a, status="done", outcome="completed")
        missions.verify(self.cfg, self.db, "objectif", oid, "ok")
        self.assertEqual(self.db.task(a)["outcome"], "verified")
        oid2 = self.db.add_objective("Mission B")
        b = self.db.add_task("Étape", "recherche", "x", objective_id=oid2)
        self.db.set_task(b, status="done", outcome="answered")
        missions.verify(self.cfg, self.db, "objectif", oid2, "issue", "Le livrable ne répond pas à la demande.")
        self.assertEqual(self.db.task(b)["outcome"], "rejected")

    def test_success_rate_counts_verified_results_only(self):
        for outcome in ("verified", "verified", "rejected", "completed", "partial"):
            tid = self.db.add_task("t", "ventes")
            self.db.set_task(tid, status="done", outcome=outcome)
        tid = self.db.add_task("t", "ventes"); self.db.set_task(tid, status="failed")
        v = next(a for a in agents(self.cfg, self.db) if a["name"] == "ventes")
        self.assertEqual(v["completion_rate"], 83)                 # 5 terminées sur 6 : l'ancien « taux de réussite »
        self.assertEqual(v["success_rate"], 50)                    # 2 vérifiées / (2 + 1 renvoyée + 1 échec)
        self.assertEqual((v["verified"], v["rejected"], v["partial"]), (2, 1, 1))

    def test_hr_dossier_separates_finished_and_verified(self):
        for outcome in ("partial", "partial", "verified", "rejected"):
            tid = self.db.add_task("t", "atelier")
            self.db.set_task(tid, status="done", outcome=outcome)
        d = audit.dossier(self.cfg, self.db)
        a = next(x for x in d["agents"] if x["agent"] == "atelier")
        self.assertEqual((a["partial"], a["verified"], a["tasks_rejected"], a["verified_pct"]), (2, 1, 1, 50.0))
        sig = " ; ".join(audit.signals(a))
        self.assertIn("résultat partiel", sig); self.assertIn("renvoyée par le propriétaire", sig)
        self.assertIn("Vérifiées (renvoyées)", audit.to_markdown(d))

    def test_project_manager_sees_partial_steps(self):
        oid = self.db.add_objective("Mission C")
        tid = self.db.add_task("Rapport", "atelier", "x", objective_id=oid)
        self.db.set_task(tid, status="done", outcome="partial", result="La moitié du rapport.")
        self.assertIn("[done, RÉSULTAT PARTIEL] atelier : Rapport", missions.dossier(self.db, "objectif", oid))


if __name__ == "__main__":
    unittest.main()
