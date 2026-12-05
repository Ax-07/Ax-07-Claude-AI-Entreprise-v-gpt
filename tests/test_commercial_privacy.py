"""Régressions de confidentialité sur données fictives."""
import unittest.mock
from test_core import Base
from ai_studio import commerce, approvals, notify


class CommercialPrivacyTest(Base):
    def test_notification_error_category_not_raw_text(self):
        secret = "donnée client confidentielle fictive"
        with unittest.mock.patch.object(notify, "runner", side_effect=RuntimeError("Accès refusé " + secret)):
            self.assertFalse(notify.send(self.cfg, self.db, "t", "m"))
        message = self.db.one("SELECT message FROM events ORDER BY id DESC LIMIT 1")[0]
        self.assertIn("Accès refusé", message)
        self.assertNotIn(secret, message)

    def test_uncertain_approval_event_not_raw_error(self):
        secret = "adresse privée fictive"
        with unittest.mock.patch.object(notify, "send"):
            approvals._notify_uncertain(self.cfg, self.db, 12, "send_email", secret)
        message = self.db.one("SELECT message FROM events ORDER BY id DESC LIMIT 1")[0]
        self.assertIn("issue incertaine", message)
        self.assertNotIn(secret, message)

    def test_unmatched_bounce_event_not_raw_reason(self):
        secret = "message confidentiel fictif"
        commerce.handle_bounce(self.cfg, self.db, ["test@example.invalid"], secret)
        message = self.db.one("SELECT message FROM events ORDER BY id DESC LIMIT 1")[0]
        self.assertIn("non-distribution", message)
        self.assertNotIn(secret, message)
        self.assertNotIn("test@example.invalid", message)

    def test_approval_note_remains_in_business_record_not_event(self):
        for approve in (True, False):
            secret = "Consigne fictive confidentielle " + str(approve)
            aid = self.db.add_approval("ventes", None, "decision", {"question": "Décision fictive"}, "Motif")
            result = approvals.decide(self.cfg, self.db, aid, approve, note=secret)
            self.assertIn(secret, result)
            self.assertIn(secret, self.db.approval(aid)["result"])
            event = self.db.one("SELECT message FROM events WHERE kind='decision' ORDER BY id DESC LIMIT 1")[0]
            self.assertIn(f"Demande #{aid}", event)
            self.assertIn("VALIDÉ" if approve else "REFUSÉ", event)
            self.assertNotIn(secret, event)

    def test_uncertain_decision_does_not_duplicate_executor_result(self):
        secret = "Réponse fictive confidentielle du service distant"
        aid = self.db.add_approval("ventes", None, "send_email", {"to": "test@example.invalid", "subject": "Test", "body": "Test"}, "Motif")
        def execute_stub(cfg, db, approval_id, action, payload):
            db.set_approval(approval_id, status="uncertain", result=secret)
            return "uncertain", secret
        with unittest.mock.patch.object(approvals, "missing_setup", return_value=None), \
             unittest.mock.patch.object(approvals, "execute", side_effect=execute_stub):
            result = approvals.decide(self.cfg, self.db, aid, True)
        self.assertIn(secret, result)
        self.assertEqual(self.db.approval(aid)["result"], secret)
        event = self.db.one("SELECT message FROM events WHERE kind='decision' ORDER BY id DESC LIMIT 1")[0]
        self.assertIn("issue incertaine", event)
        self.assertNotIn(secret, event)
