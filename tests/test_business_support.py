import sqlite3
import unittest
from ai_studio.business.support import Support
from ai_studio.business.crm import Conflict
from ai_studio.business import deliverable_review
from ai_studio.business.restore_guard import check
import test_business_billing as fixtures

class SupportTest(unittest.TestCase):
    setUp=fixtures.BillingTest.setUp
    prepare=fixtures.BillingTest.prepare
    plan=fixtures.BillingTest.plan
    issue=fixtures.BillingTest.issue
    pay=fixtures.BillingTest.pay

    def ready(self):
        b,o=self.prepare()
        d=self.issue(b,self.plan(b,o,0)[0])
        i=self.pay(b,d,358,"support-pay")
        b.apply_event(i["id"],b.fixture_event(i["id"],"succeeded"),True)
        review=deliverable_review.submit(b.c,o["id"],0,"Livrable fictif","# Rapport fictif\n## Résultat\nContenu vérifié.")
        deliverable_review.decide(b.c,o["id"],review["id"],review["digest"],"approve","Qualité vérifiée",True)
        return Support(self.db,self.crm),o,review

    def test_delivery_feedback_exact_replay_and_no_side_effect(self):
        s,o,r=self.ready()
        sales=list(self.db.conn.execute("SELECT * FROM sales"))
        for digest,confirm in (("bad",True),(r["digest"],False)):
            with self.assertRaises(ValueError): s.deliver(o["id"],o["digest"],r["id"],digest,confirm)
        delivery=s.deliver(o["id"],o["digest"],r["id"],r["digest"],True)
        self.assertEqual(delivery,s.deliver(o["id"],o["digest"],r["id"],r["digest"],True))
        feedback=s.feedback(delivery["id"],delivery["digest"],False,"Correction fictive nécessaire",True)
        self.assertEqual(feedback,s.feedback(delivery["id"],delivery["digest"],False,"Correction fictive nécessaire",True))
        with self.assertRaises(Conflict): s.feedback(delivery["id"],delivery["digest"],True,"Autre retour",True)
        row=s.board()["orders"][0]
        self.assertEqual(len(row["tickets"]),1)
        self.assertEqual(row["tickets"][0]["feedback_id"],feedback["id"])
        self.assertEqual(row["tickets"][0]["state"],"open")
        self.assertEqual(list(self.db.conn.execute("SELECT * FROM sales")),sales)
        self.assertEqual(s.c.order(o["id"])["mission"]["status"],"paused")
        for table in ("tasks","costs","approvals"):
            self.assertEqual(self.db.one("SELECT count(*) FROM "+table)[0],0)

    def test_unpaid_or_nonlatest_delivery_refused(self):
        b,o=self.prepare()
        r=deliverable_review.submit(b.c,o["id"],0,"Livrable fictif","# Rapport fictif\n## Résultat\nContenu vérifié.")
        s=Support(self.db,self.crm)
        with self.assertRaises(Conflict): s.deliver(o["id"],o["digest"],r["id"],r["digest"],True)
        deliverable_review.decide(b.c,o["id"],r["id"],r["digest"],"approve","Qualité vérifiée",True)
        with self.assertRaises(Conflict): s.deliver(o["id"],o["digest"],r["id"],r["digest"],True)
        d=self.issue(b,self.plan(b,o,0)[0])
        i=self.pay(b,d,358,"support-pay")
        b.apply_event(i["id"],b.fixture_event(i["id"],"succeeded"),True)
        deliverable_review.submit(b.c,o["id"],1,"Version suivante","# Rapport fictif\n## Résultat\nAutre contenu.")
        with self.assertRaises(Conflict): s.deliver(o["id"],o["digest"],r["id"],r["digest"],True)
        self.assertIsNone(s.board()["orders"][0]["delivery"])

    def test_ticket_cas_history_and_restore(self):
        s,o,r=self.ready()
        t=s.create_ticket(o["id"],o["digest"],"manual-fixture","Question fictive",True)
        self.assertEqual(s.create_ticket(o["id"],o["digest"],"manual-fixture","Question fictive",True),t)
        with self.assertRaises(Conflict): s.create_ticket(o["id"],o["digest"],"manual-fixture","Autre",True)
        saved=self.path.parent/"before-support.db"
        dest=sqlite3.connect(saved)
        try:self.db.conn.backup(dest)
        finally:dest.close()
        check(self.path,saved)
        with self.assertRaises(Conflict): s.transition(t["id"],1,t["current_digest"],"closed","Interdit",True)
        u=s.transition(t["id"],1,t["current_digest"],"in_progress","Analyse fictive",True)
        with self.assertRaises(Conflict): s.transition(t["id"],1,t["current_digest"],"in_progress","Rejeu",True)
        for state in ("resolved","closed","open"):
            u=s.transition(u["id"],u["revision"],u["current_digest"],state,"Décision fictive",True)
        self.assertEqual((u["revision"],len(u["history"])),(5,4))
        with self.assertRaises(ValueError): check(self.path,saved)
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.conn.execute("UPDATE crm_support_ticket_events SET reason='altéré'")
        self.db.conn.rollback()
        self.assertEqual(s.board()["orders"][0]["tickets"][0],u)
