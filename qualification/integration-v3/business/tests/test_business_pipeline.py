import unittest
import sqlite3
import subprocess
import sys
from ai_studio.business.pipeline import Pipeline
from ai_studio.business.crm import CRM, Conflict
from ai_studio.db import DB
import test_business_crm

def fixture(**updates):
    return {"title":"Opportunité fictive","agent":"ventes","amount_cents":12345,"close_on":"2030-01-02","priority":2,"next_action":"Revue locale","notes":"Fixture",**updates}

class PipelineTest(unittest.TestCase):
    setUp=test_business_crm.CRMTest.setUp

    def prepare(self):
        cid=self.crm.contact("demo@example.invalid")
        p=Pipeline(self.crm)
        return p,cid

    def test_lifecycle_and_forecast(self):
        p,cid=self.prepare()
        self.assertEqual(len(p.board()["stages"]),12)
        oid=p.create(cid,1,1,fixture())
        self.assertEqual(p.board()["stats"]["weighted_cents"],617)
        self.assertEqual(p.move(oid,1,2,1),2)
        self.assertEqual(p.board()["stats"]["weighted_cents"],1852)
        with self.assertRaises(Conflict): p.move(oid,1,3,1)
        self.assertEqual(p.update(oid,2,fixture(agent="support",amount_cents=20000)),3)
        rid=p.reminder(oid,3,"Revue","2020-01-01")
        self.assertEqual(p.board()["stats"]["due"],1)
        with self.assertRaises(Conflict): p.move(oid,4,11,1)
        p.resolve(oid,4,rid,"done")
        p.move(oid,5,11,1)
        self.assertEqual(p.board()["stats"]["won_cents"],20000)
        self.assertEqual(p.board()["stats"]["open_cents"],0)
        with self.assertRaises(Conflict): p.move(oid,6,1,1)
        self.assertEqual(len(p.history("opportunity",oid)["rows"]),6)
        for t in ("sales","tasks","approvals","costs"):
            self.assertEqual(self.db.one("SELECT count(*) FROM "+t)[0],0)

    def test_stage_configuration_and_invalid_fields(self):
        p,cid=self.prepare()
        oid=p.create(cid,1,1,fixture())
        with self.assertRaises(Conflict): p.configure(1,"archive",sid=1)
        with self.assertRaises(Conflict): p.configure(1,"archive",sid=11)
        p.configure(1,"create",name="Étape locale",probability=42)
        sid=p.stages()[-1]["id"]
        with self.assertRaises(Conflict): p.move(oid,1,sid,1)
        p.configure(2,"update",sid=sid,name="Étape revue",probability=50)
        order=[s["id"] for s in p.stages() if not s["archived"]]
        p.configure(3,"reorder",order=list(reversed(order)))
        p.move(oid,1,sid,4)
        with self.assertRaises(Conflict): p.configure(4,"archive",sid=sid)
        with self.assertRaises(ValueError): p.move(oid,2,12,4)
        p.move(oid,2,12,4,"Perte fictive")
        self.assertEqual(p.board()["stats"]["lost"],1)
        p.configure(4,"archive",sid=sid)
        for bad in (fixture(agent="root"),fixture(amount_cents=True),fixture(amount_cents=-1),fixture(close_on="bad"),fixture(priority=0)):
            with self.assertRaises(ValueError): p.create(cid,1,5,bad)
        self.assertEqual(len(p.board()["opportunities"]),1)

    def test_interprocess_cas_and_persistence(self):
        p,cid=self.prepare();oid=p.create(cid,1,1,fixture())
        code="from ai_studio.db import DB; from ai_studio.business.crm import CRM,Conflict; from ai_studio.business.pipeline import Pipeline; import sys\nd=DB(sys.argv[1])\ntry: Pipeline(CRM(d)).move(int(sys.argv[2]),1,int(sys.argv[3]),1)\nexcept Conflict: sys.exit(7)"
        procs=[subprocess.Popen([sys.executable,"-c",code,str(self.path),str(oid),str(s)]) for s in (2,3)]
        try: self.assertEqual(sorted(x.wait(timeout=45) for x in procs),[0,7])
        finally:
            for x in procs:
                if x.poll() is None: x.kill();x.wait()
        d=DB(self.path)
        try:
            q=Pipeline(CRM(d));self.assertEqual(q.snapshot(oid)["revision"],2)
            self.assertEqual(len(q.history("opportunity",oid)["rows"]),2)
        finally: d.conn.close()

    def test_scope_and_history_integrity(self):
        p,cid=self.prepare();oid=p.create(cid,1,1,fixture())
        other=self.crm.contact("other@example.invalid");oid2=p.create(other,1,1,fixture())
        rid=p.reminder(oid,1,"Local","2030-01-01")
        with self.assertRaises(Conflict): p.resolve(oid2,1,rid,"done")
        self.crm.suppress("demo@example.invalid")
        self.assertTrue(p.board()["opportunities"][0]["opposed"])
        self.crm.merge(other,1,cid,1)
        self.assertTrue(p.board()["opportunities"][0]["contact_archived"])
        self.assertEqual(p.snapshot(oid)["contact_id"],cid)
        with self.assertRaises(Conflict): p.create(cid,1,1,fixture())
        with self.assertRaises(sqlite3.IntegrityError): self.db.run("DELETE FROM crm_pipeline_history")
        self.db.conn.rollback()
        row=self.db.one("SELECT * FROM crm_pipeline_history LIMIT 1")
        with self.assertRaises(sqlite3.IntegrityError): self.db.run("INSERT OR REPLACE INTO crm_pipeline_history VALUES (?,?,?,?,?,?,?,?,?)",tuple(row))
        self.db.conn.rollback()

    def test_document_reference_identity_and_no_file_access(self):
        p,cid=self.prepare()
        oid=p.create(cid,1,1,fixture())
        own=self.db.add_approval("support",None,"send_email",{"to":"demo@example.invalid","attachment":"../secret","attachment_sha256":"a"*64},"fixture")
        foreign=self.db.add_approval("support",None,"send_email",{"to":"other@example.invalid","attachment":"../secret","attachment_sha256":"b"*64},"fixture")
        with self.assertRaises(Conflict): p.link_document(oid,1,own)
        self.db.run("UPDATE approvals SET status='executed'")
        with self.assertRaises(Conflict): p.link_document(oid,1,foreign)
        p.link_document(oid,1,own)
        self.assertEqual(p.snapshot(oid)["revision"],2)
        self.assertEqual(p.board()["opportunities"][0]["documents"][0]["sha256"],"a"*64)
        self.assertNotIn("../secret",str(p.board()))
        with self.assertRaises(Conflict): p.link_document(oid,2,own)

    def test_crash_rolls_back_and_restore_guard(self):
        from ai_studio.business.restore_guard import check
        p,cid=self.prepare()
        oid=p.create(cid,1,1,fixture())
        saved=self.path.with_name("saved.sqlite")
        with sqlite3.connect(saved) as dest: self.db.conn.backup(dest)
        dest.close()
        check(self.path,saved)
        code="import sqlite3,sys,os; c=sqlite3.connect(sys.argv[1]); c.execute('BEGIN IMMEDIATE'); c.execute('UPDATE crm_opportunities SET revision=99 WHERE id=1'); os._exit(9)"
        self.assertEqual(subprocess.run([sys.executable,"-c",code,str(self.path)],timeout=30).returncode,9)
        self.assertEqual(p.snapshot(oid)["revision"],1)
        p.move(oid,1,2,1)
        with self.assertRaises(ValueError): check(self.path,saved)
