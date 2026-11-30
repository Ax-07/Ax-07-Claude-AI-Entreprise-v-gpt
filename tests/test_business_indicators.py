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

    def test_period_boundaries_and_negative_delta(self):
        from datetime import date,timedelta
        from unittest.mock import patch
        today=date.today()
        earlier=(today-timedelta(days=2)).isoformat()+"T12:00:00+00:00"
        with patch("ai_studio.business.commercial.iso",return_value=earlier):
            b,o=self.prepare()
        d=self.issue(b,self.plan(b,o,0)[0])
        i=self.pay(b,d,358,"period-paid")
        with patch("ai_studio.commerce.iso",return_value=earlier):
            b.apply_event(i["id"],b.fixture_event(i["id"],"succeeded"),True)
        v=d["version"]["digest"]
        credit=self.issue(b,b.credit(d["id"],v,120,"Avoir fictif",True))
        r=b.propose_refund(d["id"],v,i["id"],credit["id"],120,"period-refund")
        r=b.decide_payment(r["id"],r["revision"],r["digest"],"approve",True)
        b.apply_event(r["id"],b.fixture_event(r["id"],"succeeded"),True)
        result=summarize(self.db,(today-timedelta(days=1)).isoformat(),today.isoformat())
        p=result["periods"]
        self.assertEqual(p["current"]["flow"]["net_received_cents"],-120)
        self.assertEqual(p["previous"]["flow"]["net_received_cents"],358)
        self.assertEqual(p["delta"]["net_received_cents"],-478)
        self.assertEqual(p["current"]["flow"]["orders"],0)
        self.assertEqual(p["previous"]["flow"]["orders"],1)
        self.assertEqual(result["finance"]["net_received_cents"],238)
        self.assertEqual(result["quote_cohorts"][0]["converted"],1)
        self.assertEqual(result["offers"],[])
        for a,z in ((today.isoformat(),"bad"),("2000-01-01",today.isoformat()),(today.isoformat(),(today+timedelta(days=1)).isoformat()),(None,today.isoformat())):
            with self.assertRaises(ValueError): summarize(self.db,a,z)

    def test_offer_estimates_and_unknown_costs(self):
        import test_business_commercial as commercial
        from ai_studio.business.billing import Billing
        c,cid=commercial.CommercialTest.prepare(self)
        item=commercial.CommercialTest.approved(self,c,cost_cents=20)
        line={"offer_id":item["offer_id"],"version_id":item["current_version"]["id"],"quantity":3,"discount_bps":1000}
        fields=commercial.quote(line["offer_id"],line["version_id"],lines=[line,line],fee_cost_cents=10)
        q=c.save_quote(cid,1,fields)
        q=commercial.CommercialTest.accept(self,c,q)
        o=c.convert(q["id"],q["revision"],q["version"]["digest"],True)
        report=summarize(self.db)
        self.assertEqual(sum(x["total_cents"] for x in report["offers"]),o["total_cents"])
        row=report["offers"][0]
        self.assertEqual((row["orders"],row["quantity"],row["estimated_cost_cents"]),(1,6,120))
        self.assertEqual(report["profitability"]["estimated_cost_cents"],130)
        self.assertIsNone(report["profitability"]["realized_cost_eur_cents"])
        fields.pop("fee_cost_cents")
        q=c.save_quote(cid,1,fields)
        q=commercial.CommercialTest.accept(self,c,q)
        c.convert(q["id"],q["revision"],q["version"]["digest"],True)
        report=summarize(self.db)
        self.assertIsNone(report["profitability"]["estimated_margin_cents"])
        self.assertEqual(report["profitability"]["unknown_components"],1)

    def test_aggregate_exports(self):
        import base64,csv,io,json
        from ai_studio.business.indicator_export import export_report
        b,o=self.prepare()
        report=summarize(self.db)
        for fmt in ("csv","json"):
            raw=base64.b64decode(export_report(report,fmt)["data"])
            self.assertNotIn(b"demo@example.invalid",raw)
            if fmt=="json": self.assertEqual(json.loads(raw),report)
            else:
                rows={x["metric"]:x["value"] for x in csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))}
                self.assertEqual(rows["commercial.ordered_cents"],"358")
                self.assertEqual(rows["periods.current.flow.ordered_cents"],"358")
                self.assertEqual(rows["profitability.realized_cost_eur_cents"],"")
        raw=base64.b64decode(export_report({**report,"fixture":"=1+1","negative":-3},"csv")["data"]).decode("utf-8-sig")
        self.assertIn("fixture,'=1+1",raw)
        self.assertIn("negative,-3",raw)
        with self.assertRaises(ValueError): export_report(report,"xlsx")

    def test_order_cohort_receivables_and_quality_current(self):
        from ai_studio.business import deliverable_review
        b,o=self.prepare()
        d=self.issue(b,self.plan(b,o,0)[0])
        i=self.pay(b,d,100,"cohort-paid")
        b.apply_event(i["id"],b.fixture_event(i["id"],"succeeded"),True)
        report=summarize(self.db)
        self.assertEqual(len(report["order_cohorts"]),1)
        c=report["order_cohorts"][0]
        self.assertEqual((c["orders"],c["ordered_cents"],c["net_received_cents"],c["due_cents"]),(1,358,100,258))
        self.assertEqual(report["receivable_ageing"][0]["due_cents"],258)
        self.assertEqual(report["quality"]["without_review"],1)
        draft=deliverable_review.submit(b.c,o["id"],0,"Fixture","Un document fictif.")
        report=summarize(self.db)
        self.assertEqual(report["quality"]["pending"],1)
        deliverable_review.decide(b.c,o["id"],draft["id"],draft["digest"],"reject","À revoir",True)
        report=summarize(self.db)
        self.assertEqual(report["quality"]["rejected"],1)
        self.assertIsNone(report["availability"]["customer_satisfaction_bps"])
        self.assertIsNone(report["availability"]["acquisition_cost_eur_cents"])

    def test_ageing_disjoint_boundaries(self):
        from datetime import date,timedelta
        from ai_studio.business.indicator_current import ageing
        today=date(2026,6,30)
        docs=[]
        for i,days in enumerate((-1,0,1,30,31,60,61,90,91),1):
            docs.append({"balance":{"due_cents":i},"version":{"data":{"due_on":(today-timedelta(days=days)).isoformat()}}})
        docs.append({"balance":None})
        rows=ageing(docs,today.isoformat(),45)
        self.assertEqual([x["due_cents"] for x in rows],[1,2,7,11,15,9])
        self.assertEqual([x["count"] for x in rows],[1,1,2,2,2,1])
        with self.assertRaises(Conflict): ageing(docs,today.isoformat(),44)
