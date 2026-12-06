"""Marketing réel (lot 6, 06/12/2026) : campagne préparée, validée et suivie, jamais envoyée à un contact opposé."""
import json
import os
import unittest.mock
from datetime import date, timedelta

from ai_studio import approvals, marketing_campaigns as mc
from ai_studio.business.crm import CRM
from ai_studio.business.crm import evidence
from ai_studio.db import iso
from ai_studio.tools import ToolContext, run_tool
from test_commerce import Base
from test_server import ServerBase


class _SMTP:
    sent = []

    def __init__(self, *a, **k): pass
    def __enter__(self): return self
    def __exit__(self, *a): pass
    def starttls(self): pass
    def login(self, *a): pass
    def quit(self): pass
    def send_message(self, m): _SMTP.sent.append(m["To"])


class MarketingReel(Base):
    def setUp(self):
        super().setUp()
        os.environ.update(SMTP_HOST="smtp.gmail.com", SMTP_USER="studio@gmail.com", SMTP_PASSWORD="x")
        _SMTP.sent = []
        crm = self.crm = CRM(self.db)
        review = (date.today() + timedelta(days=365)).isoformat()

        def contact(email, tag="clients", basis=None):
            cid = crm.contact(email, email.split("@")[0], source="owner")
            crm.tags(cid, crm._snapshot(cid)["revision"], [tag])
            if basis:
                evidence.record(crm, cid, crm._snapshot(cid)["revision"], purpose="marketing", channel="email", basis=basis,
                                evidence_ref="formulaire du site", review_on=review)
            return cid
        self.a = contact("anne@client.fr", basis="consent")
        self.b = contact("bruno@client.fr", basis="legitimate_interest")
        contact("chloe@client.fr")                                         # sans base légale
        contact("denis@client.fr", basis="consent")
        crm.suppress("denis@client.fr")                                    # opposé
        contact("eve@autre.fr", tag="autre", basis="consent")

    def campaign(self):
        c = mc.create(self.db, "Offre de printemps", "Clients", "Présenter la nouvelle offre SEO")
        return mc.update(self.db, c["id"], c["revision"], c["name"], c["tag"], c["brief"], "Nouveauté", "Bonjour,\nnotre offre.")

    def test_audience_respecte_opposition_et_base_legale(self):
        found = mc.audience(self.db, "clients")
        self.assertEqual([p["email"] for p in found["eligible"]], ["anne@client.fr", "bruno@client.fr"])
        why = {p["email"]: p["why"] for p in found["excluded"]}
        self.assertEqual(set(why), {"chloe@client.fr", "denis@client.fr"})
        self.assertIn("base légale", why["chloe@client.fr"])
        self.assertIn("STOP", why["denis@client.fr"])

    def test_texte_par_l_agent_marketing_sur_sa_tache_seulement(self):
        c = mc.create(self.db, "Relance", "clients")
        c = mc.ask_agent(self.db, c["id"], c["revision"])
        task = self.db.task(c["task_id"])
        self.assertEqual(task["agent"], "marketing")
        with self.assertRaises(mc.Conflict):
            mc.ask_agent(self.db, c["id"], c["revision"])                 # déjà demandé
        other = self.db.task(self.db.add_task("autre", "marketing"))
        out = run_tool("propose_campaign_text", ToolContext(self.cfg, self.db, "marketing", other, []),
                       {"campaign_id": c["id"], "subject": "x", "body": "y"})
        self.assertIn("Refusé", out)
        out = run_tool("propose_campaign_text", ToolContext(self.cfg, self.db, "marketing", task, []),
                       {"campaign_id": c["id"], "subject": "Du nouveau", "body": "Bonjour, voici notre offre."})
        self.assertIn("aucun envoi", out)
        c = mc.campaign(self.db, c["id"])
        self.assertEqual((c["subject"], c["text_source"]), ("Du nouveau", "agent"))
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM approvals")[0], 0)

    def test_preparation_validation_et_suivi_sans_jamais_ecrire_a_un_oppose(self):
        c = self.campaign()
        c = mc.prepare(self.cfg, self.db, c["id"], c["revision"], True)
        self.assertEqual(c["state"], "prepared")
        rows = self.db.q("SELECT payload,status FROM approvals ORDER BY id")
        self.assertEqual([json.loads(r["payload"])["to"] for r in rows], ["anne@client.fr", "bruno@client.fr"])
        payload = json.loads(rows[0]["payload"])
        self.assertEqual(payload["campaign"], c["id"])
        self.assertIn("STOP", payload["body"])                            # phrase d'opposition ajoutée d'office
        with self.assertRaises(Exception):
            self.db.run("UPDATE marketing_campaigns SET body='autre' WHERE id=?", (c["id"],))
        self.db.conn.rollback()
        with self.assertRaises(mc.Conflict):
            mc.prepare(self.cfg, self.db, c["id"], c["revision"], True)
        self.crm.suppress("bruno@client.fr")                               # opposition reçue entre préparation et envoi
        with unittest.mock.patch.object(approvals.smtplib, "SMTP", _SMTP):
            result = mc.send_batch(self.cfg, self.db, c["id"], True)
        self.assertEqual((result["validated"], result["remaining"]), (2, 0))
        self.assertEqual(_SMTP.sent, ["anne@client.fr"])                  # rien n'est parti vers bruno
        c = mc.campaign(self.db, c["id"])
        self.assertEqual((c["counts"]["sent"], c["counts"]["failed"], c["counts"]["opposed_since"]), (1, 1, 1))
        self.db.run("INSERT INTO inbox(uid,message_id,from_addr,subject,received_at,body,status,recorded_at) "
                    "VALUES (5,'<r@x>','anne@client.fr','Re: Nouveauté','2099-01-01T00:00:00+00:00','Intéressée','queued',?)", (iso(),))
        self.assertEqual(mc.campaign(self.db, c["id"])["counts"]["replies"], 1)

    def test_annulation_refuse_les_envois_en_attente(self):
        c = self.campaign()
        c = mc.prepare(self.cfg, self.db, c["id"], c["revision"], True)
        c = mc.cancel(self.cfg, self.db, c["id"], c["revision"], True)
        self.assertEqual((c["state"], c["counts"]["refused"]), ("cancelled", 2))
        with self.assertRaises(mc.Conflict):
            mc.send_batch(self.cfg, self.db, c["id"], True)

    def test_gardes_de_preparation(self):
        c = mc.create(self.db, "Vide", "clients")
        with self.assertRaisesRegex(ValueError, "Objet et texte"):
            mc.prepare(self.cfg, self.db, c["id"], c["revision"], True)
        c = self.campaign()
        with self.assertRaisesRegex(ValueError, "Confirmation"):
            mc.prepare(self.cfg, self.db, c["id"], c["revision"], False)
        self.cfg.data["marketing"] = {"max_recipients": 1}
        with self.assertRaisesRegex(ValueError, "au plus 1"):
            mc.prepare(self.cfg, self.db, c["id"], c["revision"], True)
        self.cfg.data["marketing"] = {}
        self.cfg.data["company"]["legal"] = {}
        with self.assertRaisesRegex(ValueError, "Identité légale"):
            mc.prepare(self.cfg, self.db, c["id"], c["revision"], True)
        empty = mc.create(self.db, "Personne", "inconnue")
        empty = mc.update(self.db, empty["id"], empty["revision"], "Personne", "inconnue", "", "s", "b")
        self.cfg.data["company"]["legal"] = {"name": "Studio Test", "siret": "000 000 000 00001",
                                             "address": "1 rue du Test, Lyon", "email": "contact@studio-test.fr"}
        with self.assertRaisesRegex(ValueError, "Aucun destinataire"):
            mc.prepare(self.cfg, self.db, empty["id"], empty["revision"], True)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM approvals")[0], 0)


