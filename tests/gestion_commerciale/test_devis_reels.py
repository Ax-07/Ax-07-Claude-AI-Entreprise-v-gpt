"""Catalogue et devis sur la vraie base (/api/business/commercial) : numéros continus, mentions figées."""
import base64
import os
from datetime import date, timedelta

from ai_studio.business import legal_profile as lp
from ai_studio.business.crm import CRM
from test_server import ServerBase

PATH = "/api/business/commercial"
PROFIL = {"name": "Jean Dupont", "siret": "12345678900012", "address": "1 rue de Paris, 75001 Paris",
          "email": "contact@exemple.fr", "clientele": "pro"}


class DevisReels(ServerBase):
    def call(self, **body):
        status, data, _ = self.req("POST", PATH, body, {"X-AI-Studio": "1", "Origin": f"http://127.0.0.1:{self.port}"})
        return status, data

    def ok(self, **body):
        status, data = self.call(**body)
        self.assertEqual(status, 200, data)
        return data

    def client(self, address="5 avenue Test, 69000 Lyon"):
        crm = CRM(self.db)
        org = crm.organization("ACME SAS", {"professional_address": address})
        cid = crm.contact("achat@acme.fr", "Marie Martin", organization_id=org, source="owner")
        return cid, crm._snapshot(cid)["revision"]

    def offer(self, reference="SITE", tax_bps=0):
        o = self.ok(action="commercial_offer", reference=reference, fields={
            "name": "Site vitrine", "kind": "service", "description": "Site 5 pages", "price_cents": 120000,
            "tax_bps": tax_bps, "agent": "developpement", "delay_hours": 72})
        return self.ok(action="commercial_offer_decide", id=o["offer_id"], revision=o["revision"],
                       digest=o["pending_version"]["digest"], decision="approve", confirm=True)

    def quote(self, cid, rev, offer, client_type="pro", **extra):
        fields = {"client_type": client_type, "lines": [{"offer_id": offer["offer_id"], "version_id": offer["current_version"]["id"],
                  "quantity": 1, "discount_bps": 0}], "valid_until": (date.today() + timedelta(days=30)).isoformat(),
                  "terms": "Acompte de 30 % à la commande.", "delivery": "3 semaines", "fee_cents": 0, "fee_tax_bps": 0, **extra}
        return self.call(action="commercial_quote", contact_id=cid, contact_revision=rev, fields=fields)

    def test_origin_exigee_et_mode_reel(self):
        status, _, _ = self.req("POST", PATH, {"action": "commercial_board"}, {"X-AI-Studio": "1"})
        self.assertEqual(status, 403)
        board = self.ok(action="commercial_board")
        self.assertEqual(board["mode"], "owner")
        self.assertTrue(board["legal_missing"])
        self.assertEqual(board["orders"], [])

    def test_profil_incomplet_bloque_le_devis(self):
        cid, rev = self.client()
        offer = self.offer()
        status, data = self.quote(cid, rev, offer)
        self.assertEqual(status, 400)
        self.assertIn("Profil légal incomplet", data["error"])

    def test_parcours_complet_numeros_continus_et_mentions_figees(self):
        lp.save(self.cfg, PROFIL)
        cid, rev = self.client()
        offer = self.offer()
        status, q1 = self.quote(cid, rev, offer)
        self.assertEqual(status, 200, q1)
        self.assertEqual(q1["number"], "DEV-000001")
        seller = q1["version"]["data"]["seller"]
        self.assertIn("Jean Dupont EI", seller["mentions"])
        self.assertIn(lp.VAT_MENTION, seller["mentions"])
        self.assertTrue(any("40 €" in m for m in seller["mentions"]))
        self.assertEqual(q1["version"]["data"]["customer"]["address"], "5 avenue Test, 69000 Lyon")
        q2 = self.quote(cid, rev, offer)[1]
        self.assertEqual(q2["number"], "DEV-000002")
        # Un changement de profil ne modifie pas une version existante.
        lp.save(self.cfg, {"payment_days": 15})
        versions = self.ok(action="commercial_versions", entity="quote", id=q1["id"])["versions"]
        self.assertIn("Paiement à 30 jours", versions[0]["data"]["seller"]["mentions"])
        q = q1
        for decision in ("submit", "validate", "accept"):
            q = self.ok(action="commercial_quote_decide", id=q["id"], revision=q["revision"], digest=q["version"]["digest"],
                        decision=decision, confirm=True)
        self.assertEqual(q["state"], "accepted")
        status, data = self.call(action="commercial_convert", id=q["id"], revision=q["revision"],
                                 digest=q["version"]["digest"], confirm=True)
        self.assertEqual(status, 400)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM approvals")[0], 0)        # rien n'est envoyé
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM costs")[0], 0)
        self.assertEqual(self.ok(action="commercial_quality", id=q["id"], version_id=q["version"]["id"])["errors"], [])

    def test_franchise_impose_tva_zero_et_clientele_respectee(self):
        lp.save(self.cfg, PROFIL)
        cid, rev = self.client()
        status, data = self.quote(cid, rev, self.offer("TVA", tax_bps=2000))
        self.assertEqual(status, 400)
        self.assertIn("Franchise de TVA", data["error"])
        status, data = self.quote(cid, rev, self.offer(), client_type="particulier")
        self.assertEqual(status, 400)
        self.assertIn("clientèle", data["error"])

    def test_adresse_client_exigee(self):
        lp.save(self.cfg, PROFIL)
        cid, rev = self.client(address="")
        status, data = self.quote(cid, rev, self.offer())
        self.assertEqual(status, 400)
        self.assertIn("Adresse du client", data["error"])

    def test_pdf_reel(self):
        if hasattr(os, "geteuid") and os.geteuid() == 0 and os.environ.get("PDF_NO_SANDBOX") != "1":
            self.skipTest("lancé en root sans PDF_NO_SANDBOX=1")
        lp.save(self.cfg, PROFIL)
        cid, rev = self.client()
        q = self.quote(cid, rev, self.offer())[1]
        # Génération directe (sans le délai de 10 s du client HTTP de test) : Chromium démarre à froid en CI.
        from ai_studio.business.owner_commercial import action
        pdf = action(self.cfg, self.db, {"action": "commercial_pdf", "id": q["id"], "version_id": q["version"]["id"]})
        self.assertEqual(pdf["filename"], "DEV-000001-v1.pdf")
        self.assertTrue(base64.b64decode(pdf["data"]).startswith(b"%PDF-"))


class DevisDemoIsolee(ServerBase):
    def setUp(self):
        from unittest.mock import patch
        from ai_studio import server
        with patch("test_server.make_server", side_effect=lambda cfg, port: server.make_server(cfg, port, demo_mode=True)):
            super().setUp()

    def test_route_servie_par_la_demo(self):
        status, data, _ = self.req("POST", PATH, {"action": "commercial_board"},
                                   {"X-AI-Studio": "1", "Origin": f"http://127.0.0.1:{self.port}"})
        self.assertEqual((status, data["mode"]), (200, "demo"))
