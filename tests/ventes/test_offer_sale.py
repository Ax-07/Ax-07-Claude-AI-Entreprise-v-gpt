"""Autorisation commerciale séparée, sans paiement réel ni appel modèle."""
import os
from pathlib import Path
from unittest.mock import patch

from ai_studio import approvals, commerce, email_templates, offers
from ai_studio.agents import ROLES
from ai_studio.tools import ToolContext, run_tool
from legal_fixtures import review_ok
from test_core import Base


class OfferSaleTest(Base):
    def setUp(self):
        super().setUp()
        self.ctx = ToolContext(self.cfg, self.db, "ventes", None, list(ROLES))
        self.terms = {
            "client_scope": "Clients professionnels, prestation documentaire fictive.",
            "price_tax": "Conditions fiscales fictives pour le test.",
            "contract": "Conditions de commande fictives présentées avant commande.",
            "withdrawal": "Modalités de rétractation fictives vérifiées pour le test.",
            "data": "Données fictives limitées aux informations nécessaires.",
            "feasibility": "Faisabilité confirmée avant acceptation de la commande.",
        }
        self.fields = {"price_eur": 89, "summary": "Diagnostic documentaire", "deliverable": "Rapport",
                       "delay_hours": 120, "required_info": "URL publique", "producer": "atelier",
                       "activity": "services", "next_offer": None}
        offers.submit(self.cfg, self.db, "ventes", None, self.fields, "Offre fictive")
        a = self.db.one("SELECT id FROM approvals WHERE action='offer'")
        approvals.decide(self.cfg, self.db, a["id"], True)
        self.oid = self.db.one("SELECT id FROM offers WHERE name='Offre fictive'")["id"]

    def row(self):
        return self.db.one("SELECT * FROM offers WHERE id=?", (self.oid,))

    def propose(self):
        out = run_tool("propose_offer_sale", self.ctx,
                       {"offer_id": self.oid, "terms": self.terms, "reason": "Préparation à la vente fictive"})
        self.assertIn("soumise", out)
        return self.db.one("SELECT id FROM approvals WHERE action='offer_sale' ORDER BY id DESC")[0]

    def test_descriptive_approval_does_not_authorize_sale(self):
        self.assertEqual(self.row()["status"], "active")
        self.assertFalse(offers.sale_ready(self.db, self.row()))
        self.assertIn("NON AUTORISÉE", run_tool("list_offers", self.ctx, {}))
        with self.assertRaisesRegex(ValueError, "vente non autorisée"):
            email_templates.offer_values(self.db, "Offre fictive")
        with patch.dict(os.environ, {"STRIPE_SECRET_KEY": "fictif"}):
            self.assertIn("vente non autorisée", run_tool("propose_payment_link", self.ctx,
                          {"offer": "Offre fictive", "reason": "Test"}))
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM approvals WHERE action='stripe_payment_link'")[0], 0)

    def test_sale_requires_legal_and_owner_approval(self):
        self.cfg.data["legal_review"]["enabled"] = False  # cette action reste obligatoire
        aid = self.propose()
        self.assertFalse(offers.sale_ready(self.db, self.row()))
        with self.assertRaises(approvals.LegalBlocked):
            approvals.decide(self.cfg, self.db, aid, True)
        review_ok(self.cfg, self.db, aid)
        self.assertFalse(offers.sale_ready(self.db, self.row()))
        approvals.decide(self.cfg, self.db, aid, True)
        self.assertTrue(offers.sale_ready(self.db, self.row()))
        self.assertEqual(email_templates.offer_values(self.db, "Offre fictive")["prix"], "89 €")
        self.assertIn("déjà", run_tool("propose_offer_sale", self.ctx, {"offer_id": self.oid,
                      "terms": self.terms, "reason": "Test"}))
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM approvals WHERE action='stripe_payment_link'")[0], 0)

    def test_change_invalidates_sale_and_payment_version(self):
        aid = self.propose()
        review_ok(self.cfg, self.db, aid)
        approvals.decide(self.cfg, self.db, aid, True)
        with patch.dict(os.environ, {"STRIPE_SECRET_KEY": "fictif"}):
            out = run_tool("propose_payment_link", self.ctx, {"offer": "Offre fictive", "reason": "Test"})
        self.assertIn("en attente", out)
        import json
        payment = self.db.one("SELECT * FROM approvals WHERE action='stripe_payment_link'")
        payload = json.loads(payment["payload"])
        self.assertIsNone(offers.payment_error(self.db, payload))
        self.db.run("UPDATE offers SET payment_link_url='https://example.test/ancien' WHERE id=?", (self.oid,))
        self.db.kv_set(f"offer_payment_version:{self.oid}", json.dumps(offers.sale_snapshot(self.row())))
        self.assertTrue(offers.current_payment_url(self.db, self.row()))
        offers.submit(self.cfg, self.db, "ventes", None, dict(self.fields, price_eur=99), "Offre fictive")
        self.assertTrue(offers.sale_ready(self.db, self.row()))  # version proposée pas encore validée
        change = self.db.one("SELECT id FROM approvals WHERE action='offer' ORDER BY id DESC LIMIT 1")[0]
        approvals.decide(self.cfg, self.db, change, True)
        self.assertFalse(offers.sale_ready(self.db, self.row()))
        self.assertTrue(offers.payment_error(self.db, payload))
        self.assertEqual(offers.current_payment_url(self.db, self.row()), "")
        self.assertEqual(self.row()["payment_link_url"], "https://example.test/ancien")  # pas de révocation distante implicite

    def test_stale_review_and_duplicate_refused(self):
        aid = self.propose()
        result = run_tool("propose_offer_sale", self.ctx, {"offer_id": self.oid,
                          "terms": self.terms, "reason": "Test"})
        self.assertIn("déjà en cours", result)
        review_ok(self.cfg, self.db, aid)
        self.db.run("UPDATE offers SET price_eur=90 WHERE id=?", (self.oid,))
        with self.assertRaises(approvals.NotReady):
            approvals.decide(self.cfg, self.db, aid, True)
        self.assertFalse(offers.sale_ready(self.db, self.row()))
        self.assertEqual(self.db.approval(aid)["status"], "pending")

    def test_owner_imported_catalogue_remains_compatible(self):
        commerce.import_offers(self.db, Path(__file__).resolve().parents[2] / "catalogue" / "offres.json")
        o = self.db.one("SELECT * FROM offers WHERE name='Diagnostic SEO local'")
        self.assertTrue(offers.sale_ready(self.db, o))
        self.assertTrue(email_templates.offer_values(self.db, o["name"])["prix"])
