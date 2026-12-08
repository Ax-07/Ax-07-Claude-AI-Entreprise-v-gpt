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

    def test_foreign_settlement_does_not_change_live_reservation(self):
        rid = self.guard.reserve_fixed("pdg", None, "tts", .02)
        other = DB(self.cfg.db_path)
        try:
            foreign = BudgetGuard(self.cfg, other)
            with self.assertRaises(ValueError):
                foreign.settle_fixed(rid, "pdg", None, "tts", .01)
            foreign.mark_uncertain(rid)
            self.assertEqual(self.guard.unresolved()[0]["state"], "active")
        finally:
            other.conn.close()
        self.assertEqual(self.guard.settle_fixed(rid, "pdg", None, "tts", .01), .01)

    def test_openai_missing_usage_preserves_uncertain_reservation(self):
        from ai_studio.llm import OpenAIClient
        client = OpenAIClient(api_key="fictif", transport=lambda *a: {
            "choices": [{"finish_reason": "stop", "message": {"content": "Texte fictif"}}]})
        tid = self.db.add_task("Tâche fictive", "data")
        self.assertEqual(run_task(self.cfg, self.db, client, self.guard, self.db.task(tid)), "blocked")
        self.assertEqual(self.guard.unresolved()[0]["state"], "uncertain")
        self.assertEqual(self.db.spent("day"), 0)

    def test_live_or_orphan_task_reservation_blocks_new_paid_call(self):
        tid = self.db.add_task("Tâche fictive", "data")
        rid = self.guard.reserve_fixed("data", tid, "tts", .01)
        with self.assertRaises(LLMError):
            self.guard.reserve_fixed("data", tid, "other", .01)
        self.guard.mark_uncertain(rid)
        with self.assertRaises(LLMError):
            self.guard.reserve_fixed("data", tid, "other", .01)
        self.guard.reconcile(rid, 0)
        new = self.guard.reserve_fixed("data", tid, "other", .01)
        self.guard.release(new)

    def test_brave_concurrent_identical_calls_and_empty_cache(self):
        import os
        import threading
        import concurrent.futures
        from ai_studio.tools import ToolContext
        from ai_studio.tools.core import brave_search
        ready, finish = threading.Event(), threading.Event()
        calls = []
        def transport(params):
            calls.append(1)
            ready.set()
            if not finish.wait(20):
                raise TimeoutError("test")
            return {}
        def search():
            db = DB(self.cfg.db_path)
            try:
                ctx = ToolContext(self.cfg, db, "recherche", None, [])
                return brave_search(ctx, "requête fictive")
            finally:
                db.conn.close()
        with patch.dict(os.environ, {"BRAVE_API_KEY": "fictif"}), patch("ai_studio.tools.core.brave_request", side_effect=transport):
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                future = pool.submit(search)
                try:
                    self.assertTrue(ready.wait(15))
                    ctx = ToolContext(self.cfg, self.db, "recherche", None, [])
                    self.assertIn("Refusé", brave_search(ctx, "requête fictive"))
                finally:
                    finish.set()
                self.assertEqual(future.result(timeout=30), "Aucun résultat.")
            self.assertIn("sans coût", brave_search(ctx, "requête fictive"))
        self.assertEqual(len(calls), 1)
        self.assertEqual(self.db.searches_today(), 1)

    def test_search_quota_shared_by_native_and_brave(self):
        self.cfg.data["budget"]["web_searches_per_day"] = 2
        tools = [{"type": "web_search_20260209", "name": "web_search", "max_uses": 2}]
        rid, _ = self.guard.reserve("recherche", None, "claude-sonnet-5-5", "", [], tools, 1024)
        other = DB(self.cfg.db_path)
        try:
            guard = BudgetGuard(self.cfg, other)
            self.assertEqual(guard.searches_left(), 0)
            with self.assertRaisesRegex(BudgetExceeded, "Quota"):
                guard.reserve_fixed("recherche", None, "brave-search", .005)
            self.guard.settle(rid, "recherche", None, "claude-sonnet-5-5",
                              {"input_tokens": 10, "output_tokens": 10, "server_tool_use": {"web_search_requests": 1}})
            self.assertEqual(guard.searches_left(), 1)
            fixed = guard.reserve_fixed("recherche", None, "brave-search", .005)
            guard.settle_fixed(fixed, "recherche", None, "brave-search", .005, searches=1)
            self.assertEqual(guard.searches_left(), 0)
            self.assertEqual(self.db.searches_today(), 2)
        finally:
            other.conn.close()

    def test_concurrent_search_reservations_one_winner(self):
        import concurrent.futures
        import threading
        self.cfg.data["budget"]["web_searches_per_day"] = 1
        barrier = threading.Barrier(2, timeout=15)
        def worker(n):
            db = DB(self.cfg.db_path)
            guard = BudgetGuard(self.cfg, db)
            try:
                barrier.wait()
                try:
                    rid = guard.reserve_fixed("recherche", None, "brave-search", .005, operation_key=f"test:{n}")
                except BudgetExceeded:
                    return False
                guard.settle_fixed(rid, "recherche", None, "brave-search", .005, searches=1)
                return True
            finally:
                db.conn.close()
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(worker, range(2))), [False, True])
        self.assertEqual(self.db.searches_today(), 1)
        self.assertEqual(self.guard.searches_left(), 0)

    def test_uncertain_quota_persists_across_midnight_and_manual_settlement(self):
        from datetime import timedelta
        self.cfg.data["budget"]["web_searches_per_day"] = 1
        rid = self.guard.reserve_fixed("recherche", None, "brave-search", .005)
        self.guard.mark_uncertain(rid)
        tomorrow = now() + timedelta(days=1)
        with patch("ai_studio.db.now", return_value=tomorrow):
            self.assertEqual(self.guard.searches_left(), 0)
            self.guard.reconcile(rid, 0)  # absence de facture ne prouve pas absence de recherche
            self.guard.reconcile(rid, 0)
            self.assertEqual(self.db.searches_today(), 1)
            self.assertEqual(self.guard.searches_left(), 0)
            self.assertEqual(self.db.one("SELECT COUNT(*) FROM costs")[0], 1)

    def test_confirmed_refusal_releases_quota_and_invalid_native_limit_fails_closed(self):
        self.cfg.data["budget"]["web_searches_per_day"] = 1
        rid = self.guard.reserve_fixed("recherche", None, "brave-search", .005)
        self.assertEqual(self.guard.searches_left(), 0)
        self.guard.release(rid)
        self.assertEqual(self.guard.searches_left(), 1)
        with self.assertRaises(BudgetExceeded):
            self.guard.reserve("recherche", None, "claude-sonnet-5-5", "", [],
                               [{"type": "web_search_20260209"}], 1024)
        self.assertEqual(self.guard.searches_left(), 1)

    def test_legacy_reservation_is_adopted_on_reopen_without_data_loss(self):
        from datetime import timedelta
        rid = self.db.run("INSERT INTO budget_reservations(agent,model,usd,created_at) VALUES (?,?,?,?)",
                          ("pdg", "ancien-modele", .03, iso(now()-timedelta(days=10))))
        other = DB(self.cfg.db_path)
        try:
            guard = BudgetGuard(self.cfg, other)
            row = guard.unresolved()[0]
            self.assertEqual(row["reservation_id"], rid)
            self.assertEqual(row["state"], "uncertain")
            self.assertIsNone(row["reserved_searches"])
            self.assertEqual(guard.searches_left(), 0)
            with self.assertRaises(ValueError):
                guard.reconcile(rid, .01)
            guard.reconcile(rid, .01, searches=1)
            self.assertEqual(other.searches_today(), 1)
            self.assertEqual(other.spent("day"), .01)
        finally:
            other.conn.close()

    def test_orphan_chat_key_blocks_immediate_replay(self):
        rid, _ = self.guard.reserve("pdg", None, "claude-sonnet-5-5", "", [], [], 1024, operation_key="chat:1")
        other = DB(self.cfg.db_path)
        try:
            with self.assertRaises(BudgetExceeded):
                BudgetGuard(self.cfg, other).reserve("pdg", None, "claude-sonnet-5-5", "", [], [], 1024, operation_key="chat:1")
        finally:
            other.conn.close()
        self.guard.release(rid)

    def test_reported_quota_overrun_recorded_not_hidden(self):
        self.cfg.data["budget"]["web_searches_per_day"] = 1
        rid = self.guard.reserve_fixed("recherche", None, "brave-search", .005)
        self.guard.settle_fixed(rid, "recherche", None, "brave-search", .01, searches=2)
        self.assertEqual(self.db.searches_today(), 2)
        self.assertEqual(self.guard.searches_left(), 0)
        self.assertTrue(self.db.one("SELECT 1 FROM events WHERE message LIKE '%recherches supérieures%'"))
