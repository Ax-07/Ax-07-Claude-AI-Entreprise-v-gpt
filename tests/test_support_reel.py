"""Support client réel (lot 5, 06/12/2026) : un email client devient un ticket, la réponse validée part, le ticket se ferme."""
import email.utils
import os
import unittest.mock
from datetime import datetime, timedelta, timezone

from ai_studio import approvals, commerce, support_tickets as st
from ai_studio import schema_migrations as schema
from ai_studio.business.crm import CRM
from ai_studio.tools import run_tool
from test_commerce import Base, FakeIMAP, mail
from test_server import ServerBase


class _SMTP:
    sent = []

    def __init__(self, *a, **k): pass
    def __enter__(self): return self
    def __exit__(self, *a): pass
    def starttls(self): pass
    def login(self, *a): pass
    def send_message(self, m): _SMTP.sent.append(m)


class SupportReel(Base):
    def setUp(self):
        super().setUp()
        os.environ.update(SMTP_HOST="smtp.gmail.com", SMTP_USER="studio@gmail.com", SMTP_PASSWORD="x")
        self.imap = FakeIMAP({1: b""})
        self.db.kv_set("inbox_last_uid", "1")
        self.db.kv_set("inbox_uidvalidity", "7")
        self.uid = 1

    def receive(self, frm, subject, body, **headers):
        self.uid += 1
        raw = mail(frm, subject, body, f"<{self.uid}@x>", **headers)
        # Date d'aujourd'hui : la garde anti-doublon de send_email compare la réponse du client à l'envoi précédent.
        raw = raw.replace(b"Fri, 27 Nov 2026 10:00:00 +0100", email.utils.format_datetime(datetime.now(timezone.utc) + timedelta(minutes=self.uid)).encode())
        self.imap.msgs[self.uid] = raw
        commerce.sync_inbox(self.cfg, self.db, connect=lambda: self.imap)
        return self.db.one("SELECT * FROM inbox WHERE message_id=?", (f"<{self.uid}@x>",))

    def reply(self, message, text="Bonjour, voici la réponse."):
        tid = self.db.one("SELECT id FROM tasks WHERE id=?", (message["task_id"],))["id"]
        from ai_studio.tools import ToolContext
        ctx = ToolContext(self.cfg, self.db, "support", self.db.task(tid), [])
        out = run_tool("send_email", ctx, {"to": message["from_addr"], "subject": "Re: " + message["subject"], "body": text,
                                           "reason": "réponse au client", "in_reply_to": message["id"]})
        self.assertIn("en attente", out)
        return self.db.one("SELECT id FROM approvals WHERE action='send_email' ORDER BY id DESC LIMIT 1")["id"]

    def validate(self, aid):
        with unittest.mock.patch.object(approvals.smtplib, "SMTP", _SMTP):
            approvals.decide(self.cfg, self.db, aid, True)

    def test_migration_v5(self):
        self.assertEqual(schema.STUDIO_MIGRATIONS[-1], "studio-support-tickets-v5")
        self.assertEqual(schema.check_version(self.db.conn, schema.STUDIO_MIGRATIONS), len(schema.STUDIO_MIGRATIONS))
        self.assertIn("ticket_id", {r[1] for r in self.db.q("PRAGMA table_info(inbox)")})

    def test_email_client_ticket_reponse_validee_puis_fermeture(self):
        cid = CRM(self.db).contact("marie@cafe.fr", "Marie", source="owner")
        self.db.run("INSERT INTO sales(id,created_at,amount,currency,customer_email,customer_name,product,livemode,recorded_at,stage) "
                    "VALUES ('cs_1','2026-12-01T10:00:00+00:00',250,'eur','marie@cafe.fr','Marie','Diagnostic SEO',1,'t','a_livrer')")
        m = self.receive("Marie <marie@cafe.fr>", "Question sur ma commande", "Bonjour, où en est mon diagnostic ?")
        self.assertIsNotNone(m["ticket_id"])
        t = st.ticket(self.db, m["ticket_id"])
        self.assertEqual((t["state"], t["email"], t["contact"]["id"], t["order"]["product"]), ("open", "marie@cafe.fr", cid, "Diagnostic SEO"))
        self.assertEqual(t["messages"][0]["task"]["id"], m["task_id"])
        self.assertEqual(self.db.one("SELECT agent FROM tasks WHERE id=?", (m["task_id"],))[0], "support")
        aid = self.reply(m)
        t = st.ticket(self.db, m["ticket_id"])
        self.assertEqual((t["state"], t["pending_reply"], t["messages"][0]["replies"][0]["status"]), ("open", True, "pending"))
        self.validate(aid)
        t = st.ticket(self.db, m["ticket_id"])
        self.assertEqual(t["state"], "closed")
        self.assertIsNotNone(t["first_response_at"])
        self.assertIsNotNone(t["response_hours"])
        self.assertEqual([e["event"] for e in t["events"]], ["opened", "replied"])
        self.assertEqual(st.stats(self.db)["open"], 0)
        # Le client répond : le même ticket se rouvre, sans doublon.
        m2 = self.receive("Marie <marie@cafe.fr>", "Re: Question sur ma commande", "Merci, et le délai ?")
        self.assertEqual(m2["ticket_id"], m["ticket_id"])
        t = st.ticket(self.db, m["ticket_id"])
        self.assertEqual((t["state"], len(t["messages"])), ("open", 2))
        self.assertEqual([e["event"] for e in t["events"]][-1], "reopened")
        self.validate(self.reply(m2, "Le délai est de 5 jours."))
        t = st.ticket(self.db, m["ticket_id"])
        self.assertEqual(t["state"], "closed")
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM support_tickets")[0], 1)

    def test_messages_suivis_et_prospect_sans_ticket(self):
        a = self.receive("Inconnu <paul@x.fr>", "Tarifs", "Combien ?")
        b = self.receive("Inconnu <paul@x.fr>", "Encore", "Et en urgence ?")
        self.assertEqual(a["ticket_id"], b["ticket_id"])
        self.assertEqual([e["event"] for e in st.ticket(self.db, a["ticket_id"])["events"]], ["opened", "message"])
        self.db.add_approval("ventes", None, "send_email", {"to": "prospect@boulangerie.fr", "subject": "s", "body": "b"}, "r")
        self.db.run("UPDATE approvals SET status='executed' WHERE json_extract(payload,'$.to')='prospect@boulangerie.fr'")
        p = self.receive("Paul <prospect@boulangerie.fr>", "Re: Vos avis", "Intéressé")
        self.assertIsNone(p["ticket_id"])                                  # réponse de prospect : pipeline, pas support
        n = self.receive("Lettre <news@shop.fr>", "Promo", "promo", List_Unsubscribe="<mailto:u@shop.fr>")
        self.assertIsNone(n["ticket_id"])

    def test_fermeture_sans_reponse_reouverture_et_concurrence(self):
        m = self.receive("Inconnu <spam@x.fr>", "Merci", "Merci pour tout")
        t = st.ticket(self.db, m["ticket_id"])
        with self.assertRaisesRegex(ValueError, "pourquoi"):
            st.decide(self.db, t["id"], t["revision"], "close", "")
        closed = st.decide(self.db, t["id"], t["revision"], "close", "Simple remerciement")
        self.assertEqual((closed["state"], closed["first_response_at"]), ("closed", None))
        with self.assertRaises(st.Conflict):
            st.decide(self.db, t["id"], t["revision"], "reopen")             # révision périmée
        reopened = st.decide(self.db, t["id"], closed["revision"], "reopen")
        self.assertEqual(reopened["state"], "open")
        with self.assertRaises(Exception):
            self.db.run("DELETE FROM support_ticket_events")
        self.db.conn.rollback()

    def test_indicateurs_de_delai(self):
        now = datetime.now(timezone.utc)
        for hours in (2, 6, 10):
            opened = (now - timedelta(days=1, hours=hours)).isoformat(timespec="seconds")
            answered = (now - timedelta(days=1)).isoformat(timespec="seconds")
            self.db.run("INSERT INTO support_tickets(email,subject,state,opened_at,first_response_at,closed_at,updated_at) "
                        "VALUES ('a@x.fr','s','closed',?,?,?,?)", (opened, answered, answered, answered))
        self.db.run("INSERT INTO support_tickets(email,subject,state,opened_at,updated_at) VALUES ('b@x.fr','s','open',?,?)",
                    ((now - timedelta(hours=30)).isoformat(timespec="seconds"), now.isoformat(timespec="seconds")))
        s = st.stats(self.db, now)
        self.assertEqual((s["open"], s["answered_30d"], s["median_response_hours_30d"], s["average_response_hours_30d"]),
                         (1, 3, 6.0, 6.0))
        self.assertEqual(s["oldest_open_hours"], 30.0)


