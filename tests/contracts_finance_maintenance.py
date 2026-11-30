"""Actual common CLI/backup with the additive integration seam; no paid paths."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ai_studio import auth,backup
from ai_studio.config import load_config
from ai_studio.db import DB
from ai_studio.multimedia.contracts import Conflict,Request
from ai_studio.multimedia.finance import FinanceAdapter
from ai_studio.multimedia.repository import Repository
from ai_studio.multimedia.recovery_guard import marker_path
from ai_studio.multimedia.maintenance_cli import inspect_recovery


class RealMaintenance(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.cfg=load_config(Path(temp.name))
        self.cfg.data["budget"].update(daily_usd=5,monthly_usd=5,per_task_usd=5)
        self.cfg.data["missions"]["max_usd_per_mission"]=5
        db=DB(self.cfg.db_path)
        self.repo=Repository(self.cfg.data_dir/"multimedia"/"jobs.sqlite3")
        adapter=FinanceAdapter(self.cfg,db,self.repo)
        task=db.add_task("Fictional","creative")
        job=self.repo.create_runway_simulation("maintenance",Request("runway","gen4.5","text_to_video","Fixture",2,"16:9"))
        self.quote=adapter.prepare(job["id"],task)
        adapter.authorize(self.quote.job_id,self.quote.fingerprint,confirmed=True,session=auth.get_key(self.cfg))
        adapter.reserve(self.quote.job_id,self.quote.fingerprint)
        adapter.settle(self.quote.job_id,self.quote.fingerprint,120000)
        db.conn.close()

    def cli(self,*args,ok=True):
        from ai_studio import __main__ as cli
        with patch.object(cli,"load_config",return_value=self.cfg),patch.object(cli,"_out") as output:
            if ok:
                cli.main(list(args))
            else:
                with self.assertRaises(SystemExit) as exc:
                    cli.main(list(args))
                self.assertEqual(exc.exception.code,1)
            return " ".join(str(c.args[0]) for c in output.call_args_list)

    def test_common_commands_route_and_preserve_receipts(self):
        dest=backup.make_offline_backup(self.cfg,"common-route")
        self.assertEqual(dest.parent.name,"creative-snapshots")
        self.cli("sauvegarder","--hors-ligne","--creative","--nom","owner-route")
        self.assertIn("owner-route",self.cli("sauvegardes","--creative"))
        self.cli("verifier-sauvegarde","owner-route","--creative")
        self.cli("restaurer","owner-route","--creative",ok=False)
        self.cli("restaurer","owner-route","--creative","--confirmer",ok=False)
        self.repo.path.parent.rename(self.cfg.data_dir/"preserved")
        # No legacy full restore, even with force or missing Creative directory.
        with self.assertRaises(backup.BackupError):
            backup.restore(self.cfg,"anything",force=True)
        with self.assertRaises(backup.BackupError):
            backup.recover_restore(self.cfg)
        self.cli("restaurer","owner-route","--creative","--confirmer")
        db=DB(self.cfg.db_path)
        try:
            a=FinanceAdapter(self.cfg,db,Repository(self.repo.path))
            self.assertEqual(a.status(self.quote.job_id,self.quote.fingerprint)["financial_state"],"settled")
            with self.assertRaises(Conflict):
                a.reserve(self.quote.job_id,self.quote.fingerprint)
        finally:
            db.conn.close()

    def test_lost_ledger_inspection_only_and_recreated_db_refused(self):
        backup.make_offline_backup(self.cfg,"last-known")
        self.cfg.db_path.rename(self.cfg.data_dir/"preserved-studio.db")
        self.assertEqual(inspect_recovery(self.cfg,"last-known")["ledger"],"missing")
        self.assertIn("blocked",self.cli("recuperer-finances-creative","last-known"))
        self.cli("restaurer","last-known","--creative","--confirmer",ok=False)
        self.cli("status",ok=False)
        self.assertFalse(self.cfg.db_path.exists())
        self.assertTrue(marker_path(self.cfg).is_file())
        # Even if an outside component recreates the DB, the surviving binding refuses finance.
        db=DB(self.cfg.db_path)
        try:
            with self.assertRaisesRegex(Conflict,"creative_financial_recovery_required"):
                FinanceAdapter(self.cfg,db,self.repo)
            self.assertEqual(db.one("SELECT COUNT(*) FROM costs")[0],0)
        finally:
            db.conn.close()
        self.assertTrue((self.cfg.data_dir/"preserved-studio.db").is_file())

    def test_lost_marker_cannot_be_regenerated_over_existing_history(self):
        marker=marker_path(self.cfg)
        marker.rename(marker.with_name("preserved-binding"))
        self.cli("status",ok=False)
        db=DB(self.cfg.db_path)
        try:
            with self.assertRaisesRegex(Conflict,"creative_financial_recovery_required"):
                FinanceAdapter(self.cfg,db,self.repo)
            self.assertFalse(marker.exists())
            self.assertEqual(db.one("SELECT COUNT(*) FROM costs")[0],1)
        finally:
            db.conn.close()


    def test_incoming_creative_ledger_refused_in_fresh_profile(self):
        import shutil
        from ai_studio.multimedia.backup_bridge import capture
        archive=capture(self.cfg,"source")
        with tempfile.TemporaryDirectory() as target:
            cfg=load_config(Path(target))
            dest=backup.backup_dir(cfg)/"incoming"
            dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copytree(archive/"common",dest)
            self.assertFalse(cfg.db_path.exists())
            with self.assertRaises(backup.BackupError):
                backup.restore(cfg,"incoming",force=True)
            self.assertFalse(cfg.db_path.exists())
            self.assertTrue((dest/"studio.db").exists())
