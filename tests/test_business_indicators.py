import unittest
from ai_studio.business.indicators import summarize
from ai_studio.business.crm import Conflict
import test_business_billing as fixtures

class IndicatorsTest(unittest.TestCase):
    setUp=fixtures.BillingTest.setUp
    prepare=fixtures.BillingTest.prepare
    plan=fixtures.BillingTest.plan
    issue=fixtures.BillingTest.issue
    pay=fixtures.BillingTest.pay

    def test_empty_snapshot_and_no_source_mutation(self):
        with self.assertRaises(ValueError): summarize(self.db)
        self.db.kv_set("crm_demo_initialized","1")
        before=list(self.db.conn.iterdump())
        result=summarize(self.db)
        self.assertEqual(result["finance"]["net_received_cents"],0)
        self.assertIsNone(result["pipeline"]["closed_win_rate_bps"])
        self.assertIsNone(result["commercial"]["accepted_rate_bps"])
        self.assertEqual(result["receipt_months"],[])
        self.assertEqual(list(self.db.conn.iterdump()),before)

    def test_exact_refund_snapshot_and_replay(self):
        b,o=self.prepare()
        d=self.issue(b,self.plan(b,o,0)[0])
        i=self.pay(b,d,358,"indicators-paid")
        b.apply_event(i["id"],b.fixture_event(i["id"],"succeeded"),True)
        v=d["version"]["digest"]
        credit=self.issue(b,b.credit(d["id"],v,120,"Avoir fictif",True))
        r=b.propose_refund(d["id"],v,i["id"],credit["id"],120,"indicators-refund")
        r=b.decide_payment(r["id"],r["revision"],r["digest"],"approve",True)
        pending=summarize(self.db)
        self.assertEqual(pending["finance"]["refund_due_cents"],120)
        event=b.fixture_event(r["id"],"succeeded")
        b.apply_event(r["id"],event,True)
        b.apply_event(r["id"],event,True)
        before=list(self.db.conn.iterdump())
        report=summarize(self.db)
        self.assertEqual(report,summarize(self.db))
        self.assertEqual(report["commercial"]["ordered_cents"],358)
        self.assertEqual(report["commercial"]["quotes"]["converted"],1)
        self.assertEqual(report["commercial"]["accepted_rate_bps"],10000)
        f=report["finance"]
        self.assertEqual([f[k] for k in ("issued_cents","credit_cents","received_cents","refunded_cents","net_received_cents","due_cents","refund_due_cents")],[358,120,358,120,238,0,0])
        self.assertEqual(sum(m["net_received_cents"] for m in report["receipt_months"]),238)
        self.assertEqual(sum(m["receipt_count"] for m in report["receipt_months"]),2)
        self.assertEqual(list(self.db.conn.iterdump()),before)

    def test_divergent_receipt_refused(self):
        b,o=self.prepare()
        d=self.issue(b,self.plan(b,o,0)[0])
        i=self.pay(b,d,358,"indicators-tamper")
        b.apply_event(i["id"],b.fixture_event(i["id"],"succeeded"),True)
        self.db.conn.execute("DROP TRIGGER crm_billing_sales_no_update")
        self.db.conn.execute("UPDATE sales SET amount_cents=357")
        self.db.conn.commit()
        before=list(self.db.conn.iterdump())
        with self.assertRaises(Conflict): summarize(self.db)
        self.assertEqual(list(self.db.conn.iterdump()),before)
