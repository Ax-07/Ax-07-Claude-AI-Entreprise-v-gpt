import sqlite3
import unittest
from ai_studio.business.marketing import Marketing
from ai_studio.business.crm import Conflict
from ai_studio.business.restore_guard import check
import test_business_crm as fixtures

class MarketingTest(unittest.TestCase):
    setUp=fixtures.CRMTest.setUp
    def setup_marketing(self):
        self.db.kv_set("crm_demo_initialized","1")
        return Marketing(self.db,self.crm)
    def brand(self,s):
        return s.save("brand","brand-demo",0,None,"draft",{"name":"Marque fictive","positioning":"Service fictif","tone":"Clair","language":"fr"},True)
    def change(self,s,kind,row,state,data=None):
        return s.save(kind,row["entity_key"],row["revision"],row["digest"],state,row["data"] if data is None else data,True)
    def campaign(self,s,b):
        return s.save("campaign","campaign-demo",0,None,"draft",{"name":"Campagne fictive","objective":"Préparer un brief","channel":"email","start_on":"2026-11-01","end_on":"2026-12-31","segment_tag":"demo","brand_key":b["entity_key"],"brand_revision":b["revision"],"brand_digest":b["digest"]},True)
    def item(self,s,c,day="2026-12-01"):
        return s.save("item","item-demo",0,None,"draft",{"title":"Article fictif","brief":"Préparation locale","planned_on":day,"campaign_key":c["entity_key"],"campaign_revision":c["revision"],"campaign_digest":c["digest"]},True)

    def test_exact_versions_and_reference_invalidation(self):
        with self.assertRaises(ValueError): Marketing(self.db,self.crm)
        s=self.setup_marketing();b=self.brand(s)
        c=self.campaign(s,b)
        with self.assertRaises(Conflict):self.change(s,"campaign",c,"prepared")
        p=self.change(s,"brand",b,"prepared")
        with self.assertRaises(Conflict):self.change(s,"brand",b,"prepared")
        self.assertFalse(s.board()["campaigns"][0]["references_current"])
        c=self.change(s,"campaign",c,"draft",{**c["data"],"brand_revision":p["revision"],"brand_digest":p["digest"]})
        c=self.change(s,"campaign",c,"prepared")
        a=self.item(s,c)
        a=self.change(s,"item",a,"prepared")
        self.assertEqual(len(s.history("item",a["entity_key"])["versions"]),2)
        self.change(s,"brand",p,"archived")
        self.assertFalse(s.board()["items"][0]["references_current"])
        self.assertFalse(s.board()["authorization"])
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.conn.execute("UPDATE crm_marketing_brands SET state='draft'")
        self.db.conn.rollback()

    def test_segment_suppression_and_no_effects(self):
        s=self.setup_marketing()
        for email in ("a@example.invalid","b@example.invalid"):
            cid=self.crm.contact(email,"Fictif")
            self.crm.tags(cid,1,["demo"])
        self.crm.suppress("b@example.invalid")
        b=self.change(s,"brand",self.brand(s),"prepared");c=self.campaign(s,b)
        audience=s.board()["campaigns"][0]["audience"]
        self.assertEqual((audience["sample_count"],audience["excluded_count"],audience["not_excluded_count"]),(2,1,1))
        self.assertFalse(audience["authorization"])
        self.assertNotIn("a@example.invalid",str(s.board()))
        self.change(s,"campaign",c,"prepared")
        for table in ("sales","tasks","costs","approvals","objectives"):
            self.assertEqual(self.db.one("SELECT count(*) FROM "+table)[0],0)

    def test_calendar_bounds_and_restore_guard(self):
        s=self.setup_marketing();b=self.change(s,"brand",self.brand(s),"prepared")
        c=self.change(s,"campaign",self.campaign(s,b),"prepared")
        with self.assertRaises(Conflict):self.item(s,c,"2027-01-01")
        with self.assertRaises(ValueError):s.save("item","item-demo",0,None,"draft",{},False)
        saved=self.path.parent/"marketing-before.db"
        dest=sqlite3.connect(saved)
        try:self.db.conn.backup(dest)
        finally:dest.close()
        check(self.path,saved)
        row=self.item(s,c)
        self.assertEqual(s.board()["items"][0]["data"]["planned_on"],"2026-12-01")
        with self.assertRaises(ValueError):check(self.path,saved)
        self.assertEqual(s.history("item",row["entity_key"])["versions"][0]["digest"],row["digest"])

    def test_exhaustive_segment_and_declared_evidence(self):
        from datetime import date,timedelta
        from ai_studio.business.crm import evidence
        s=self.setup_marketing()
        ids=[]
        for i in range(205):
            cid=self.crm.contact("m"+str(i)+"@example.invalid","Fictif")
            self.crm.tags(cid,1,["demo"]);ids.append(cid)
        deadline=(date.today()+timedelta(days=10)).isoformat()
        eid=evidence.record(self.crm,ids[-1],2,purpose="marketing",channel="email",basis="consent",evidence_ref="fixture",review_on=deadline)
        evidence.record(self.crm,ids[-2],2,purpose="autre",channel="email",basis="consent",evidence_ref="fixture",review_on=deadline)
        self.crm.suppress("m0@example.invalid")
        b=self.change(s,"brand",self.brand(s),"prepared");c=self.campaign(s,b)
        a=s.board()["campaigns"][0]["audience"]
        self.assertEqual((a["sample_count"],a["excluded_count"],a["not_excluded_count"],a["declared_evidence_count"]),(205,1,204,1))
        self.assertTrue(a["complete"]);self.assertFalse(a["authorization"])
        self.assertEqual(a["without_current_evidence_count"],203)
        self.assertNotIn("@example.invalid",str(a))
        evidence.withdraw(self.crm,ids[-1],3,eid)
        a=s.board()["campaigns"][0]["audience"]
        self.assertEqual((a["excluded_count"],a["declared_evidence_count"]),(2,0))

    def test_other_channels_never_inherit_email_evidence(self):
        from datetime import date,timedelta
        from ai_studio.business.crm import evidence
        s=self.setup_marketing()
        cid=self.crm.contact("channel@example.invalid","Fictif")
        self.crm.tags(cid,1,["demo"])
        deadline=(date.today()+timedelta(days=10)).isoformat()
        evidence.record(self.crm,cid,2,purpose="marketing",channel="email",basis="consent",evidence_ref="fixture",review_on=deadline)
        evidence.record(self.crm,cid,3,purpose="marketing",channel="telephone",basis="consent",evidence_ref="fixture",review_on=deadline)
        evidence.record(self.crm,cid,4,purpose="marketing",channel="contract",basis="contract",evidence_ref="fixture",review_on=deadline)
        b=self.change(s,"brand",self.brand(s),"prepared")
        first=self.campaign(s,b)
        for channel in ("video","web","social"):
            s.save("campaign","campaign-"+channel,0,None,"draft",{**first["data"],"channel":channel},True)
        before=list(self.db.conn.iterdump())
        data={x["data"]["channel"]:x["audience"] for x in s.board()["campaigns"]}
        self.assertEqual(set(data),{"email","video","web","social"})
        self.assertEqual(data["email"]["evidence_status"],"declared_only")
        self.assertEqual(data["email"]["declared_evidence_count"],1)
        for channel in ("video","web","social"):
            a=data[channel]
            self.assertEqual(a["evidence_status"],"unsupported_channel")
            self.assertEqual((a["sample_count"],a["not_excluded_count"],a["declared_evidence_count"],a["without_current_evidence_count"]),(1,1,0,1))
            self.assertFalse(a["authorization"])
            self.assertNotIn("@example.invalid",str(a))
        self.assertEqual(list(self.db.conn.iterdump()),before)
        for table in ("sales","tasks","costs","approvals","objectives"):
            self.assertEqual(self.db.one("SELECT count(*) FROM "+table)[0],0)

    def test_content_review_exact_and_handoff_invalidation(self):
        s=self.setup_marketing();b=self.change(s,"brand",self.brand(s),"prepared")
        c=self.change(s,"campaign",self.campaign(s,b),"prepared")
        a=self.change(s,"item",self.item(s,c),"prepared")
        key=a["entity_key"]
        def save(revision,digest,state,text,reason=""):
            return s.review(key,a["revision"],a["digest"],revision,digest,state,text,reason,True)
        with self.assertRaises(Conflict):s.handoff(key)
        d=save(0,None,"draft","Texte fictif")
        with self.assertRaises(Conflict):save(1,d["digest"],"approved","Texte modifié","Validation")
        p=save(1,d["digest"],"approved","Texte fictif","Validation")
        with self.assertRaises(Conflict):save(1,d["digest"],"approved","Texte fictif","Rejeu")
        h=s.handoff(key)
        self.assertEqual(h["review"]["digest"],p["digest"])
        self.assertFalse(h["authorization"]);self.assertEqual(h["media_references"],[])
        self.assertEqual(len(s.review_history(key)["versions"]),2)
        self.change(s,"brand",b,"archived")
        self.assertFalse(s.board()["items"][0]["content_review"]["current"])
        with self.assertRaises(Conflict):s.handoff(key)
        for table in ("sales","tasks","costs","approvals","objectives"):
            self.assertEqual(self.db.one("SELECT count(*) FROM "+table)[0],0)

    def test_filtered_calendar_and_review_restore_guard(self):
        s=self.setup_marketing();b=self.change(s,"brand",self.brand(s),"prepared")
        c=self.change(s,"campaign",self.campaign(s,b),"prepared")
        a=self.change(s,"item",self.item(s,c),"prepared")
        self.assertEqual(len(s.calendar("2026-12-01","2026-12-01",c["entity_key"],"prepared")["items"]),1)
        self.assertEqual(s.calendar("2026-12-02","2026-12-31",None,None)["items"],[])
        with self.assertRaises(ValueError):s.calendar("2026-12-31","2026-12-01",None,None)
        saved=self.path.parent/"marketing-review-before.db"
        dest=sqlite3.connect(saved)
        try:self.db.conn.backup(dest)
        finally:dest.close()
        check(self.path,saved)
        s.review(a["entity_key"],a["revision"],a["digest"],0,None,"draft","Fixture","",True)
        with self.assertRaises(ValueError):check(self.path,saved)
        with self.assertRaises(sqlite3.IntegrityError):self.db.conn.execute("DELETE FROM crm_marketing_content_reviews")
        self.db.conn.rollback()
