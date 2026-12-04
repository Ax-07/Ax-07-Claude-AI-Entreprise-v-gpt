import subprocess
import sys
import sqlite3
import unittest
from unittest.mock import patch
from pathlib import Path
from ai_studio.db import DB
from ai_studio.business.crm import CRM
from ai_studio.business.suppression import send_gate
from ai_studio.business.restore_guard import check
import test_business_crm

class B3Test(unittest.TestCase):
    setUp = test_business_crm.CRMTest.setUp

    def test_interprocess_merge(self):
        a,b,c=[self.crm.contact(x+"@example.invalid") for x in "abc"]
        code="from ai_studio.db import DB; from ai_studio.business.crm import CRM,Conflict; import sys\nd=DB(sys.argv[1])\ntry: CRM(d).merge(int(sys.argv[2]),1,int(sys.argv[3]),1)\nexcept Conflict: sys.exit(7)"
        procs=[subprocess.Popen([sys.executable,"-c",code,str(self.path),str(t),str(b)]) for t in (a,c)]
        try:
            self.assertEqual(sorted(p.wait(timeout=45) for p in procs),[0,7])
        finally:
            for p in procs:
                if p.poll() is None: p.kill(); p.wait()
        self.assertEqual(self.db.one("SELECT count(*) FROM crm_merges")[0],1)

    def test_interprocess_crash_rolls_back(self):
        code="from ai_studio.db import DB; import sys,os\nd=DB(sys.argv[1]); d.conn.execute('BEGIN IMMEDIATE'); d.conn.execute('INSERT INTO crm_suppressions VALUES (?,?)',('crash@example.invalid','fixture')); os._exit(9)"
        r=subprocess.run([sys.executable,"-c",code,str(self.path)],timeout=45)
        self.assertEqual(r.returncode,9)
        self.assertFalse(self.crm.is_suppressed("crash@example.invalid"))
        self.crm.suppress("crash@example.invalid")
        self.assertTrue(self.crm.is_suppressed("crash@example.invalid"))

    def test_send_gate_excludes_writer(self):
        code="import sqlite3,sys; c=sqlite3.connect(sys.argv[1],timeout=.1)\ntry: c.execute('BEGIN IMMEDIATE')\nexcept sqlite3.OperationalError: sys.exit(8)"
        with send_gate(self.path,"demo@example.invalid"):
            self.assertEqual(subprocess.run([sys.executable,"-c",code,str(self.path)],timeout=20).returncode,8)
        self.crm.suppress("demo@example.invalid")
        with self.assertRaises(ValueError):
            with send_gate(self.path,"demo@example.invalid"): self.fail("admitted")

    def test_alias_graph_cannot_forget_old_edge(self):
        a=self.crm.contact("a@example.invalid")
        b=self.crm.contact("b@example.invalid")
        self.crm.merge(a,1,b,1)
        self.db.run("UPDATE crm_aliases SET root_email='c@example.invalid' WHERE email='b@example.invalid'")
        self.crm.suppress("a@example.invalid")
        self.assertTrue(self.crm.is_suppressed("b@example.invalid"))
        self.assertTrue(self.crm.is_suppressed("c@example.invalid"))
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.run("DELETE FROM crm_identity_edges")
        self.db.conn.rollback()

    def test_restore_guard_refuses_new_evidence(self):
        saved=self.path.with_name("saved.sqlite")
        with sqlite3.connect(saved) as dest: self.db.conn.backup(dest)
        dest.close()
        check(self.path,saved)
        self.crm.suppress("new@example.invalid")
        with self.assertRaises(ValueError): check(self.path,saved)

    def test_migration_atomic(self):
        path=self.path.with_name("broken.sqlite")
        with patch("ai_studio.business.suppression.install",side_effect=RuntimeError("fixture")):
            with self.assertRaises(RuntimeError): DB(path)
        with sqlite3.connect(path) as con:
            self.assertEqual(con.execute("SELECT count(*) FROM sqlite_master WHERE type='table'").fetchone()[0],0)
        con.close()
        d=DB(path)
        try: self.assertEqual(d.one("SELECT version FROM crm_guard_version")[0],3)
        finally: d.conn.close()

    def test_history_append_only(self):
        self.crm.contact("a@example.invalid")
        with self.assertRaises(sqlite3.IntegrityError): self.db.run("DELETE FROM crm_history")
        self.db.conn.rollback()

    def test_history_replace_refused(self):
        cid=self.crm.contact("proof@example.invalid")
        self.crm.suppress("proof@example.invalid")
        self.assertEqual(self.crm.history(cid)[-1]["action"],"opposition")
        row=self.db.one("SELECT * FROM crm_history ORDER BY id LIMIT 1")
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.run("INSERT OR REPLACE INTO crm_history VALUES (?,?,?,?,?,?)",tuple(row))
        self.db.conn.rollback()
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.run("UPDATE crm_contacts SET email='other@example.invalid' WHERE id=?",(cid,))
        self.db.conn.rollback()

    def test_send_gate_also_checks_original_prospect(self):
        self.crm.suppress("original@example.invalid")
        with self.assertRaises(ValueError):
            with send_gate(self.path,"edited@example.invalid","original@example.invalid"):
                self.fail("admitted")

    def test_replace_does_not_change_opposition_evidence(self):
        self.crm.suppress("proof@example.invalid")
        before=self.db.one("SELECT created_at FROM crm_suppressions WHERE email=?",("proof@example.invalid",))[0]
        self.db.run("INSERT OR REPLACE INTO crm_suppressions VALUES (?,?)",("proof@example.invalid","forged"))
        self.assertEqual(self.db.one("SELECT created_at FROM crm_suppressions WHERE email=?",("proof@example.invalid",))[0],before)
        a=self.crm.contact("a@example.invalid")
        b=self.crm.contact("b@example.invalid")
        self.crm.merge(a,1,b,1)
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.run("INSERT OR REPLACE INTO crm_aliases VALUES (?,?)",("b@example.invalid","other@example.invalid"))
        self.db.conn.rollback()
        self.crm.suppress("a@example.invalid")
        self.assertTrue(self.crm.is_suppressed("b@example.invalid"))

    def test_csv_unicode_formula_and_controls(self):
        for name in ("＝1+1","\u200b=1+1","\x7ftext"):
            data=("email,name,source,opposed\na@example.invalid,"+name+",fixture,0\n").encode()
            with self.assertRaises(ValueError): self.crm.import_csv(data)
        self.assertEqual(self.crm.search(),[])
        self.crm.contact("a@example.invalid","＝1+1")
        self.assertIn("'＝1+1".encode(),self.crm.export_csv())

    def test_legacy_unique_conflict_cannot_replace_contact(self):
        from ai_studio import prospects
        pid,_=prospects.save(self.db,"legacy@example.invalid","fixture")
        self.crm.project_legacy()
        original=self.crm.search()[0]
        other=self.crm.contact("other@example.invalid")
        for sql,args in (
            ("INSERT OR REPLACE INTO crm_contacts(email,name,source,legacy_prospect_id,created_at) VALUES (?,?,?,?,?)",("fake@example.invalid","Fake","fixture",pid,"fixture")),
            ("UPDATE OR REPLACE crm_contacts SET legacy_prospect_id=? WHERE id=?",(pid,other)),
            ("UPDATE OR REPLACE crm_contacts SET id=? WHERE id=?",(original["id"],other)),
        ):
            with self.assertRaises(sqlite3.IntegrityError): self.db.run(sql,args)
            self.db.conn.rollback()
        self.assertEqual(len(self.crm.search()),2)
        self.assertEqual(self.crm.search("legacy")[0]["legacy_prospect_id"],pid)
