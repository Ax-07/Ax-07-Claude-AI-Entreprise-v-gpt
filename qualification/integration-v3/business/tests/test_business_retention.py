import unittest
import sqlite3
from datetime import date
from ai_studio.business.crm import evidence, retention, Conflict
import test_business_crm

class RetentionTest(unittest.TestCase):
    setUp=test_business_crm.CRMTest.setUp

    def test_merge_preserves_and_withdraws_original_proof(self):
        a=self.crm.contact("a@example.invalid")
        b=self.crm.contact("b@example.invalid")
        eid=evidence.record(self.crm,b,1,purpose="fixture",channel="email",basis="consent",evidence_ref="fixture-proof",review_on=date.today().isoformat())
        self.crm.merge(a,1,b,2)
        self.assertEqual(evidence.listing(self.crm,a)[0]["contact_id"],b)
        evidence.withdraw(self.crm,a,2,eid)
        self.assertEqual([r["contact_id"] for r in evidence.listing(self.crm,a)],[b,b])
        self.assertTrue(self.crm.is_suppressed("a@example.invalid"))
        self.assertTrue(self.crm.is_suppressed("b@example.invalid"))
        with self.assertRaises(Conflict): evidence.withdraw(self.crm,a,3,eid)

    def test_retention_restrict_is_append_only_and_dossier_scoped(self):
        a=self.crm.contact("a@example.invalid")
        b=self.crm.contact("b@example.invalid")
        r=retention.decide(self.crm,a,1,"prospection","restreindre","fixture")
        self.assertEqual(r["revision"],2)
        self.assertTrue(self.crm.is_suppressed("a@example.invalid"))
        self.assertFalse(self.crm.is_suppressed("b@example.invalid"))
        self.assertEqual(retention.listing(self.crm,b),[])
        self.assertEqual(retention.dossier(self.crm,a)["authorization"],False)
        with self.assertRaises(ValueError): retention.decide(self.crm,a,2,"prospection","delete","fixture")
        with self.assertRaises(sqlite3.IntegrityError): self.db.run("DELETE FROM crm_retention_reviews")
        self.db.conn.rollback()
        self.assertEqual(len(retention.listing(self.crm,a)),1)
        self.assertEqual(len(self.crm.search()),2)

    def test_reference_cursor_and_bare_edge_not_authority(self):
        from ai_studio.db import iso
        a=self.crm.contact("a@example.invalid")
        b=self.crm.contact("b@example.invalid")
        self.db.run("INSERT INTO crm_identity_edges VALUES (?,?)",("a@example.invalid","b@example.invalid"))
        for i in range(201):
            self.db.run("INSERT INTO inbox(from_addr,body,recorded_at) VALUES (?,?,?)",("a@example.invalid","fixture",iso()))
        self.db.run("INSERT INTO inbox(from_addr,body,recorded_at) VALUES (?,?,?)",("b@example.invalid","foreign",iso()))
        first=evidence.references(self.crm,a)
        self.assertEqual(len(first["messages"]),200)
        second=evidence.references(self.crm,a,message_before=first["next_message_before"])
        self.assertEqual(len(second["messages"]),1)
        self.assertIsNone(second["next_message_before"])
        self.assertNotIn("foreign",str(first))
        with self.assertRaises(ValueError): evidence.references(self.crm,a,message_before=True)
