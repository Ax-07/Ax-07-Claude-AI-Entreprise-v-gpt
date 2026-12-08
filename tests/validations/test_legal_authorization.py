"""R07 : relecture liée à la tâche et au contenu ; tous les effets externes simulés."""
import json
from datetime import timedelta
from unittest.mock import patch

from ai_studio import approvals, legal, notify
from ai_studio.agents import ROLES
from ai_studio.db import iso, now
from ai_studio.tools import ToolContext, run_tool
from ai_studio.tools.commerce import legal_review as direct_review
from legal_fixtures import read_all, review_ok
from test_core import Base


class LegalAuthorizationTest(Base):
    def stripe(self, agent="ventes", amount=10):
        return self.db.add_approval(agent, None, "stripe_payment_link",
                                    {"product_name": "Fictif", "amount_eur": amount}, "Test")

    def verdict(self, aid, tid, verdict="ok"):
        task = self.db.task(tid)
        ctx = ToolContext(self.cfg, self.db, task["agent"], task, list(ROLES))
        read_all(ctx, aid)  # une tâche étrangère/obsolète doit également échouer à lire
        return run_tool("legal_review", ctx, {"approval_id": aid, "verdict": verdict, "notes": "Avis fictif."})

    def test_prequeue_owner_override_and_notification_cannot_bypass_review(self):
        aid = self.stripe()
        with patch.object(notify, "send") as toast:
            self.assertEqual(notify.check(self.cfg, self.db, {}), [])
            toast.assert_not_called()
        from ai_studio.server import approvals as listing
        self.assertTrue(listing(self.cfg, self.db)[0]["in_review"])
        # Ancienne demande déjà notifiée ou marquée sans relecture : reprise en charge.
        self.db.set_approval(aid, notified=1, review_task=0)
        with patch.object(approvals, "missing_setup", return_value=""), patch.dict(approvals.EXECUTORS, {"stripe_payment_link": lambda *a: self.fail("transport interdit")}):
            with self.assertRaises(approvals.LegalBlocked):
                approvals.decide(self.cfg, self.db, aid, True, override_legal=True)
        a = self.db.approval(aid)
        self.assertEqual((a["status"], a["notified"]), ("review", 0))
        self.assertIsNone(a["owner_authorization"])
        self.assertFalse(legal.ready_for_owner(self.cfg, a))
        self.assertEqual(legal.queue_reviews(self.cfg, self.db), [])

    def test_owner_can_refuse_during_review_but_cannot_approve(self):
        from ai_studio.server import approvals as listing, decide_approval, ApiError
        aid = self.stripe()
        legal.queue_reviews(self.cfg, self.db)
        a = self.db.approval(aid)
        self.assertTrue(listing(self.cfg, self.db)[0]["in_review"])
        with patch.dict(approvals.EXECUTORS, {"stripe_payment_link": lambda *a: self.fail("transport interdit")}):
            with self.assertRaises(ApiError):
                decide_approval(self.cfg, self.db, aid, {"decision": "approve", "override_legal": True})
            self.assertEqual(self.db.approval(aid)["status"], "review")
            result = decide_approval(self.cfg, self.db, aid, {"decision": "reject", "note": "Ne pas exécuter"})
        self.assertEqual(result["status"], "rejected")
        self.assertIsNone(self.db.approval(aid)["owner_authorization"])
        self.assertEqual(self.db.task(a["review_task"])["status"], "cancelled")
        self.assertIn("Refusé", legal.apply_verdict(self.cfg, self.db, a, "ok", "Tardif", review_task_id=a["review_task"]))
        self.assertEqual(legal.queue_reviews(self.cfg, self.db), [])
        self.assertEqual(listing(self.cfg, self.db), [])

    def test_review_only_assigned_legal_task_and_no_direct_bypass(self):
        a, b = self.stripe(), self.stripe(amount=20)
        legal.queue_reviews(self.cfg, self.db)
        ar, br = self.db.approval(a), self.db.approval(b)
        self.assertIn("Refusé", self.verdict(b, ar["review_task"]))
        self.assertIn("Refusé", legal.apply_verdict(self.cfg, self.db, br, "ok", "Test"))
        tid = self.db.add_task("Tâche fictive", "ventes")
        ctx = ToolContext(self.cfg, self.db, "ventes", self.db.task(tid), list(ROLES))
        self.assertIn("Refusé", direct_review(ctx, b, "ok", "Test"))
        self.assertEqual(self.db.approval(b)["status"], "review")
        self.assertIn("transmise", self.verdict(b, br["review_task"]))
        self.assertTrue(legal.ready_for_owner(self.cfg, self.db.approval(b)))

    def test_reassigned_review_rejects_old_task(self):
        aid = self.stripe()
        legal.queue_reviews(self.cfg, self.db)
        first = self.db.approval(aid)["review_task"]
        self.db.set_task(first, status="failed")
        legal.release_stale(self.cfg, self.db)
        second = self.db.approval(aid)["review_task"]
        self.assertNotEqual(first, second)
        self.db.set_task(first, status="pending")  # même si un ancien travail revient
        self.assertIn("Refusé", self.verdict(aid, first))
        self.assertIn("transmise", self.verdict(aid, second))

    def test_payload_change_during_and_after_review_requires_new_review(self):
        aid = self.stripe()
        legal.queue_reviews(self.cfg, self.db)
        old = self.db.approval(aid)
        self.db.set_approval(aid, payload=json.dumps({"product_name": "Fictif", "amount_eur": 99}))
        self.assertIn("Refusé", self.verdict(aid, old["review_task"]))
        checked = review_ok(self.cfg, self.db, aid)
        self.assertNotEqual(old["review_task"], checked["review_task"])
        self.assertNotEqual(old["legal_digest"], checked["legal_digest"])
        self.db.set_approval(aid, payload=json.dumps({"product_name": "Fictif", "amount_eur": 999}))
        with patch.object(approvals, "missing_setup", return_value=""), patch.dict(approvals.EXECUTORS, {"stripe_payment_link": lambda *a: self.fail("transport interdit")}):
            with self.assertRaises(approvals.LegalBlocked):
                approvals.decide(self.cfg, self.db, aid, True)
        self.assertEqual(self.db.approval(aid)["status"], "review")

    def test_owner_edit_requires_new_review_and_new_decision(self):
        self.cfg.data["legal_review"]["prospection_emails"] = True
        aid = self.db.add_approval("ventes", None, "send_email",
                                   {"to": "test@example.invalid", "subject": "Original", "body": "Fictif"}, "Test")
        first = review_ok(self.cfg, self.db, aid)
        calls = []
        def transport(cfg, payload):
            calls.append(payload)
            return "Envoyé fictif"
        with patch.object(approvals, "missing_setup", return_value=""), patch.dict(approvals.EXECUTORS, {"send_email": transport}):
            with self.assertRaisesRegex(approvals.LegalBlocked, "nouvelle relecture"):
                approvals.decide(self.cfg, self.db, aid, True, edits={"subject": "Modifié"})
            self.assertEqual(calls, [])
            self.assertNotEqual(first["legal_digest"], self.db.approval(aid)["legal_digest"])
            review_ok(self.cfg, self.db, aid)
            self.assertIn("exécuté", approvals.decide(self.cfg, self.db, aid, True))
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["subject"], "Modifié")

    def test_unavailable_review_requires_explicit_owner_derogation(self):
        aid = self.stripe()
        legal.queue_reviews(self.cfg, self.db)
        self.db.set_approval(aid, legal_started_at=iso(now() - timedelta(hours=5)))
        legal.release_stale(self.cfg, self.db)
        a = self.db.approval(aid)
        self.assertEqual((a["status"], a["legal_verdict"], a["legal_block"]), ("pending", "unavailable", 1))
        self.assertTrue(legal.ready_for_owner(self.cfg, a))
        with patch.object(approvals, "missing_setup", return_value=""), patch.dict(approvals.EXECUTORS, {"stripe_payment_link": lambda *a: "Lien fictif"}):
            with self.assertRaises(approvals.LegalBlocked):
                approvals.decide(self.cfg, self.db, aid, True)
            self.assertIn("exécuté", approvals.decide(self.cfg, self.db, aid, True, override_legal=True))
        self.assertTrue(self.db.one("SELECT 1 FROM events WHERE kind='derogation'"))

    def test_required_review_cannot_disappear_or_be_self_exempted(self):
        aid = self.stripe(agent="juridique")
        self.assertTrue(legal.needs_review(self.cfg, self.db.approval(aid)))
        legal.queue_reviews(self.cfg, self.db)
        self.cfg.data["legal_review"]["enabled"] = False
        self.assertFalse(legal.ready_for_owner(self.cfg, self.db.approval(aid)))
        vid = self.db.add_approval("video", None, "youtube_upload", {"title": "Fictif"}, "Test")
        self.assertTrue(legal.needs_review(self.cfg, self.db.approval(vid)))
        self.assertFalse(legal.ready_for_owner(self.cfg, self.db.approval(vid)))

    def test_old_owner_receipt_without_required_legal_proof_not_replayed(self):
        aid = self.stripe()
        a = self.db.approval(aid)
        payload = json.loads(a["payload"])
        receipt = approvals._authorization(a, payload, "ancienne-cle")
        self.db.set_approval(aid, status="uncertain", exec_key="ancienne-cle", owner_authorization=receipt)
        self.assertTrue(approvals._authorized(self.db.approval(aid), payload))
        with patch.object(approvals, "missing_setup", return_value=""), patch.dict(approvals.EXECUTORS, {"stripe_payment_link": lambda *a: self.fail("rejeu interdit")}):
            self.assertEqual(approvals.reconcile(self.cfg, self.db)["waiting"], 1)
            with self.assertRaises(approvals.AuthorizationDenied):
                approvals.execute(self.cfg, self.db, aid, "stripe_payment_link", payload)
        self.assertEqual(self.db.approval(aid)["status"], "uncertain")
