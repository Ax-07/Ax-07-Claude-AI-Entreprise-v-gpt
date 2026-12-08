"""Régressions P0 : données fictives, aucun appel réseau."""
import os
import unittest
from unittest.mock import patch

from ai_studio.log_privacy import redact, tool_event
from ai_studio.db import DB


class LogPrivacyTest(unittest.TestCase):
    def test_configured_secret_and_email_filtered_before_truncation(self):
        secret = "fictif-confidentiel-123"
        with patch.dict(os.environ, {"SMTP_PASSWORD": secret}, clear=True):
            db = DB(":memory:")
            try:
                db.log("pdg", "error", "x" * 1990 + secret + " test@example.org")
                msg = db.one("SELECT message FROM events")[0]
                self.assertNotIn(secret[:10], msg)
                self.assertEqual(len(msg), 2000)
                self.assertNotIn("test@example.org", redact(secret + " test@example.org"))
                self.assertNotIn(secret, redact(secret))
            finally:
                db.conn.close()

    def test_tool_event_keeps_audit_status_only(self):
        for status in ("Refusé", "Erreur", "Livraison refusée", "Email non conforme"):
            self.assertEqual(tool_event("delegate_task", status + ": données client privées",
                                       known_names={"delegate_task"}), "delegate_task() → " + status)
        self.assertEqual(tool_event("recall", "contenu privé", known_names={"recall"}, discussion=True),
                         "[discussion] recall() → Résultat reçu")
        self.assertEqual(tool_event("secret-in-name", "privé", known_names=set()),
                         "outil_inconnu() → Résultat reçu")

    def test_token_patterns_and_normal_messages(self):
        with patch.dict(os.environ, {}, clear=True):
            fake = "sk_live_" + "x" * 20
            self.assertNotIn(fake, redact("clé " + fake))
            self.assertNotIn("abcdef123", redact("Bearer abcdef123"))
            self.assertEqual(redact("Tâche #9 arrêtée sans résultat"), "Tâche #9 arrêtée sans résultat")
