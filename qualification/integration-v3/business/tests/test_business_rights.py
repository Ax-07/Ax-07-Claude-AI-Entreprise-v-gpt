import unittest
import json
from unittest.mock import patch
from ai_studio.business.crm import rights, retention, evidence, Conflict
from ai_studio.db import iso
import test_business_crm

class RightsTest(unittest.TestCase):
    setUp=test_business_crm.CRMTest.setUp

    def test_scoped_pages_and_export_after_merge(self):
        a=self.crm.contact("a@example.invalid")
        b=self.crm.contact("b@example.invalid")
        c=self.crm.contact("c@example.invalid")
        self.crm.merge(a,1,b,1)
        self.crm.suppress("b@example.invalid")
        for email in ("a@example.invalid","b@example.invalid","c@example.invalid"):
            self.db.run("INSERT INTO inbox(from_addr,body,recorded_at) VALUES (?,?,?)",(email,"secret fixture",iso()))
            self.db.add_approval("support",None,"send_email",{"to":email,"body":"secret fixture","attachment":"../secret","attachment_sha256":"a"*64},"fixture")
        self.db.run("UPDATE approvals SET status='executed'")
        first=rights.page(self.crm,a,"messages",size=1)
        second=rights.page(self.crm,a,"messages",after=first["next_after"],size=1)
        self.assertNotEqual(first["rows"][0]["id"],second["rows"][0]["id"])
        self.assertIsNone(second["next_after"])
        out=json.loads(rights.export(self.crm,a))
        self.assertFalse(out["authorization"])
        self.assertEqual(len(out["sections"]["contacts"]),2)
        self.assertEqual(len(out["sections"]["outgoing"]),2)
        self.assertEqual(len(out["sections"]["documents"]),2)
        self.assertEqual(len(out["sections"]["messages"]),2)
        self.assertNotIn("secret",json.dumps(out))
        self.assertNotIn("c@example.invalid",json.dumps(out))
        with patch.object(rights,"MAX_EXPORT_ROWS",1):
            with self.assertRaises(ValueError): rights.export(self.crm,a)

    def test_cursors_and_scope_reject_untrusted_inputs(self):
        a=self.crm.contact("a@example.invalid")
        b=self.crm.contact("b@example.invalid")
        self.db.run("INSERT INTO crm_identity_edges VALUES (?,?)",("a@example.invalid","b@example.invalid"))
        self.assertEqual(len(rights.page(self.crm,a)["rows"]),1)
        for args in ((True,"contacts",0,25),(a,"tasks",0,25),(a,"contacts",True,25),(a,"contacts",0,101)):
            with self.assertRaises(ValueError): rights.page(self.crm,*args)
        with self.assertRaises(Conflict): rights.page(self.crm,999)

    def test_retention_transition_keeps_stop_and_cas(self):
        a=self.crm.contact("a@example.invalid")
        retention.decide(self.crm,a,1,"prospection","restreindre","fixture")
        with self.assertRaises(Conflict): retention.decide(self.crm,a,2,"prospection","conserver","fixture")
        r=retention.decide(self.crm,a,2,"prospection","soumettre_revue","fixture")
        self.assertTrue(r["effective_email_stop"])
        with self.assertRaises(Conflict): retention.decide(self.crm,a,2,"prospection","conserver","stale")
        r=retention.decide(self.crm,a,3,"prospection","conserver","fixture")
        self.assertTrue(r["effective_email_stop"])
        self.assertEqual(len(retention.listing(self.crm,a)),3)
        self.assertEqual(len(self.crm.search()),1)

    def test_reference_scan_continues_after_empty_batch_and_sales_scope(self):
        a=self.crm.contact("a@example.invalid")
        stamp=iso()
        foreign=json.dumps({"to":"foreign@example.invalid","attachment":"fixture","attachment_sha256":"a"*64})
        own=json.dumps({"to":"a@example.invalid","attachment":"fixture","attachment_sha256":"b"*64})
        with self.crm.transaction():
            self.db.conn.executemany("INSERT INTO approvals(agent,action,payload,status,created_at) VALUES ('support','send_email',?,'executed',?)",[(foreign,stamp)]*1000+[(own,stamp)])
            self.db.conn.executemany("INSERT INTO sales(id,created_at,amount,currency,customer_email,livemode,recorded_at,payment_link) VALUES (?,?,1,'EUR',?,0,?,?)",
                [("sale-a",stamp,"a@example.invalid",stamp,"secret-link"),("sale-b",stamp,"foreign@example.invalid",stamp,"secret-link")])
        p=rights.page(self.crm,a,"documents")
        self.assertEqual(p["rows"],[])
        self.assertIsNotNone(p["next_after"])
        p=rights.page(self.crm,a,"documents",after=p["next_after"])
        self.assertEqual([r["sha256"] for r in p["rows"]],["b"*64])
        self.assertIsNone(p["next_after"])
        sales=rights.page(self.crm,a,"sales")["rows"]
        self.assertEqual([r["id"] for r in sales],["sale-a"])
        self.assertNotIn("secret-link",str(sales))
