import unittest
import sqlite3
from datetime import date,timedelta
from ai_studio.business.commercial import Commercial
from ai_studio.business import deliverable_review,quote_pdf
from ai_studio.business.crm import CRM,Conflict
from ai_studio.business.pipeline import Pipeline
from ai_studio.db import DB
from test_business_commercial import offer,quote
from test_business_pipeline import fixture
import test_business_crm

def extended_offer(**kw):
    return offer(cost_cents=60,
        variants=[{"code":"PLUS","name":"Variante plus","price_cents":200,"cost_cents":100}],
        options=[{"code":"EXTRA","name":"Option extra","price_cents":50,"cost_cents":20}],
        promotions=[{"code":"DEMO10","discount_bps":1000,"start_on":"2000-01-01","end_on":"2099-12-31"},
                    {"code":"EXPIRED","discount_bps":2000,"start_on":"2000-01-01","end_on":"2000-12-31"}],**kw)

class ExtendedCommercialTest(unittest.TestCase):
    setUp=test_business_crm.CRMTest.setUp
    def prepare(self):
        cid=self.crm.contact("demo@example.invalid","Client fictif")
        self.db.kv_set("crm_demo_initialized","1")
        return Commercial(self.db,self.crm),cid

    def approved(self,c):
        p=c.propose_offer("EXTENDED",extended_offer())
        return c.decide_offer(p["offer_id"],p["revision"],p["pending_version"]["digest"],"approve",True)

    def line(self,i,**kw):
        return {"offer_id":i["offer_id"],"version_id":i["current_version"]["id"],"quantity":2,
                "discount_bps":0,"variant":"PLUS","options":["EXTRA"],"promotion":"DEMO10",**kw}

    def draft(self,c,cid,i,**kw):
        return c.save_quote(cid,1,quote(i["offer_id"],i["current_version"]["id"],
                **{"lines":[self.line(i)],"fee_cents":0,"fee_tax_bps":0,**kw}))

    def convert(self,c,cid,i):
        q=self.draft(c,cid,i)
        for action in ("submit","validate","accept"):
            q=c.decide_quote(q["id"],q["revision"],q["version"]["digest"],action,True)
        return c.convert(q["id"],q["revision"],q["version"]["digest"],True)

    def test_variant_options_promotion_margin_and_frozen_pdf(self):
        c,cid=self.prepare();i=self.approved(c);q=self.draft(c,cid,i)
        d=q["version"]["data"]
        self.assertEqual((d["net_cents"],d["tax_cents"],d["total_cents"]),(450,90,540))
        self.assertEqual((d["estimated_cost_cents"],d["estimated_margin_cents"],d["margin_bps"]),(240,210,4667))
        self.assertEqual(d["lines"][0]["unit_cents"],250)
        html=quote_pdf.document(q["number"],1,d)
        for value in ("Variante plus","Option extra","DEMO10","5,40 EUR"): self.assertIn(value,html)
        self.assertNotIn("estimated_cost",html);self.assertNotIn("Marge prévisionnelle",html)
        p=c.propose_offer(None,offer(price_cents=999),i["offer_id"],i["revision"])
        c.decide_offer(i["offer_id"],p["revision"],p["pending_version"]["digest"],"approve",True)
        self.assertEqual(c.quote(q["id"])["version"],q["version"])

    def test_strict_selection_and_unknown_costs(self):
        c,cid=self.prepare();i=self.approved(c)
        for changes in ({"variant":"UNKNOWN"},{"options":["EXTRA","EXTRA"]},{"options":["UNKNOWN"]},
                        {"promotion":"EXPIRED"},{"discount_bps":100},{"promotion":[]},{"options":[{}]}):
            with self.assertRaises((ValueError,Conflict)):
                self.draft(c,cid,i,lines=[self.line(i,**changes)])
        self.assertEqual(c.board()["quotes"],[])
        with self.assertRaises(ValueError):
            c.propose_offer("BAD",offer(variants=[{"code":"X","name":"X","price_cents":True,"cost_cents":0}]))
        p=c.propose_offer("UNKNOWN",offer())
        i=c.decide_offer(p["offer_id"],p["revision"],p["pending_version"]["digest"],"approve",True)
        q=c.save_quote(cid,1,quote(i["offer_id"],i["current_version"]["id"]))
        self.assertIsNone(q["version"]["data"]["estimated_margin_cents"])
        self.assertEqual(self.db.one("SELECT count(*) FROM sales")[0],0)

    def test_duplicate_is_unapproved_and_independent(self):
        c,cid=self.prepare();i=self.approved(c);v=i["current_version"]
        with self.assertRaises(ValueError): c.duplicate_offer(i["offer_id"],i["revision"],v["digest"],"COPY",False)
        copy=c.duplicate_offer(i["offer_id"],i["revision"],v["digest"],"COPY",True)
        self.assertNotEqual(copy["offer_id"],i["offer_id"])
        self.assertIsNone(copy["current_version"])
        self.assertEqual(copy["pending_version"]["data"],v["data"])
        with self.assertRaises(Conflict): c.duplicate_offer(i["offer_id"],i["revision"],v["digest"],"COPY",True)
        self.assertEqual(c.item(i["offer_id"]),i)
        self.assertIn("duplicated_from_",str(c.history("offer",copy["offer_id"])))

    def test_opportunity_scope_revision_and_no_transition(self):
        c,cid=self.prepare();i=self.approved(c);p=Pipeline(self.crm)
        oid=p.create(cid,1,1,fixture())
        other=self.crm.contact("foreign@example.invalid")
        foreign=p.create(other,1,1,fixture())
        with self.assertRaises(Conflict): self.draft(c,cid,i,opportunity={"id":foreign,"revision":1})
        with self.assertRaises(Conflict): self.draft(c,cid,i,opportunity={"id":oid,"revision":2})
        q=self.draft(c,cid,i,opportunity={"id":oid,"revision":1})
        self.assertEqual(q["version"]["data"]["opportunity"]["id"],oid)
        p.move(oid,1,2,1)
        self.assertEqual(c.quote(q["id"])["version"],q["version"])
        for action in ("submit","validate","accept"):
            q=c.decide_quote(q["id"],q["revision"],q["version"]["digest"],action,True)
        order=c.convert(q["id"],q["revision"],q["version"]["digest"],True)
        self.assertEqual(order["opportunity"]["id"],oid)
        self.assertEqual(p.snapshot(oid)["revision"],2)
        self.assertEqual(p.snapshot(oid)["stage_id"],2)

    def test_deliverable_quality_decisions_and_restore(self):
        from ai_studio.business.restore_guard import check
        c,cid=self.prepare();i=self.approved(c);o=self.convert(c,cid,i);oid=o["id"]
        bad=deliverable_review.submit(c,oid,0,"Brouillon","TODO")
        self.assertTrue(bad["data"]["report"]["errors"])
        with self.assertRaises(Conflict): deliverable_review.decide(c,oid,bad["id"],bad["digest"],"approve","Fixture",True)
        with self.assertRaises(Conflict): deliverable_review.submit(c,oid,1,"Suivant","Fixture")
        deliverable_review.decide(c,oid,bad["id"],bad["digest"],"reject","Erreur",True)
        saved=self.path.with_name("quality.sqlite");dest=sqlite3.connect(saved)
        try: self.db.conn.backup(dest)
        finally: dest.close()
        check(self.path,saved)
        good=deliverable_review.submit(c,oid,1,"Version corrigée","# Rapport fictif\n## Résultat\nContenu vérifié.")
        with self.assertRaises(Conflict): deliverable_review.decide(c,oid,good["id"],"0"*64,"approve","Fixture",True)
        result=deliverable_review.decide(c,oid,good["id"],good["digest"],"approve","Fixture",True)
        self.assertEqual(result["decision"]["verdict"],"approve")
        with self.assertRaises(Conflict): deliverable_review.decide(c,oid,good["id"],good["digest"],"approve","Rejeu",True)
        self.assertEqual(c.mission(oid)["status"],"paused")
        with self.assertRaises(ValueError): check(self.path,saved)
        with self.assertRaises(sqlite3.IntegrityError): self.db.run("DELETE FROM crm_demo_deliverables")
        self.db.conn.rollback()
        reopened=DB(self.path)
        try:
            self.assertEqual(deliverable_review.read(Commercial(reopened,CRM(reopened)),oid,good["id"]),result)
        finally: reopened.conn.close()
        for table in ("sales","tasks","costs","approvals"):
            self.assertEqual(self.db.one("SELECT count(*) FROM "+table)[0],0)
