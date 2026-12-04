import json
import shutil
import sqlite3
import subprocess
import sys
import unittest
from datetime import date,timedelta
from unittest.mock import patch
from ai_studio.business.billing import Billing,allocate
from ai_studio.business import billing_pdf
from ai_studio.business.crm import CRM,Conflict
from ai_studio import commerce,pdf
from ai_studio.db import DB
import test_business_crm
import test_business_commercial as fixtures

def due(days=30):
    return (date.today()+timedelta(days=days)).isoformat()

class BillingTest(unittest.TestCase):
    setUp=test_business_crm.CRMTest.setUp

    def prepare(self):
        c,cid=fixtures.CommercialTest.prepare(self)
        i=fixtures.CommercialTest.approved(self,c)
        q=fixtures.CommercialTest.draft(self,c,cid,i)
        q=fixtures.CommercialTest.accept(self,c,q)
        o=c.convert(q["id"],q["revision"],q["version"]["digest"],True)
        return Billing(self.db,self.crm),o

    def plan(self,b,o,deposit=3000):
        return b.plan(o["id"],o["digest"],deposit,due(),due(60),"Conditions fictives")

    def issue(self,b,d):
        return b.issue(d["id"],d["revision"],d["version"]["digest"],True)

    def pay(self,b,d,n,key):
        i=b.propose_payment(d["id"],d["version"]["digest"],n,key)
        return b.decide_payment(i["id"],i["revision"],i["digest"],"approve",True)

    def test_exact_allocation_versions_and_issue_order(self):
        b,o=self.prepare()
        self.assertEqual(allocate(2,[1,1,1]),[1,1,0])
        a,z=self.plan(b,o)
        self.assertEqual((a["kind"],z["kind"]),("deposit","balance"))
        self.assertEqual((a["version"]["data"]["total_cents"],z["version"]["data"]["total_cents"]),(107,251))
        for k in ("net_cents","tax_cents","total_cents"):
            self.assertEqual(a["version"]["data"][k]+z["version"]["data"][k],b.c.quote(o["quote_id"])["version"]["data"][k])
        self.assertEqual(self.plan(b,o),[a,z])
        with self.assertRaises(Conflict): self.plan(b,o,0)
        with self.assertRaises(Conflict): self.issue(b,z)
        with self.assertRaises(ValueError): b.issue(a["id"],1,a["version"]["digest"],False)
        amended=b.revise(a["id"],a["revision"],a["version"]["digest"],due(31),"Version corrigée fictive")
        self.assertEqual(amended["version"]["seq"],2)
        self.assertEqual(b.versions(a["id"])[0],a["version"])
        with self.assertRaises(Conflict): self.issue(b,a)
        a=self.issue(b,amended);z=self.issue(b,z)
        self.assertEqual((a["number"],z["number"]),("FAC-DEMO-000001","FAC-DEMO-000002"))
        self.assertEqual(b.board()["orders"][0]["billing_summary"]["due_cents"],358)
        with self.assertRaises(Conflict): b.revise(a["id"],a["revision"],a["version"]["digest"],due(45),"Refus")
        with self.assertRaises(sqlite3.IntegrityError): self.db.run("UPDATE crm_billing_versions SET payload='{}'")
        self.db.conn.rollback()

    def test_partial_payment_credit_and_exact_receipt(self):
        b,o=self.prepare();a,z=self.plan(b,o);a=self.issue(b,a);z=self.issue(b,z)
        i=self.pay(b,a,100,"deposit-payment")
        event=b.fixture_event(i["id"],"succeeded")
        result=b.apply_event(i["id"],event,True)
        self.assertEqual(result,b.apply_event(i["id"],event,True))
        self.assertEqual(b.apply_event(i["id"],b.fixture_event(i["id"],"processing"),True)["status"],"ignored_terminal")
        self.assertEqual(b.balance(a["id"])["due_cents"],7)
        with self.assertRaises(Conflict): b.credit(a["id"],a["version"]["digest"],8,"Trop")
        credit=b.credit(a["id"],a["version"]["digest"],7,"Avoir fictif");credit=self.issue(b,credit)
        self.assertEqual(credit["number"],"AV-DEMO-000003")
        self.assertEqual(b.balance(a["id"])["status"],"settled_demo")
        i=self.pay(b,z,251,"balance-payment")
        b.apply_event(i["id"],b.fixture_event(i["id"],"processing"),True)
        b.apply_event(i["id"],b.fixture_event(i["id"],"succeeded"),True)
        row=b.board()["orders"][0]["billing_summary"]
        self.assertEqual((row["issued_cents"],row["received_cents"],row["credit_cents"],row["due_cents"]),(358,351,7,0))
        receipts=self.db.q("SELECT id,amount_cents,livemode,stage,task_id,payment_link FROM sales ORDER BY id")
        self.assertEqual([x["amount_cents"] for x in receipts],[100,251])
        self.assertTrue(all(x["livemode"]==0 and x["stage"]=="historique" and x["task_id"] is None and x["payment_link"] is None for x in receipts))
        self.assertEqual(b.c.mission(o["id"])["status"],"paused")
        self.assertEqual(self.db.one("SELECT count(*) FROM objectives")[0],1)
        for t in ("costs","tasks","approvals"):
            self.assertEqual(self.db.one("SELECT count(*) FROM "+t)[0],0)
        with self.assertRaises(sqlite3.IntegrityError): self.db.run("DELETE FROM sales")
        self.db.conn.rollback()

    def test_strict_event_scope_failure_and_reservation(self):
        b,o=self.prepare();d=self.issue(b,self.plan(b,o,0)[0]);v=d["version"]["digest"]
        p=b.propose_payment(d["id"],v,200,"payment-A")
        self.assertEqual(b.propose_payment(d["id"],v,200,"payment-A"),p)
        with self.assertRaises(Conflict): b.propose_payment(d["id"],v,201,"payment-A")
        with self.assertRaises(Conflict): b.apply_event(p["id"],b.fixture_event(p["id"],"succeeded"),True)
        q=b.propose_payment(d["id"],v,200,"payment-B")
        p=b.decide_payment(p["id"],p["revision"],p["digest"],"approve",True)
        self.assertEqual(b.balance(d["id"])["reserved_cents"],200)
        with self.assertRaises(Conflict): b.decide_payment(q["id"],q["revision"],q["digest"],"approve",True)
        with self.assertRaises(Conflict): b.credit(d["id"],v,159,"Trop")
        event=b.fixture_event(p["id"],"succeeded")
        for changed in ({"amount_cents":True},{"currency":"USD"},{"mode":"live"},{"intent_id":q["id"]},{"event_key":"evt_fake"},{"extra":"x"}):
            with self.assertRaises(Conflict): b.apply_event(p["id"],{**event,**changed},True)
        with self.assertRaises(ValueError): b.apply_event(p["id"],event,1)
        failed=b.fixture_event(p["id"],"failed")
        self.assertEqual(b.apply_event(p["id"],failed,True)["status"],"failed")
        self.assertEqual(b.balance(d["id"])["reserved_cents"],0)
        with self.assertRaises(Conflict): b.apply_event(p["id"],event,True)
        q=b.decide_payment(q["id"],q["revision"],q["digest"],"approve",True)
        b.decide_payment(q["id"],q["revision"],q["digest"],"reject",True)
        with self.assertRaises(Conflict): b.apply_event(q["id"],b.fixture_event(q["id"],"succeeded"),True)
        self.assertEqual(self.db.one("SELECT count(*) FROM sales")[0],0)

    def test_interprocess_same_webhook_exact_once_and_persistence(self):
        b,o=self.prepare();d=self.issue(b,self.plan(b,o,0)[0]);i=self.pay(b,d,358,"concurrent")
        event=b.fixture_event(i["id"],"succeeded")
        code=("import sys,json; from ai_studio.db import DB; from ai_studio.business.crm import CRM; "
              "from ai_studio.business.billing import Billing; db=DB(sys.argv[1]); "
              "print(json.dumps(Billing(db,CRM(db)).apply_event(int(sys.argv[2]),json.loads(sys.argv[3]),True)))")
        args=[sys.executable,"-c",code,str(self.path),str(i["id"]),json.dumps(event)]
        procs=[subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True) for _ in range(2)]
        try:
            results=[]
            for p in procs:
                out,err=p.communicate(timeout=45);self.assertEqual(p.returncode,0,err);results.append(json.loads(out))
            self.assertEqual(results[0],results[1])
        finally:
            for p in procs:
                if p.poll() is None: p.kill();p.wait()
        self.assertEqual(self.db.one("SELECT count(*) FROM sales")[0],1)
        self.assertEqual(self.db.one("SELECT count(*) FROM crm_billing_events")[0],1)
        self.assertEqual(b.balance(d["id"])["due_cents"],0)
        reopened=DB(self.path)
        try:
            self.assertEqual(Billing(reopened,CRM(reopened)).board(),b.board())
        finally: reopened.conn.close()

    def test_atomic_rollback_and_restore_guard(self):
        from ai_studio.business.restore_guard import check
        b,o=self.prepare();d=self.issue(b,self.plan(b,o,0)[0]);i=self.pay(b,d,358,"rollback")
        backup=self.path.with_name("before-billing.sqlite");dest=sqlite3.connect(backup)
        try:self.db.conn.backup(dest)
        finally:dest.close()
        check(self.path,backup)
        event=b.fixture_event(i["id"],"succeeded")
        original=b.balance(d["id"])
        with patch.object(b,"balance",side_effect=[original,RuntimeError("fixture")]):
            with self.assertRaises(RuntimeError): b.apply_event(i["id"],event,True)
        self.assertEqual(self.db.one("SELECT count(*) FROM sales")[0],0)
        self.assertEqual(b.intent(i["id"])["state"],"authorized")
        self.assertEqual(self.db.one("SELECT count(*) FROM crm_billing_events")[0],0)
        b.apply_event(i["id"],event,True)
        with self.assertRaises(ValueError): check(self.path,backup)

    def test_concurrent_issue_and_immutable_number(self):
        b,o=self.prepare();d=self.plan(b,o,0)[0]
        code=("import sys; from ai_studio.db import DB; from ai_studio.business.crm import CRM,Conflict; "
              "from ai_studio.business.billing import Billing; db=DB(sys.argv[1]); "
              "\ntry: Billing(db,CRM(db)).issue(int(sys.argv[2]),1,sys.argv[3],True)\nexcept Conflict: sys.exit(7)")
        args=[sys.executable,"-c",code,str(self.path),str(d["id"]),d["version"]["digest"]]
        procs=[subprocess.Popen(args) for _ in range(2)]
        try:self.assertEqual(sorted(p.wait(timeout=45) for p in procs),[0,7])
        finally:
            for p in procs:
                if p.poll() is None:p.kill();p.wait()
        self.assertEqual(b.doc(d["id"])["number"],"FAC-DEMO-000001")
        with self.assertRaises(sqlite3.IntegrityError): self.db.run("UPDATE crm_billing_documents SET issue_seq=9")
        self.db.conn.rollback()

    def test_pdf_version_and_real_pdf(self):
        b,o=self.prepare();d=self.plan(b,o,0)[0]
        original=d["version"]
        d=b.revise(d["id"],d["revision"],original["digest"],due(31),"<script>fictif</script>")
        d=self.issue(b,d)
        self.assertIn("BROUILLON-DEMO",billing_pdf.document(d,original))
        html=billing_pdf.document(d,d["version"])
        self.assertIn("FAC-DEMO-000001",html);self.assertIn("3,58 EUR",html)
        self.assertNotIn("<script>",html);self.assertIn("&lt;script&gt;",html)
        if not pdf.find_browser(): self.skipTest("Navigateur PDF local absent ; Chromium obligatoire")
        raw=billing_pdf.render(d,d["version"])
        self.assertTrue(raw.startswith(b"%PDF-"))
        path=self.path.with_suffix(".pdf");path.write_bytes(raw)
        self.assertGreaterEqual(pdf.page_count(path),1)
        if shutil.which("pdftotext"):
            txt=subprocess.check_output(["pdftotext","-enc","UTF-8",str(path),"-"],timeout=30).decode("utf-8")
            self.assertIn("FAC-DEMO-000001",txt);self.assertIn("3,58 EUR",txt)
            self.assertIn("DEMONSTRATION FICTIVE",txt)

    def test_non_demo_and_orphan_receipt_refused(self):
        with self.assertRaises(ValueError): Billing(self.db,self.crm)
        with self.assertRaises(ValueError): commerce.record_demo_receipt(self.db,receipt_id="hq-demo-payment-1",amount_cents=10,email="test@example.invalid",name="Fictif",product="Fixture")
        b,o=self.prepare()
        with self.crm.transaction():
            with self.assertRaises(ValueError):
                commerce.record_demo_receipt(self.db,receipt_id="hq-demo-payment-99",amount_cents=1,email="test@example.invalid",name="Fictif",product="Fixture")
            # Deliberate direct SQL tamper in a temporary fixture: board must fail closed.
            self.db.conn.execute("INSERT INTO sales(id,created_at,amount,currency,customer_email,livemode,recorded_at,stage,amount_cents) VALUES ('hq-demo-payment-99','fixture',0.01,'EUR','test@example.invalid',0,'fixture','historique',1)")
        with self.assertRaises(Conflict): b.board()

    def test_refund_paid_credit_and_out_of_order_events(self):
        b,o=self.prepare();d=self.issue(b,self.plan(b,o,0)[0]);v=d["version"]["digest"]
        with self.assertRaises(Conflict): b.credit(d["id"],v,1,"Pas encore payé",True)
        paid=self.pay(b,d,358,"paid")
        b.apply_event(paid["id"],b.fixture_event(paid["id"],"succeeded"),True)
        credit=self.issue(b,b.credit(d["id"],v,120,"Avoir après paiement",True))
        self.assertEqual(b.balance(d["id"])["refund_due_cents"],120)
        with self.assertRaises(Conflict): b.propose_refund(d["id"],v,paid["id"],credit["id"],121,"excess")
        refund=b.propose_refund(d["id"],v,paid["id"],credit["id"],120,"refund")
        duplicate=b.propose_refund(d["id"],v,paid["id"],credit["id"],120,"refund-other")
        with self.assertRaises(Conflict): b.apply_event(refund["id"],b.fixture_event(refund["id"],"succeeded"),True)
        refund=b.decide_payment(refund["id"],refund["revision"],refund["digest"],"approve",True)
        with self.assertRaises(Conflict): b.decide_payment(duplicate["id"],duplicate["revision"],duplicate["digest"],"approve",True)
        event=b.fixture_event(refund["id"],"succeeded")
        result=b.apply_event(refund["id"],event,True)
        self.assertEqual(b.apply_event(refund["id"],event,True),result)
        self.assertEqual(b.apply_event(refund["id"],b.fixture_event(refund["id"],"processing"),True)["status"],"ignored_terminal")
        with self.assertRaises(Conflict): b.apply_event(refund["id"],b.fixture_event(refund["id"],"failed"),True)
        self.assertEqual(b.propose_refund(d["id"],v,paid["id"],credit["id"],120,"refund"),b.intent(refund["id"]))
        bal=b.balance(d["id"]);self.assertEqual((bal["received_cents"],bal["refunded_cents"],bal["net_received_cents"],bal["due_cents"],bal["refund_due_cents"]),(358,120,238,0,0))
        self.assertEqual([r[0] for r in self.db.q("SELECT amount_cents FROM sales ORDER BY id")],[358,-120])
        self.assertEqual(b.board()["orders"][0]["billing_summary"]["net_received_cents"],238)
        self.assertEqual(b.c.mission(o["id"])["status"],"paused")

    def test_refund_failed_releases_and_concurrent_replay(self):
        from ai_studio.business.restore_guard import check
        b,o=self.prepare();d=self.issue(b,self.plan(b,o,0)[0]);v=d["version"]["digest"]
        paid=self.pay(b,d,358,"paid")
        b.apply_event(paid["id"],b.fixture_event(paid["id"],"succeeded"),True)
        credit=self.issue(b,b.credit(d["id"],v,100,"Avoir payé",True))
        def proposal(key):
            r=b.propose_refund(d["id"],v,paid["id"],credit["id"],100,key)
            return b.decide_payment(r["id"],r["revision"],r["digest"],"approve",True)
        r=proposal("failed-refund")
        b.apply_event(r["id"],b.fixture_event(r["id"],"processing"),True)
        b.apply_event(r["id"],b.fixture_event(r["id"],"failed"),True)
        self.assertEqual(b.balance(d["id"])["refund_available_cents"],100)
        r=proposal("retry-new")
        event=b.fixture_event(r["id"],"succeeded")
        saved=self.path.with_name("before-refund.sqlite");dest=sqlite3.connect(saved)
        try:self.db.conn.backup(dest)
        finally:dest.close()
        check(self.path,saved)
        code=("import sys,json; from ai_studio.db import DB; from ai_studio.business.crm import CRM; "
              "from ai_studio.business.billing import Billing; db=DB(sys.argv[1]); "
              "print(json.dumps(Billing(db,CRM(db)).apply_event(int(sys.argv[2]),json.loads(sys.argv[3]),True)))")
        args=[sys.executable,"-c",code,str(self.path),str(r["id"]),json.dumps(event)]
        procs=[subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True) for _ in range(2)]
        try:
            results=[]
            for proc in procs:
                out,err=proc.communicate(timeout=45);self.assertEqual(proc.returncode,0,err);results.append(json.loads(out))
            self.assertEqual(results[0],results[1])
        finally:
            for proc in procs:
                if proc.poll() is None:proc.kill();proc.wait()
        self.assertEqual(self.db.one("SELECT count(*) FROM sales")[0],2)
        self.assertEqual(b.balance(d["id"])["refund_due_cents"],0)
        with self.assertRaises(ValueError): check(self.path,saved)
        reopened=DB(self.path)
        try:self.assertEqual(Billing(reopened,CRM(reopened)).board(),b.board())
        finally:reopened.conn.close()

    def test_history_cursor_export_and_permissions(self):
        import base64,csv,io
        from ai_studio.business.billing_history import history,export_page
        b,o=self.prepare();d=self.issue(b,self.plan(b,o,0)[0])
        i=self.pay(b,d,100,"history")
        b.apply_event(i["id"],b.fixture_event(i["id"],"processing"),True)
        b.apply_event(i["id"],b.fixture_event(i["id"],"succeeded"),True)
        page=history(b,"events",size=1);self.assertEqual(len(page["rows"]),1)
        self.assertIsNotNone(page["next_after"])
        p2=history(b,"events",page["next_after"],page["until"],1)
        self.assertIsNone(p2["next_after"]);self.assertNotEqual(page["rows"][0]["id"],p2["rows"][0]["id"])
        for fmt in ("json","csv"):
            raw=base64.b64decode(export_page(page,fmt)["data"])
            if fmt=="json":self.assertEqual(json.loads(raw),page)
            else:
                rows=list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
                self.assertEqual(rows[0]["mode"],"demo");self.assertEqual(rows[0]["event_key"],page["rows"][0]["event_key"])
        self.assertTrue(history(b,"decisions")["rows"])
        for bad in ("sales","sqlite_master",[]):
            with self.assertRaises(ValueError): history(b,bad)
        with self.assertRaises(ValueError): history(b,"events",size=101)
        with self.assertRaises(ValueError): history(b,"events",after=999)
