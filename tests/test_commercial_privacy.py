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
