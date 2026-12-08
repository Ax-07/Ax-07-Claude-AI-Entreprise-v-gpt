import unittest
import sqlite3
from datetime import date
from ai_studio.business.crm import evidence, Conflict
from ai_studio.db import iso
import test_business_crm

class EvidenceTest(unittest.TestCase):
    setUp=test_business_crm.CRMTest.setUp

    def test_record_review_withdraw_no_permission(self):
        cid=self.crm.contact("a@example.invalid")
        eid=evidence.record(self.crm,cid,1,purpose="fixture",channel="email",basis="consent",evidence_ref="fixture-ref",review_on=date.today().isoformat())
        self.assertEqual(len(evidence.review_queue(self.crm)),1)
        self.assertFalse(self.crm.is_suppressed("a@example.invalid"))
        evidence.withdraw(self.crm,cid,2,eid)
        self.assertTrue(self.crm.is_suppressed("a@example.invalid"))
        self.assertEqual(len(evidence.listing(self.crm,cid)),2)
        self.assertEqual(evidence.review_queue(self.crm),[])
        with self.assertRaises(Conflict): evidence.withdraw(self.crm,cid,3,eid)
        with self.assertRaises(sqlite3.IntegrityError): self.db.run("DELETE FROM crm_legal_evidence")
        self.db.conn.rollback()
        self.assertEqual(self.db.one("SELECT count(*) FROM approvals")[0],0)

    def test_references_only_matching_existing_records(self):
        a=self.crm.contact("a@example.invalid")
        b=self.crm.contact("b@example.invalid")
        self.crm.merge(a,1,b,1)
        for email in ("a@example.invalid","b@example.invalid","other@example.invalid"):
            self.db.run("INSERT INTO inbox(from_addr,body,recorded_at) VALUES (?,?,?)",(email,"secret fixture",iso()))
        aid=self.db.add_approval("support",None,"send_email",{"to":"b@example.invalid","attachment":"../secret","attachment_sha256":"a"*64},"fixture")
        self.db.run("UPDATE approvals SET status='executed' WHERE id=?",(aid,))
        r=evidence.references(self.crm,a)
        self.assertEqual(len(r["messages"]),2)
        self.assertEqual(r["documents"][0]["approval_id"],aid)
        self.assertNotIn("secret",str(r))
        self.assertNotIn("body",str(r))
        with self.assertRaises(ValueError): evidence.references(self.crm,True)
