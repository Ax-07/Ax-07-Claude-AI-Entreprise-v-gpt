"""Garde d'opposition CRM sur la vraie configuration de l'hôte : cas d'origine, fixture alignée.

Origine : business/tests/test_business_b2.py. Trois cas appelaient l'exécution des validations et
l'envoi SMTP avec une configuration absente (`None`) ou factice (`SimpleNamespace(db_path=…)`) ;
l'hôte intégré lit sa vraie configuration (mode test) avant la garde d'opposition. Ici, une vraie
configuration pointe sur la base de la fixture ; les refus SMTP doivent venir de l'opposition CRM
(message vérifié), sans aucune connexion. Une demande en attente est refusée dès l'autorisation. Les autres cas sont repris tels quels.
L'original est exclu du lanceur (outils/ci/ci_modules_tests.py, EXCLUDED).
"""
import tempfile
from pathlib import Path
from unittest.mock import patch

import test_business_b2 as _b2
from ai_studio import approvals
from ai_studio.config import load_config

OPPOSITION = "Opposition commerciale"


class B2Hote(_b2.B2Test):
    def host_cfg(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        cfg = load_config(Path(tmp.name))
        cfg.db_path = self.path
        return cfg

    def test_pending_email_refused(self):
        # L'hôte refuse plus tôt que la branche d'origine : une demande encore en attente (sans
        # autorisation humaine enregistrée) n'est jamais exécutable. La garde d'opposition au moment
        # de l'envoi est vérifiée par les deux cas SMTP ci-dessous.
        email = "stop@example.invalid"
        payload = {"to": email, "subject": "Demo", "body": "Demo"}
        aid = self.db.add_approval("support", None, "send_email", payload, "fixture")
        self.crm.suppress(email)
        with patch.dict(approvals.EXECUTORS, {"send_email": lambda *a: self.fail("Transport reached")}):
            with self.assertRaises(approvals.AuthorizationDenied):
                approvals.execute(self.host_cfg(), self.db, aid, "send_email", payload)
        self.assertEqual(self.db.approval(aid)["status"], "pending")

    def test_smtp_guard_no_connection(self):
        cfg = self.host_cfg()
        self.crm.suppress("blocked@example.invalid")
        with patch.object(approvals.smtplib, "SMTP") as smtp, patch.object(approvals.smtplib, "SMTP_SSL") as ssl:
            with self.assertRaisesRegex(ValueError, OPPOSITION):
                approvals.send_email(cfg, {"to": "blocked@example.invalid"})
            smtp.assert_not_called()
            ssl.assert_not_called()

    def test_smtp_multiple_recipient_refused_before_connection(self):
        cfg = self.host_cfg()
        self.crm.suppress("blocked@example.invalid")
        for value in ("other@example.invalid, blocked@example.invalid", "Demo <blocked@example.invalid>",
                      "other@example.invalid\n"):
            with self.subTest(value=value), patch.object(approvals.smtplib, "SMTP") as smtp, \
                    patch.object(approvals.smtplib, "SMTP_SSL") as ssl:
                with self.assertRaises(ValueError):
                    approvals.send_email(cfg, {"to": value})
                smtp.assert_not_called()
                ssl.assert_not_called()
