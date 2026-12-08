"""R04 : plafonds locaux par tâche/mission/jour/mois, appels fictifs uniquement."""
import concurrent.futures
import threading
from unittest.mock import patch

from ai_studio.db import DB
from ai_studio.llm import BudgetExceeded, BudgetGuard
from ai_studio.runner import run_task
from ai_studio.tools import ToolContext
from ai_studio.tools.core import brave_search
from ai_studio.agents import ROLES
from test_core import Base, FakeLLM

MODEL = "claude-sonnet-5-5"


class BudgetLimitsTest(Base):
    def setUp(self):
        super().setUp()
        self.cfg.data["budget"].update(daily_usd=1.0, monthly_usd=2.0, per_task_usd=0.05)
        self.cfg.data["missions"]["max_usd_per_mission"] = 0.07
        self.msgs = [{"role": "user", "content": "x" * 3000}]

    def reserve(self, task, guard=None):
        return (guard or self.guard).reserve("data", task, MODEL, [], self.msgs, [], 6000)

    def held(self):
        return self.db.one("SELECT COALESCE(SUM(usd),0) FROM budget_reservations")[0]

    def test_task_remaining_reduces_output(self):
        tid = self.db.add_task("Fictif", "data")
        self.db.add_cost("data", tid, MODEL, 0, 0, 0, 0.03)
        rid, allowed = self.reserve(tid)
        self.assertLess(allowed, 6000)
        self.assertLessEqual(self.held() + 0.03, 0.05 + 1e-12)
        self.guard.release(rid)

    def test_task_refuses_before_model_when_minimum_does_not_fit(self):
        tid = self.db.add_task("Fictif", "data")
        self.db.add_cost("data", tid, MODEL, 0, 0, 0, 0.049)
        with self.assertRaisesRegex(BudgetExceeded, "par tâche"):
            self.reserve(tid)
        self.assertEqual(self.held(), 0)

    def test_mission_reservation_counts_sibling_tasks_and_fixed_calls(self):
        oid = self.db.add_objective("Fictif")
        a = self.db.add_task("A", "data", objective_id=oid)
        z = self.db.add_task("B", "data", objective_id=oid)
        self.db.add_cost("data", a, MODEL, 0, 0, 0, 0.02)
        rid = self.guard.reserve_fixed("data", a, "tts", 0.02)
        other = DB(self.cfg.db_path)
        try:
            guard = BudgetGuard(self.cfg, other)
            r2, allowed = self.reserve(z, guard)
            self.assertLess(allowed, 6000)
            self.assertLessEqual(self.held() + 0.02, 0.07 + 1e-12)
            with self.assertRaisesRegex(BudgetExceeded, "mission"):
                guard.reserve_fixed("data", z, "tts", 0.02)
            guard.release(r2)
        finally:
            other.conn.close()
            self.guard.release(rid)

    def test_order_mission_cap_applies_to_fixed_reservations(self):
        a = self.db.add_task("A", "data", order_ref=42)
        z = self.db.add_task("B", "data", order_ref=42)
        self.db.add_cost("data", a, MODEL, 0, 0, 0, 0.04)
        with self.assertRaisesRegex(BudgetExceeded, "mission"):
            self.guard.reserve_fixed("data", z, "tts", 0.031)

    def test_concurrent_mission_fixed_reservations_only_one_wins(self):
        oid = self.db.add_objective("Fictif")
        tasks = [self.db.add_task(str(i), "data", objective_id=oid) for i in range(2)]
        barrier = threading.Barrier(2, timeout=15)

        def worker(tid):
            db = DB(self.cfg.db_path)
            try:
                barrier.wait()
                try:
                    return BudgetGuard(self.cfg, db).reserve_fixed("data", tid, "tts", 0.04)
                except BudgetExceeded as exc:
                    self.assertIn("mission", str(exc))
                    return None
            finally:
                db.conn.close()

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            result = list(pool.map(worker, tasks))
        self.assertEqual(sum(r is not None for r in result), 1)
        self.assertAlmostEqual(self.held(), 0.04)

    def test_month_limit_and_day_limit_apply_to_fixed_and_model(self):
        self.cfg.data["budget"].update(monthly_usd=0.04, daily_usd=0.08)
        self.db.add_cost("test", None, MODEL, 0, 0, 0, 0.039)
        with self.assertRaisesRegex(BudgetExceeded, "mensuel"):
            self.reserve(None)
        with self.assertRaisesRegex(BudgetExceeded, "mensuel"):
            self.guard.reserve_fixed("pdg", None, "tts", 0.002)
        self.cfg.data["budget"].update(monthly_usd=0.2, daily_usd=0.04)
        with self.assertRaisesRegex(BudgetExceeded, "du jour"):
            self.reserve(None)
        with self.assertRaisesRegex(BudgetExceeded, "du jour"):
            self.guard.reserve_fixed("pdg", None, "tts", 0.002)

    def test_fixed_exact_boundary_and_fractional_microdollar(self):
        self.cfg.data["budget"]["daily_usd"] = 0.03
        a = self.guard.reserve_fixed("pdg", None, "tts", 0.01)
        b = self.guard.reserve_fixed("pdg", None, "tts", 0.02)
        self.assertAlmostEqual(self.held(), 0.03)
        with self.assertRaises(BudgetExceeded):
            self.guard.reserve_fixed("pdg", None, "tts", 0.0000001)
        self.guard.release(a)
        self.guard.release(b)

    def test_runner_blocks_only_mission_when_reservation_refused(self):
        oid = self.db.add_objective("Fictif")
        a = self.db.add_task("A", "data", objective_id=oid)
        z = self.db.add_task("B", "data", objective_id=oid)
        self.db.add_cost("data", a, MODEL, 0, 0, 0, 0.069999)
        llm = FakeLLM([])
        self.assertEqual(run_task(self.cfg, self.db, llm, self.guard, self.db.task(z)), "blocked")
        self.assertEqual(llm.calls, [])
        self.assertIn("mission", self.db.task(z)["result"].lower())

    def test_brave_refused_before_transport_and_success_settles(self):
        import os
        tid = self.db.add_task("Fictif", "data")
        ctx = ToolContext(self.cfg, self.db, "data", self.db.task(tid), list(ROLES))
        self.cfg.data["budget"]["daily_usd"] = 0.001
        with patch.dict(os.environ, {"BRAVE_API_KEY": "fictif"}), patch("ai_studio.tools.core.brave_request", return_value={}) as send:
            self.assertIn("Refusé", brave_search(ctx, "requête fictive"))
            send.assert_not_called()
            self.cfg.data["budget"]["daily_usd"] = 1.0
            self.assertEqual(brave_search(ctx, "requête fictive"), "Aucun résultat.")
            send.assert_called_once()
        self.assertAlmostEqual(self.db.task_cost(tid), 0.005)
        self.assertEqual(self.db.searches_today(), 1)
        self.assertEqual(self.held(), 0)
