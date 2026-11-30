import os
import shutil
import sqlite3
import subprocess
import sys
import unittest
from datetime import date,timedelta
from unittest.mock import patch
from ai_studio.business.commercial import Commercial, legacy_cents
from ai_studio.business import quote_pdf
from ai_studio.business.crm import CRM, Conflict
from ai_studio import pdf
from ai_studio.db import DB, iso
import test_business_crm

def offer(**kw):
    return {"name":"Service fictif","kind":"service","description":"Prestation de démonstration","price_cents":101,
            "tax_bps":2000,"agent":"atelier","delay_hours":72,**kw}

def quote(oid,vid,**kw):
    return {"lines":[{"offer_id":oid,"version_id":vid,"quantity":3,"discount_bps":1000}],
            "valid_until":(date.today()+timedelta(days=30)).isoformat(),"terms":"Conditions fictives sans paiement",
            "delivery":"Délai fictif","fee_cents":25,"fee_tax_bps":2000,**kw}

class CommercialTest(unittest.TestCase):
    setUp=test_business_crm.CRMTest.setUp

    def prepare(self):
        cid=self.crm.contact("demo@example.invalid","Client fictif")
        self.db.kv_set("crm_demo_initialized","1")
        return Commercial(self.db,self.crm),cid

    def approved(self,c,**kw):
        item=c.propose_offer("SERVICE-1",offer(**kw))
        return c.decide_offer(item["offer_id"],item["revision"],item["pending_version"]["digest"],"approve",True)

    def draft(self,c,cid,item):
        return c.save_quote(cid,1,quote(item["offer_id"],item["current_version"]["id"]))

    def accept(self,c,q):
        for decision in ("submit","validate","accept"):
            q=c.decide_quote(q["id"],q["revision"],q["version"]["digest"],decision,True)
        return q

    def test_exact_totals_and_catalog_version_frozen(self):
        c,cid=self.prepare()
        i=self.approved(c)
        q=self.draft(c,cid,i)
        d=q["version"]["data"]
        # 303 gross - 30 discount + 25 fee = 298 HT, 55 + 5 = 60 tax.
        self.assertEqual((d["net_cents"],d["tax_cents"],d["total_cents"]),(298,60,358))
        old=i["current_version"]
        proposal=c.propose_offer(None,offer(price_cents=999),i["offer_id"],i["revision"])
        self.assertEqual(proposal["current_version"]["id"],old["id"])
        with self.assertRaises(Conflict): c.decide_offer(i["offer_id"],proposal["revision"],old["digest"],"approve",True)
        i=c.decide_offer(i["offer_id"],proposal["revision"],proposal["pending_version"]["digest"],"approve",True)
        self.assertEqual(c.quote(q["id"])["version"],q["version"])
        with self.assertRaises(Conflict): c.save_quote(cid,1,quote(i["offer_id"],old["id"]))
        revised=c.save_quote(cid,1,quote(i["offer_id"],i["current_version"]["id"]),q["id"],q["revision"])
        self.assertEqual(revised["version"]["seq"],2)
        self.assertEqual(c.versions("quote",q["id"])[0]["data"],d)
        self.assertEqual(len(c.versions("offer",i["offer_id"])),2)
        self.assertEqual(self.db.one("SELECT status FROM offers WHERE id=?",(i["offer_id"],))[0],"draft")
        self.assertEqual(self.db.one("SELECT price_eur FROM offers WHERE id=?",(i["offer_id"],))[0],0)

    def test_legacy_adoption_read_only_and_invalid_money(self):
        c,cid=self.prepare()
        stamp=iso()
        oid=self.db.run("INSERT INTO offers(name,price_eur,summary,status,created_at,updated_at) VALUES ('Offre historique',12.34,'Fixture','active',?,?)",(stamp,stamp))
        before=dict(self.db.one("SELECT * FROM offers WHERE id=?",(oid,)))
        i=c.propose_offer(None,None,legacy_id=oid)
        self.assertEqual(i["offer_id"],oid)
        self.assertEqual(i["pending_version"]["data"]["price_cents"],1234)
        self.assertEqual(dict(self.db.one("SELECT * FROM offers WHERE id=?",(oid,))),before)
        with self.assertRaises(Conflict): c.propose_offer(None,None,legacy_id=oid)
        for v in (1.001,"NaN","Infinity",-1):
            with self.assertRaises(ValueError): legacy_cents(v)
        for bad in (offer(price_cents=True),offer(price_cents=1.2),offer(tax_bps=10001),offer(agent="root")):
            with self.assertRaises(ValueError): c.propose_offer("BAD",bad)

    def test_confirmation_expiry_quality_and_scope(self):
        c,cid=self.prepare()
        p=c.propose_offer("SERVICE-1",offer())
        with self.assertRaises(ValueError): c.decide_offer(p["offer_id"],1,p["pending_version"]["digest"],"approve",1)
        with self.assertRaises(Conflict): c.save_quote(cid,1,quote(p["offer_id"],p["pending_version"]["id"]))
        i=c.decide_offer(p["offer_id"],1,p["pending_version"]["digest"],"approve",True)
        q=self.draft(c,cid,i)
        with self.assertRaises(Conflict): c.convert(q["id"],1,q["version"]["digest"],True)
        with self.assertRaises(Conflict): c.decide_quote(q["id"],1,"0"*64,"submit",True)
        with self.assertRaises(ValueError): c.decide_quote(q["id"],1,q["version"]["digest"],"submit",False)
        with self.assertRaises(ValueError): c.save_quote(cid,1,quote(i["offer_id"],i["current_version"]["id"],valid_until="2000-01-01"))
        q2=c.save_quote(cid,1,quote(i["offer_id"],i["current_version"]["id"],terms="TODO"))
        q2=c.decide_quote(q2["id"],1,q2["version"]["digest"],"submit",True)
        with self.assertRaises(Conflict): c.decide_quote(q2["id"],2,q2["version"]["digest"],"validate",True)
        with self.assertRaises(Conflict): c.quote_document(q["id"],q2["version"]["id"])
        q=c.decide_quote(q["id"],1,q["version"]["digest"],"submit",True)
        with self.assertRaises(Conflict): c.save_quote(cid,1,quote(i["offer_id"],i["current_version"]["id"]),q["id"],q["revision"])

    def test_convert_concurrent_idempotence_persistence_and_no_finance(self):
        c,cid=self.prepare();q=self.accept(c,self.draft(c,cid,self.approved(c)))
        script=("import sys,json; from ai_studio.db import DB; from ai_studio.business.crm import CRM; "
                "from ai_studio.business.commercial import Commercial; d=DB(sys.argv[1]); "
                "print(json.dumps(Commercial(d,CRM(d)).convert(int(sys.argv[2]),int(sys.argv[3]),sys.argv[4],True)))")
        args=[sys.executable,"-c",script,str(self.path),str(q["id"]),str(q["revision"]),q["version"]["digest"]]
        procs=[subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True) for _ in range(2)]
        try:
            import json
            results=[]
            for p in procs:
                out,err=p.communicate(timeout=45)
                self.assertEqual(p.returncode,0,err)
                results.append(json.loads(out))
            self.assertEqual(results[0],results[1])
        finally:
            for p in procs:
                if p.poll() is None: p.kill();p.wait()
        o=c.convert(q["id"],q["revision"],q["version"]["digest"],True)
        self.assertEqual(o,results[0])
        self.assertEqual(c.quote(q["id"])["state"],"converted")
        self.assertEqual(o["state"],"awaiting_payment_demo")
        self.assertFalse(o["paid"])
        self.assertEqual(c.mission(o["id"])["status"],"paused")
        self.assertEqual(self.db.one("SELECT count(*) FROM objectives")[0],1)
        with self.assertRaises(Conflict): c.convert(q["id"],q["revision"]+1,q["version"]["digest"],True)
        for table in ("sales","tasks","costs","approvals"):
            self.assertEqual(self.db.one("SELECT count(*) FROM "+table)[0],0)
        d=DB(self.path)
        try: self.assertEqual(Commercial(d,CRM(d)).order(o["id"]),o)
        finally: d.conn.close()

    def test_rollback_restore_and_immutable_versions(self):
        from ai_studio.business.restore_guard import check
        c,cid=self.prepare();q=self.accept(c,self.draft(c,cid,self.approved(c)))
        saved=self.path.with_name("before.sqlite")
        dest=sqlite3.connect(saved)
        try: self.db.conn.backup(dest)
        finally: dest.close()
        check(self.path,saved)
        # A failure after creating the paused objective rolls back all three writes.
        with patch.object(c,"event",side_effect=RuntimeError("fixture")):
            with self.assertRaises(RuntimeError): c.convert(q["id"],q["revision"],q["version"]["digest"],True)
        self.assertEqual(self.db.one("SELECT count(*) FROM objectives")[0],0)
        self.assertEqual(c.quote(q["id"])["state"],"accepted")
        c.convert(q["id"],q["revision"],q["version"]["digest"],True)
        with self.assertRaises(ValueError): check(self.path,saved)
        row=self.db.one("SELECT * FROM crm_quote_versions LIMIT 1")
        for sql,args in (("UPDATE crm_quote_versions SET payload='{}'",()),("DELETE FROM crm_quote_versions",()),
                         ("INSERT OR REPLACE INTO crm_quote_versions VALUES (?,?,?,?,?,?)",tuple(row))):
            with self.assertRaises(sqlite3.IntegrityError): self.db.run(sql,args)
            self.db.conn.rollback()

    def test_pdf_html_escape(self):
        c,cid=self.prepare()
        q=self.draft(c,cid,self.approved(c,name="<script>fictif</script>"))
        v=q["version"]
        html=quote_pdf.document(q["number"],v["seq"],v["data"])
        self.assertNotIn("<script>",html)
        self.assertIn("&lt;script&gt;",html)
        self.assertIn("DEMONSTRATION FICTIVE",html)
        self.assertIn("3,58 EUR",html)
        self.assertEqual(quote_pdf.inspect(q["number"],v["seq"],v["data"])["errors"],[])
    def test_real_pdf(self):
        if not pdf.find_browser():
            self.skipTest("Navigateur PDF local absent ; recette Chromium obligatoire")
        c,cid=self.prepare()
        q=self.draft(c,cid,self.approved(c));v=q["version"]
        raw=quote_pdf.render(q["number"],v["seq"],v["data"])
        self.assertTrue(raw.startswith(b"%PDF-"))
        path=self.path.with_suffix(".pdf");path.write_bytes(raw)
        self.assertGreaterEqual(pdf.page_count(path),1)
        if shutil.which("pdftotext"):
            txt=subprocess.check_output(["pdftotext","-enc","UTF-8",str(path),"-"],timeout=30).decode("utf-8")
            self.assertIn("DEV-DEMO-000001",txt)
            self.assertIn("3,58 EUR",txt)
            self.assertIn("DEMONSTRATION FICTIVE",txt)

    def test_non_demo_database_refused(self):
        with self.assertRaises(ValueError): Commercial(self.db,self.crm)
        self.db.kv_set("crm_demo_initialized","1")
        self.crm.contact("real@example.com")
        with self.assertRaises(ValueError): Commercial(self.db,self.crm)
        self.assertIsNone(self.db.one("SELECT 1 FROM sqlite_master WHERE name='crm_quotes'"))

    def test_sql_pointer_and_terminal_state_guards(self):
        c,cid=self.prepare();i=self.approved(c);q=self.draft(c,cid,i)
        q2=self.draft(c,cid,i)
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.run("UPDATE crm_quotes SET version_id=? WHERE id=?",(q2["version"]["id"],q["id"]))
        self.db.conn.rollback()
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.run("UPDATE crm_quotes SET state='accepted' WHERE id=?",(q["id"],))
        self.db.conn.rollback()
        q=self.accept(c,q)
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.run("UPDATE crm_quotes SET version_id=? WHERE id=?",(q2["version"]["id"],q["id"]))
        self.db.conn.rollback()
        self.assertEqual(c.quote(q["id"]),q)
