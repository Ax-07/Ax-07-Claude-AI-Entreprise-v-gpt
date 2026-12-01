import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from ai_studio import prospects, approvals
from ai_studio.business.crm import CRM, Conflict
from ai_studio.business.demo import demo
from ai_studio.db import DB
import test_business_crm
import sqlite3

class B2Test(unittest.TestCase):
    setUp = test_business_crm.CRMTest.setUp

    def test_legacy_reimport_and_raw_status(self):
        self.crm.suppress("stop@example.invalid")
        prospects.save(self.db,"stop@example.invalid","fixture")
        self.assertEqual(prospects.get(self.db,"stop@example.invalid")["status"],"stop")
        self.assertFalse(prospects.set_status(self.db,"stop@example.invalid","client"))
        self.db.run("UPDATE prospects SET status='nouveau' WHERE email=?",("stop@example.invalid",))
        self.assertEqual(prospects.get(self.db,"stop@example.invalid")["status"],"stop")
        self.assertTrue(prospects.check_send(self.db,"stop@example.invalid",""))
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.run("DELETE FROM crm_suppressions")
        self.db.conn.rollback()

    def test_unknown_stop(self):
        self.assertEqual(prospects.on_reply(self.db,"unknown@example.invalid","STOP"),"stop")
        self.assertTrue(self.crm.is_suppressed("unknown@example.invalid"))

    def test_csv_atomic_and_formula(self):
        header=b"email,name,source,opposed\n"
        with self.assertRaises(Conflict):
            self.crm.import_csv(header+b"a@example.invalid,A,fixture,0\na@example.invalid,B,fixture,0\n")
        self.assertEqual(self.crm.search(),[])
        with self.assertRaises(ValueError):
            self.crm.import_csv(header+b"a@example.invalid,=1+1,fixture,0\n")
        self.assertEqual(self.crm.import_csv(header+b"a@example.invalid,A,fixture,1\n"),1)
        self.assertTrue(self.crm.is_suppressed("a@example.invalid"))
        self.crm.contact("b@example.invalid","=1+1")
        self.assertIn(b"'=1+1",self.crm.export_csv())

    def test_merge_tags_and_future_stop(self):
        a=self.crm.contact("a@example.invalid")
        b=self.crm.contact("b@example.invalid")
        self.crm.tags(a,1,["Lead"])
        self.crm.tags(b,1,["VIP"])
        self.crm.merge(a,2,b,2)
        self.assertEqual(len(self.crm.segment("vip")),1)
        self.assertEqual(len(self.crm.history(b)),3)
        self.crm.suppress("b@example.invalid")
        self.assertTrue(self.crm.is_suppressed("a@example.invalid"))
        prospects.save(self.db,"a@example.invalid","fixture")
        self.assertEqual(prospects.get(self.db,"a@example.invalid")["status"],"stop")
        with self.assertRaises(Conflict):
            self.crm.merge(a,2,b,2)

    def test_concurrent_merge(self):
        a=self.crm.contact("a@example.invalid")
        b=self.crm.contact("b@example.invalid")
        c=self.crm.contact("c@example.invalid")
        def attempt(target):
            db=DB(self.path)
            try:
                try:
                    CRM(db).merge(target,1,b,1)
                    return True
                except Conflict:
                    return False
            finally:
                db.conn.close()
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(attempt,[a,c])),[False,True])

    def test_pending_email_refused(self):
        email="stop@example.invalid"
        payload={"to":email,"subject":"Demo","body":"Demo"}
        aid=self.db.add_approval("support",None,"send_email",payload,"fixture")
        self.crm.suppress(email)
        with patch.dict(approvals.EXECUTORS,{"send_email":lambda *a: self.fail("Transport reached")}):
            self.assertEqual(approvals.execute(None,self.db,aid,"send_email",payload)[0],"error")

    def test_demo_isolated(self):
        self.crm.contact("other@example.invalid")
        with patch("socket.create_connection",side_effect=AssertionError("network")), demo() as crm:
            self.assertEqual([r["email"] for r in crm.search()],["demo@example.invalid"])
            crm.suppress("demo@example.invalid")
        self.assertFalse(self.crm.is_suppressed("demo@example.invalid"))
        with demo() as crm:
            self.assertFalse(crm.is_suppressed("demo@example.invalid"))

    def test_merge_preexisting_stop_and_chain(self):
        a=self.crm.contact("a@example.invalid")
        b=self.crm.contact("b@example.invalid")
        c=self.crm.contact("c@example.invalid")
        self.crm.suppress("b@example.invalid")
        self.crm.merge(a,1,b,1)
        self.crm.merge(c,1,a,2)
        for email in ("a@example.invalid","b@example.invalid","c@example.invalid"):
            self.assertTrue(self.crm.is_suppressed(email))
            prospects.save(self.db,email,"fixture")
            self.assertEqual(prospects.get(self.db,email)["status"],"stop")

    def test_csv_cannot_clear_opposition(self):
        self.crm.suppress("future@example.invalid")
        self.crm.import_csv(b"email,name,source,opposed\nfuture@example.invalid,Demo,fixture,0\n")
        self.assertTrue(self.crm.is_suppressed("future@example.invalid"))
        self.assertIn(b'"1"', self.crm.export_csv())

    def test_smtp_guard_no_connection(self):
        from types import SimpleNamespace
        cfg=SimpleNamespace(db_path=self.path)
        self.crm.suppress("blocked@example.invalid")
        with patch.object(approvals.smtplib,"SMTP") as smtp, patch.object(approvals.smtplib,"SMTP_SSL") as ssl:
            with self.assertRaises(ValueError):
                approvals.send_email(cfg,{"to":"blocked@example.invalid"})
            smtp.assert_not_called()
            ssl.assert_not_called()

    def test_smtp_multiple_recipient_refused_before_connection(self):
        from types import SimpleNamespace
        cfg=SimpleNamespace(db_path=self.path)
        self.crm.suppress("blocked@example.invalid")
        for value in ("other@example.invalid, blocked@example.invalid", "Demo <blocked@example.invalid>", "other@example.invalid\n"):
            with patch.object(approvals.smtplib,"SMTP") as smtp, patch.object(approvals.smtplib,"SMTP_SSL") as ssl:
                with self.assertRaises(ValueError):
                    approvals.send_email(cfg,{"to":value})
                smtp.assert_not_called()
                ssl.assert_not_called()

    def test_link_later_legacy_preserves_crm(self):
        cid=self.crm.contact("same@example.invalid","CRM name")
        pid,_=prospects.save(self.db,"same@example.invalid","fixture",name="Legacy name")
        self.assertEqual(self.crm.project_legacy(),0)
        row=self.crm.search()[0]
        self.assertEqual((row["id"],row["legacy_prospect_id"],row["name"],row["revision"]),(cid,pid,"CRM name",2))
        self.assertEqual(self.crm.project_legacy(),0)
        self.assertEqual(len(self.crm.history(cid)),2)
