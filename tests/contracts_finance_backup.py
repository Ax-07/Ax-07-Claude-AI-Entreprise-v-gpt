"""Real common offline backup; no replacement of the common ledger."""
from pathlib import Path
import tempfile
import unittest

from ai_studio import auth
from ai_studio.config import load_config
from ai_studio.db import DB
from ai_studio.multimedia.backup_bridge import capture,verify,restore_missing_media
from ai_studio.multimedia.contracts import Conflict,Request
from ai_studio.multimedia.finance import FinanceAdapter
from ai_studio.multimedia.repository import Repository


class RealCloudBackup(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.cfg=load_config(Path(temp.name))
        self.cfg.data["budget"].update(daily_usd=5,monthly_usd=5,per_task_usd=5)
        self.cfg.data["missions"]["max_usd_per_mission"]=5
        self.db=DB(self.cfg.db_path)
        self.addCleanup(self.db.conn.close)
        self.repo=Repository(self.cfg.data_dir/"multimedia"/"jobs.sqlite3")
        self.adapter=FinanceAdapter(self.cfg,self.db,self.repo)
        self.session=auth.get_key(self.cfg)
        self.task=self.db.add_task("Fixture","creative",objective_id=self.db.add_objective("Fixture"))
        row=self.repo.create_runway_simulation("backup",Request("runway","gen4.5","text_to_video","Fixture",2,"16:9"))
        self.q=self.adapter.prepare(row["id"],self.task)
        self.adapter.authorize(self.q.job_id,self.q.fingerprint,confirmed=True,session=self.session)

    def settle(self):
        self.adapter.reserve(self.q.job_id,self.q.fingerprint)
        self.adapter.settle(self.q.job_id,self.q.fingerprint,120000)

    def test_coordinated_capture_restore_preserves_terminal_receipt(self):
        self.settle()
        with self.assertRaisesRegex(Conflict,"common_maintenance_busy"):
            capture(self.cfg,"live-refused")
        self.db.conn.close()
        dest=capture(self.cfg,"snapshot")
        self.assertEqual(verify(self.cfg,"snapshot")["version"],1)
        self.assertTrue((dest/"common"/"studio.db").is_file())
        with self.assertRaisesRegex(Conflict,"cloud_restore_existing_storage"):
            restore_missing_media(self.cfg,"snapshot")
        # Simulate lost media directory without deleting original data.
        original=self.repo.path.parent
        saved=original.with_name("media-preserved")
        original.rename(saved)
        restored=restore_missing_media(self.cfg,"snapshot")
        self.assertEqual(restored,original)
        reopened=DB(self.cfg.db_path)
        try:
            adapter=FinanceAdapter(self.cfg,reopened,Repository(restored/"jobs.sqlite3"))
            self.assertEqual(adapter.status(self.q.job_id,self.q.fingerprint)["financial_state"],"settled")
            self.assertEqual(reopened.one("SELECT COUNT(*) FROM costs")[0],1)
            with self.assertRaises(Conflict):
                adapter.reserve(self.q.job_id,self.q.fingerprint)
        finally:
            reopened.conn.close()
        self.assertTrue((saved/"jobs.sqlite3").exists())
        with self.assertRaisesRegex(Conflict,"backup_already_exists"):
            capture(self.cfg,"snapshot")

    def test_restore_refuses_rewind_of_consent_or_receipts(self):
        self.db.conn.close()
        capture(self.cfg,"before")
        db=DB(self.cfg.db_path)
        try:
            adapter=FinanceAdapter(self.cfg,db,self.repo)
            adapter.reserve(self.q.job_id,self.q.fingerprint)
            adapter.release(self.q.job_id,self.q.fingerprint,confirmed_refusal=True)
        finally:
            db.conn.close()
        live=self.repo.path.parent
        live.rename(live.with_name("preserved"))
        with self.assertRaisesRegex(Conflict,"cloud_restore_financial_history_changed"):
            restore_missing_media(self.cfg,"before")
        self.assertFalse(live.exists())

    def test_refuse_unresolved_and_corrupted_bundle(self):
        self.adapter.reserve(self.q.job_id,self.q.fingerprint)
        self.adapter.mark_uncertain(self.q.job_id,self.q.fingerprint)
        self.db.conn.close()
        db=DB(self.cfg.db_path)
        try:
            pass
        finally:
            db.conn.close()
        with self.assertRaisesRegex(Conflict,"unresolved_finance_backup"):
            capture(self.cfg,"unresolved")
        db=DB(self.cfg.db_path)
        try:
            FinanceAdapter(self.cfg,db,self.repo).reconcile(self.q.job_id,self.q.fingerprint,0,invoice_checked=True,session=self.session)
        finally:
            db.conn.close()
        dest=capture(self.cfg,"valid")
        (dest/"multimedia"/"jobs.sqlite3").write_bytes(b"corrupt")
        with self.assertRaises(Conflict):
            verify(self.cfg,"valid")
        self.assertTrue(self.repo.path.is_file())