class SupportRoute(ServerBase):
    def test_route_reelle(self):
        origin = {"X-AI-Studio": "1", "Origin": f"http://127.0.0.1:{self.port}"}
        self.assertEqual(self.req("POST", "/api/business/support", {"action": "support_board"}, {"X-AI-Studio": "1"})[0], 403)
        status, data, _ = self.req("POST", "/api/business/support", {"action": "support_board"}, origin)
        self.assertEqual((status, data["mode"], data["tickets"], data["stats"]["open"]), (200, "owner", [], 0))
        self.assertEqual(self.req("POST", "/api/business/support", {"action": "support_board", "state": "tous"}, origin)[0], 400)
        self.assertEqual(self.req("POST", "/api/business/support", {"action": "support_deliver"}, origin)[0], 400)
        self.assertEqual(self.req("POST", "/api/business/support", {"action": "support_decide", "id": 9, "revision": 1,
                                                                    "decision": "reopen"}, origin)[0], 400)


class SupportDemoIsolee(ServerBase):
    def setUp(self):
        from ai_studio import server
        with unittest.mock.patch("test_server.make_server", side_effect=lambda cfg, port: server.make_server(cfg, port, demo_mode=True)):
            super().setUp()

    def test_route_servie_par_la_demo(self):
        status, data, _ = self.req("POST", "/api/business/support", {"action": "support_board"},
                                   {"X-AI-Studio": "1", "Origin": f"http://127.0.0.1:{self.port}"})
        self.assertEqual(status, 200)
        self.assertNotEqual(data.get("mode"), "owner")
