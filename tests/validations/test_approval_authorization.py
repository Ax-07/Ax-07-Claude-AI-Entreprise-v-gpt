"""R07 : autorisation humaine structurelle, uniquement transports fictifs."""
import concurrent.futures
import json
import threading
from datetime import timedelta
from unittest.mock import patch

from ai_studio import approvals, legal
from ai_studio.agents import ROLES
from ai_studio.db import DB, iso, now
from ai_studio.tools import REGISTRY, SENSITIVE_PROPOSALS, ToolContext, allowed_tools, run_tool
from ai_studio.tools.business import send_email as propose_email
from test_core import Base
from legal_fixtures import review_ok


class ApprovalAuthorizationTest(Base):
    def ctx(self, agent, allowed=None, owner=None):
        tid = self.db.add_task("Tâche fictive", owner or agent)
        return ToolContext(self.cfg, self.db, agent, self.db.task(tid), list(ROLES), allowed=allowed)

    def email(self):
        payload = {"to": "test@example.invalid", "subject": "Test", "body": "Fictif"}
        return self.db.add_approval("ventes", None, "send_email", payload, "Test"), payload

    def stripe(self):
        payload = {"amount_eur": 10, "product_name": "Test"}
        return self.db.add_approval("ventes", None, "stripe_payment_link", payload, "Test"), payload

    def test_context_cannot_grant_role_permissions_or_forge_task_identity(self):
        with patch.object(REGISTRY["send_email"], "func") as spy:
            for ctx in (self.ctx("recherche", frozenset({"send_email"})),
                        self.ctx("ventes", frozenset({"send_email"}), owner="recherche"),
                        ToolContext(self.cfg, self.db, "intrus", None, [], allowed=frozenset({"send_email"}))):
                self.assertNotIn("send_email", allowed_tools(ctx))
                self.assertIn("Refusé", run_tool("draft_email", ctx, {}))
            spy.assert_not_called()
        self.assertIn("Refusé", propose_email(self.ctx("recherche"), "test@example.invalid", "Test"))
        self.assertEqual(self.db.pending_approvals(), [])

    def test_sensitive_classification_refuses_inconsistent_registry(self):
        self.assertEqual({name for name, tool in REGISTRY.items() if tool.sensitive}, set(SENSITIVE_PROPOSALS))
        with patch.object(REGISTRY["list_files"], "sensitive", True), patch.object(REGISTRY["list_files"], "func") as spy:
            self.assertIn("Refusé", run_tool("list_files", self.ctx("recherche"), {}))
            spy.assert_not_called()

    def test_pending_rejected_and_fabricated_processing_cannot_execute(self):
        aid, payload = self.email()
        with patch.dict(approvals.EXECUTORS, {"send_email": lambda *args: self.fail("transport interdit")}):
            for state in ("pending", "rejected", "processing"):
                self.db.set_approval(aid, status=state)
                with self.assertRaises(approvals.AuthorizationDenied):
                    approvals.execute(self.cfg, self.db, aid, "send_email", payload)
                self.assertEqual(self.db.approval(aid)["status"], state)

    def test_unknown_action_and_non_boolean_decision_refused(self):
        aid = self.db.add_approval("ventes", None, "action_inconnue", {}, "Test")
        with self.assertRaises(approvals.AuthorizationDenied):
            approvals.decide(self.cfg, self.db, aid, True)
        with self.assertRaises(ValueError):
            approvals.decide(self.cfg, self.db, aid, "true")
        self.assertEqual(self.db.approval(aid)["status"], "pending")
        self.assertIn("REFUSÉ", approvals.decide(self.cfg, self.db, aid, False))

    def test_owner_edits_bound_to_receipt_and_replay_refused(self):
        aid, payload = self.email()
        seen = []
        def transport(cfg, run):
            row = self.db.approval(aid)
            self.assertTrue(row["owner_authorization"])
            self.assertTrue(approvals._authorized(row, json.loads(row["payload"])))
            seen.append(run)
            return "Envoyé fictif"
        with patch.object(approvals, "missing_setup", return_value=""), patch.dict(approvals.EXECUTORS, {"send_email": transport}):
            version = approvals.decision_version(self.db.approval(aid))
            with self.assertRaises(approvals.NotReady):
                approvals.decide(self.cfg, self.db, aid, True, expected_version="0" * 64)
            self.assertEqual(seen, [])
            self.assertIn("exécuté", approvals.decide(self.cfg, self.db, aid, True,
                edits={"subject": "Validé par propriétaire"}, expected_version=version))
            row = self.db.approval(aid)
            self.assertEqual(seen[0]["subject"], "Validé par propriétaire")
            self.assertEqual(seen[0]["message_id"], json.loads(row["payload"])["message_id"])
            with self.assertRaises(approvals.AuthorizationDenied):
                approvals.execute(self.cfg, self.db, aid, "send_email", json.loads(row["payload"]))
            self.assertIn("Déjà", approvals.decide(self.cfg, self.db, aid, True))
        self.assertEqual(len(seen), 1)

    def test_tampered_payload_and_action_cannot_retry(self):
        aid, payload = self.stripe()
        review_ok(self.cfg, self.db, aid)
        calls = []
        def transport(cfg, run):
            calls.append(run)
            raise approvals.Uncertain("Test")
        with patch.object(approvals, "missing_setup", return_value=""), patch.dict(approvals.EXECUTORS, {"stripe_payment_link": transport}):
            self.assertIn("INCERTAINE", approvals.decide(self.cfg, self.db, aid, True))
            tampered = dict(payload, amount_eur=1000)
            with self.assertRaises(approvals.AuthorizationDenied):
                approvals.execute(self.cfg, self.db, aid, "stripe_payment_link", tampered)
            with self.assertRaises(approvals.AuthorizationDenied):
                approvals.execute(self.cfg, self.db, aid, "publish_page", payload)
            self.db.set_approval(aid, payload=json.dumps(tampered))
            self.assertEqual(approvals.reconcile(self.cfg, self.db)["waiting"], 1)
            self.assertEqual(self.db.approval(aid)["status"], "uncertain")
            with self.assertRaises(approvals.AuthorizationDenied):
                approvals.resolve_uncertain(self.cfg, self.db, aid, True)
        self.assertEqual(len(calls), 1)

    def test_legacy_uncertain_without_receipt_never_replayed(self):
        aid, _ = self.stripe()
        self.db.set_approval(aid, status="uncertain", exec_key="legacy")
        with patch.object(approvals, "missing_setup", return_value=""), patch.dict(approvals.EXECUTORS,
                {"stripe_payment_link": lambda *args: self.fail("rejeu non autorisé")}):
            self.assertEqual(approvals.reconcile(self.cfg, self.db)["waiting"], 1)
        self.assertEqual(self.db.approval(aid)["status"], "uncertain")

    def test_owner_resolution_revokes_old_receipt(self):
        aid, _ = self.email()
        def fail(*args):
            raise approvals.Uncertain("Test")
        with patch.object(approvals, "missing_setup", return_value=""), patch.dict(approvals.EXECUTORS, {"send_email": fail}):
            approvals.decide(self.cfg, self.db, aid, True)
        old = self.db.approval(aid)
        self.assertTrue(old["owner_authorization"])
        version = approvals.decision_version(old)
        with self.assertRaises(approvals.NotReady):
            approvals.resolve_uncertain(self.cfg, self.db, aid, False, expected_version="0" * 64)
        self.assertEqual(self.db.approval(aid)["status"], "uncertain")
        self.assertIn("Remise", approvals.resolve_uncertain(self.cfg, self.db, aid, False, expected_version=version))
        row = self.db.approval(aid)
        self.assertIsNone(row["owner_authorization"])
        self.assertIsNone(row["exec_key"])
        with self.assertRaises(approvals.AuthorizationDenied):
            approvals.execute(self.cfg, self.db, aid, "send_email", json.loads(old["payload"]))

    def test_concurrent_owner_decision_and_review_cannot_reopen_live_execution(self):
        aid, _ = self.email()
        ready, finish = threading.Event(), threading.Event()
        calls = []
        stale = self.db.approval(aid)
        def transport(cfg, run):
            calls.append(run)
            ready.set()
            if not finish.wait(20):
                raise RuntimeError("Timeout fictif")
            return "Envoyé fictif"
        def worker():
            db = DB(self.cfg.db_path)
            try:
                return approvals.decide(self.cfg, db, aid, True)
            finally:
                db.conn.close()
        with patch.object(approvals, "missing_setup", return_value=""), patch.dict(approvals.EXECUTORS, {"send_email": transport}):
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                future = pool.submit(worker)
                try:
                    self.assertTrue(ready.wait(15))
                    with self.assertRaises(approvals.NotReady):
                        approvals.decide(self.cfg, self.db, aid, True)
                    # Même avec une date artificiellement ancienne, le transport actif est protégé.
                    self.db.set_approval(aid, started_at=iso(now() - timedelta(hours=1)))
                    self.assertEqual(approvals.reconcile(self.cfg, self.db)["stuck"], 0)
                    self.assertIn("Refusé", legal.apply_verdict(self.cfg, self.db, stale, "ok", "Test"))
                    self.assertEqual(self.db.approval(aid)["status"], "processing")
                finally:
                    finish.set()
                self.assertIn("exécuté", future.result(timeout=30))
            self.assertIn("Refusé", legal.apply_verdict(self.cfg, self.db, stale, "ok", "Test"))
        self.assertEqual(len(calls), 1)
        self.assertEqual(self.db.approval(aid)["status"], "executed")