class MarketingRoute(ServerBase):
    def test_route_reelle(self):
        origin = {"X-AI-Studio": "1", "Origin": f"http://127.0.0.1:{self.port}"}
        path = "/api/business/marketing"
        self.assertEqual(self.req("POST", path, {"action": "marketing_board"}, {"X-AI-Studio": "1"})[0], 403)
        status, data, _ = self.req("POST", path, {"action": "marketing_board"}, origin)
        self.assertEqual((status, data["mode"], data["campaigns"]), (200, "owner", []))
        status, c, _ = self.req("POST", path, {"action": "campaign_create", "name": "Test", "tag": "clients", "brief": ""}, origin)
        self.assertEqual((status, c["state"]), (200, "draft"))
        self.assertEqual(self.req("POST", path, {"action": "campaign_send", "id": c["id"], "confirm": True}, origin)[0], 409)
        self.assertEqual(self.req("POST", path, {"action": "marketing_save"}, origin)[0], 400)


class MarketingDemoIsolee(ServerBase):
    def setUp(self):
        from ai_studio import server
        with unittest.mock.patch("test_server.make_server", side_effect=lambda cfg, port: server.make_server(cfg, port, demo_mode=True)):
            super().setUp()

    def test_route_servie_par_la_demo(self):
        status, data, _ = self.req("POST", "/api/business/marketing", {"action": "marketing_board"},
                                   {"X-AI-Studio": "1", "Origin": f"http://127.0.0.1:{self.port}"})
        self.assertEqual((status, data["mode"]), (200, "demo"))
