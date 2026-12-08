import sqlite3
import unittest
from ai_studio.business.support import Support
from ai_studio.business.crm import Conflict
from ai_studio.business import deliverable_review
from ai_studio.business.restore_guard import check
import test_business_crm
import test_business_commercial as fixtures

class SupportTest(unittest.TestCase):
    setUp=test_business_crm.CRMTest.setUp

    def prepare(self):
        c,cid=fixtures.CommercialTest.prepare(self)
        i=fixtures.CommercialTest.approved(self,c)
        q=fixtures.CommercialTest.draft(self,c,cid,i)
        q=fixtures.CommercialTest.accept(self,c,q)
        return c,c.convert(q["id"],q["revision"],q["version"]["digest"],True)

    def ready(self):
        b,o=self.prepare()
        review=deliverable_review.submit(b,o["id"],0,"Livrable fictif","# Rapport fictif\n## Résultat\nContenu vérifié.")
        deliverable_review.decide(b,o["id"],review["id"],review["digest"],"approve","Qualité vérifiée",True)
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

    def test_unapproved_or_nonlatest_delivery_refused(self):
        b,o=self.prepare()
        r=deliverable_review.submit(b,o["id"],0,"Livrable fictif","# Rapport fictif\n## Résultat\nContenu vérifié.")
        s=Support(self.db,self.crm)
        with self.assertRaises(Conflict): s.deliver(o["id"],o["digest"],r["id"],r["digest"],True)
        deliverable_review.decide(b,o["id"],r["id"],r["digest"],"approve","Qualité vérifiée",True)
        deliverable_review.submit(b,o["id"],1,"Version suivante","# Rapport fictif\n## Résultat\nAutre contenu.")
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

    def test_redelivery_and_feedback_amendment_chain(self):
        s,o,r=self.ready()
        d=s.deliver(o["id"],o["digest"],r["id"],r["digest"],True)
        feedback=s.feedback(d["id"],d["digest"],False,"Premier retour",True)
        x=s.revise(o["id"],0,feedback["digest"],"feedback",{"satisfied":True,"note":"Retour rectifié","reason":"Erreur de saisie"},True)
        self.assertEqual(x["revision"],1)
        self.assertTrue(x["feedback"]["satisfied"])
        self.assertEqual(s.board()["orders"][0]["tickets"][0]["state"],"open")
        with self.assertRaises(Conflict): s.revise(o["id"],0,feedback["digest"],"feedback",{"satisfied":False,"note":"Périmé","reason":"Périmé"},True)
        r2=deliverable_review.submit(s.c,o["id"],1,"Version corrigée","# Rapport fictif\n## Résultat\nContenu corrigé.")
        payload={"deliverable_id":r2["id"],"deliverable_digest":r2["digest"],"reason":"Correction"}
        with self.assertRaises(Conflict): s.revise(o["id"],1,x["digest"],"redelivery",payload,True)
        deliverable_review.decide(s.c,o["id"],r2["id"],r2["digest"],"approve","Qualité vérifiée",True)
        y=s.revise(o["id"],1,x["digest"],"redelivery",payload,True)
        self.assertEqual(y["delivery"]["deliverable_id"],r2["id"])
        self.assertIsNone(y["feedback"])
        z=s.revise(o["id"],2,y["digest"],"feedback",{"satisfied":False,"note":"Autre problème fictif","reason":"Retour après correction"},True)
        self.assertEqual(z["revision"],3)
        self.assertEqual(len(s.board()["orders"][0]["tickets"]),2)
        self.assertEqual(s.board()["orders"][0]["feedback"],feedback)
        for table in ("tasks","costs","approvals"):
            self.assertEqual(self.db.one("SELECT count(*) FROM "+table)[0],0)

    def test_amendment_restore_and_immutable_history(self):
        s,o,r=self.ready()
        d=s.deliver(o["id"],o["digest"],r["id"],r["digest"],True)
        f=s.feedback(d["id"],d["digest"],True,"Retour initial",True)
        saved=self.path.parent/"before-amendment.db"
        dest=sqlite3.connect(saved)
        try:self.db.conn.backup(dest)
        finally:dest.close()
        check(self.path,saved)
        s.revise(o["id"],0,f["digest"],"feedback",{"satisfied":False,"note":"Rectification","reason":"Erreur"},True)
        with self.assertRaises(ValueError): check(self.path,saved)
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.conn.execute("DELETE FROM crm_support_revisions")
        self.db.conn.rollback()
        self.assertEqual(s.board()["orders"][0]["current"]["revision"],1)

    def test_concurrent_amendment_compare_and_swap(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from ai_studio.db import DB
        from ai_studio.business.crm import CRM
        s,o,r=self.ready()
        d=s.deliver(o["id"],o["digest"],r["id"],r["digest"],True)
        feedback=s.feedback(d["id"],d["digest"],True,"Retour initial",True)
        barrier=Barrier(2)
        def attempt(note):
            db=DB(self.path)
            try:
                worker=Support(db,CRM(db))
                barrier.wait(timeout=20)
                try:
                    worker.revise(o["id"],0,feedback["digest"],"feedback",{"satisfied":False,"note":note,"reason":"Rectification concurrente"},True)
                    return "accepted"
                except Conflict:
                    return "stale"
            finally: db.conn.close()
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes=list(pool.map(attempt,("A","B")))
        self.assertCountEqual(outcomes,["accepted","stale"])
        current=s.board()["orders"][0]
        self.assertEqual(current["current"]["revision"],1)
        self.assertEqual(len(current["tickets"]),1)
        self.assertEqual(self.db.one("SELECT count(*) FROM crm_support_revisions")[0],1)
        self.assertEqual(self.db.one("SELECT count(*) FROM crm_support_feedback")[0],1)
        self.assertEqual(self.db.one("SELECT count(*) FROM sales")[0],0)
