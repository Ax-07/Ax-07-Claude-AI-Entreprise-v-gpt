"""R05 : dépenses incertaines, idempotence et absence de rejeu, fournisseurs fictifs."""
import io
import subprocess
import sys
import urllib.error
from unittest.mock import patch

from ai_studio.db import DB, iso, now
from ai_studio.llm import BudgetGuard, BudgetExceeded, LLMError, AnthropicClient
from ai_studio.process_lock import MaintenanceBusy
from ai_studio.runner import run_task
from test_core import Base


class ReconciliationTest(Base):
    def test_active_reservation_never_expires(self):
        rid = self.guard.reserve_fixed("pdg", None, "tts", .45)
        self.db.run("UPDATE budget_reservations SET created_at=? WHERE id=?", (iso(now().replace(year=now().year-1)), rid))
        other = DB(self.cfg.db_path)
        try:
            with self.assertRaises(BudgetExceeded):
                BudgetGuard(self.cfg, other).reserve_fixed("pdg", None, "tts", .10)
            with self.assertRaises(MaintenanceBusy):
                BudgetGuard(self.cfg, other).reconcile(rid, 0)
        finally:
            other.conn.close()
        self.guard.release(rid)

    def test_uncertain_keeps_reservation_and_requires_explicit_reconciliation(self):
        rid = self.guard.reserve_fixed("pdg", None, "tts", .45)
        self.guard.mark_uncertain(rid)
        self.assertEqual(self.guard.unresolved()[0]["state"], "uncertain")
        with self.assertRaises(ValueError):
            self.guard.release(rid)
        with self.assertRaises(BudgetExceeded):
            self.guard.reserve_fixed("pdg", None, "other", .10)
        self.assertEqual(self.guard.reconcile(rid, ".03"), .03)
        self.assertEqual(self.guard.reconcile(rid, ".03"), .03)
        self.assertEqual(self.db.spent("day"), .03)
        self.assertEqual(self.guard.unresolved(), [])

    def test_settlement_idempotent_across_connections_and_conflict_refused(self):
        rid = self.guard.reserve_fixed("pdg", None, "tts", .03)
        self.assertEqual(self.guard.settle_fixed(rid, "pdg", None, "tts", .02), .02)
        other = DB(self.cfg.db_path)
        try:
            guard = BudgetGuard(self.cfg, other)
            self.assertEqual(guard.settle_fixed(rid, "pdg", None, "tts", .02), .02)
            with self.assertRaises(ValueError):
                guard.settle_fixed(rid, "pdg", None, "tts", .021)
            with self.assertRaises(ValueError):
                guard.settle_fixed(rid, "pdg", None, "other", .02)
        finally:
            other.conn.close()
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM costs")[0], 1)

    def test_failure_after_cost_insert_rolls_back_both_and_can_reconcile(self):
        rid = self.guard.reserve_fixed("pdg", None, "tts", .02)
        original = self.db.add_cost
        def fail(*args, **kwargs):
            original(*args, **kwargs)
            raise RuntimeError("panne fictive")
        with patch.object(self.db, "add_cost", side_effect=fail):
            with self.assertRaises(RuntimeError):
                self.guard.settle_fixed(rid, "pdg", None, "tts", .01)
        self.assertEqual(self.db.spent("day"), 0)
        self.assertEqual(self.guard.unresolved()[0]["state"], "uncertain")
        self.guard.reconcile(rid, .01)
        self.assertEqual(self.db.spent("day"), .01)

    def test_cost_over_reservation_is_recorded_and_alerted(self):
        rid = self.guard.reserve_fixed("pdg", None, "tts", .01)
        self.guard.settle_fixed(rid, "pdg", None, "tts", .03)
        self.assertEqual(self.db.spent("day"), .03)
        self.assertIn("supérieur", self.db.one("SELECT message FROM events WHERE kind='budget'")[0])

    def test_uncertain_transport_once_and_blocks_task(self):
        calls = []
        def transport(*args):
            calls.append(1)
            raise TimeoutError("délai fictif")
        tid = self.db.add_task("Tâche fictive", "data")
        model = AnthropicClient(api_key="fictif", transport=transport)
        self.assertEqual(run_task(self.cfg, self.db, model, self.guard, self.db.task(tid)), "blocked")
        self.assertEqual(len(calls), 1)
        self.assertEqual(self.guard.unresolved()[0]["state"], "uncertain")
        self.assertEqual(self.db.spent("day"), 0)

    def test_server_error_no_replay_explicit_refusal_classified(self):
        for status, uncertain in [(503, True), (429, False), (400, False)]:
            calls = []
            def transport(*args):
                calls.append(1)
                raise urllib.error.HTTPError("https://example.invalid", status, "", {}, io.BytesIO(b"fiction"))
            with self.assertRaises(LLMError) as exc:
                AnthropicClient(api_key="fictif", transport=transport).complete("test", "", [])
            self.assertEqual(exc.exception.uncertain, uncertain)
            self.assertEqual(len(calls), 1)

    def test_same_operation_cannot_reserve_twice(self):
        rid = self.guard.reserve_fixed("pdg", None, "tts", .01, operation_key="fictif")
        with self.assertRaises(BudgetExceeded):
            self.guard.reserve_fixed("pdg", None, "tts", .01, operation_key="fictif")
        self.guard.mark_uncertain(rid)
        with self.assertRaises(LLMError):
            self.guard.reserve_fixed("pdg", None, "tts", .01, operation_key="fictif")
        self.guard.reconcile(rid, 0)
        self.assertEqual(self.guard.reconcile(rid, 0), 0)
        new = self.guard.reserve_fixed("pdg", None, "tts", .01, operation_key="fictif")
        self.guard.release(new)

    def test_real_process_exit_preserves_reservation_until_owner_review(self):
        script = ("import os,sys\nfrom pathlib import Path\nfrom ai_studio.config import load_config\n"
                  "from ai_studio.db import DB\nfrom ai_studio.llm import BudgetGuard\n"
                  "cfg=load_config(Path(sys.argv[1])); db=DB(cfg.db_path)\n"
                  "g=BudgetGuard(cfg,db); g.reserve_fixed('pdg',None,'tts',.45)\nos._exit(73)\n")
        child = subprocess.run([sys.executable, "-c", script, str(self.dir)], capture_output=True, text=True, timeout=45)
        self.assertEqual(child.returncode, 73, child.stderr)
        row = self.guard.unresolved()[0]
        self.assertEqual(row["state"], "active")
        with self.assertRaises(BudgetExceeded):
            self.guard.reserve_fixed("pdg", None, "other", .10)
        self.guard.reconcile(row["reservation_id"], 0)
        self.assertEqual(self.guard.unresolved(), [])

    def test_missing_usage_is_not_booked_as_zero(self):
        rid, _ = self.guard.reserve("pdg", None, "claude-sonnet-5-5", "", [], [], 1024)
        with self.assertRaises(LLMError):
            self.guard.settle(rid, "pdg", None, "claude-sonnet-5-5", {})
        self.assertEqual(self.guard.unresolved()[0]["state"], "uncertain")
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM costs")[0], 0)
