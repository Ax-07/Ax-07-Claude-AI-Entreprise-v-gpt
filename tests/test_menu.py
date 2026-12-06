"""Menu latéral par métier (06/12/2026) : groupes, libellés et compteurs d'attente."""
import re
import unittest
from pathlib import Path

from ai_studio.api.pilotage import status
from ai_studio.support_tickets import attach
from test_commerce import Base

SOURCE = (Path(__file__).resolve().parents[1] / "outils" / "tableau" / "index_source.html").read_text(encoding="utf-8")


class MenuLateral(unittest.TestCase):
    def test_groupes_par_metier_dans_l_ordre(self):
        nav = SOURCE[SOURCE.index("const NAV=[["):SOURCE.index("let studioStart=")]
        groups = re.findall(r'\["([A-ZÈ ]+)",\[', nav)
        self.assertEqual(groups, ["PILOTAGE", "VENTES", "CLIENTS", "MARKETING ET CONTENUS", "FINANCES", "SYSTÈME"])
        pages = re.findall(r'\["([a-z-]+)","[^"]+","[A-Z]+"', nav)
        self.assertEqual(len(pages), len(set(pages)))
        self.assertEqual(set(pages), {"home", "decisions", "missions", "objectives", "agents", "city", "prospects", "crm",
                                      "pipeline", "commercial", "sales", "inbox", "support", "marketing", "studio",
                                      "analyses", "automation", "files", "events", "integrations", "maintenance", "settings"})
        for label in ("Contacts (CRM)", "Devis et factures", "Commandes Stripe", "Marketing"):
            self.assertIn(f'"{label}"', nav)


class CompteursDuMenu(Base):
    def test_messages_non_traites_et_tickets_ouverts(self):
        self.assertEqual(status(self.cfg, self.db)["nav_counts"], {"inbox": 0, "support": 0})
        done = self.db.add_task("Répondre", "support")
        self.db.run("UPDATE tasks SET status='done' WHERE id=?", (done,))
        running = self.db.add_task("Répondre", "support")
        rows = (("a@x.fr", "received", None), ("b@x.fr", "queued", running), ("c@x.fr", "queued", done),
                ("d@x.fr", "ignored", None), ("e@x.fr", "replied", None))
        for n, (addr, state, task) in enumerate(rows):
            iid = self.db.run("INSERT INTO inbox(uid,message_id,from_addr,subject,received_at,body,status,task_id,recorded_at) "
                              "VALUES (?,?,?,'s','2026-12-06T10:00:00+00:00','b',?,?,'t')", (n, f"<{n}@x>", addr, state, task))
            if addr == "b@x.fr":
                attach(self.db, self.db.one("SELECT * FROM inbox WHERE id=?", (iid,)))
        self.assertEqual(status(self.cfg, self.db)["nav_counts"], {"inbox": 2, "support": 1})
