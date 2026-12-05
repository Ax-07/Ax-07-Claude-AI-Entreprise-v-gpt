"""Témoin P2 et capture multibase fictive : aucune donnée réelle."""
import json
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

from ai_studio import backup, module_authorization as ma, module_snapshot as ms, module_witness as mw
from ai_studio.db import DB
from ai_studio.module_maintenance import module_access
from test_core import Base
from test_server import ServerBase
from test_module_authorization import AuthMixin


class WitnessTest(AuthMixin, Base):
    def setUp(self):
        super().setUp()
        self.init_case()

    def test_missing_database_with_witness_refuses_recreation_and_restore(self):
        req = self.propose()
        self.approve(req)
        with self.reserve(req) as reservation:
            reservation.settle(.01)
        backup.make_backup(self.cfg, self.db, "after")
        self.db.conn.close()
        self.cfg.db_path.rename(self.cfg.data_dir / "retained.sqlite")
        with self.assertRaises(mw.WitnessError):
            DB(self.cfg.db_path)
        self.assertFalse(self.cfg.db_path.exists())
        with self.assertRaises(backup.BackupError):
            backup.restore(self.cfg, "after", force=True)
        self.assertFalse(self.cfg.db_path.exists())

    def test_old_database_and_missing_witness_fail_closed(self):
        req = self.propose()
        self.approve(req)
        backup.make_backup(self.cfg, self.db, "before")
        with self.reserve(req) as reservation:
            reservation.settle(.01)
        self.db.conn.close()
        original = self.cfg.data_dir / "retained.sqlite"
        self.cfg.db_path.rename(original)
        shutil.copy2(backup.backup_dir(self.cfg) / "before" / "studio.db", self.cfg.db_path)
        with self.assertRaises(mw.WitnessError):
            DB(self.cfg.db_path)
        self.cfg.db_path.unlink()
        original.rename(self.cfg.db_path)
        mw.location(self.cfg.db_path).unlink()
        with self.assertRaises(mw.WitnessError):
            DB(self.cfg.db_path)

    def test_crash_after_seal_before_commit_fails_closed(self):
        req = self.propose()
        self.approve(req)
        script = """
import json,os,sys
from pathlib import Path
from ai_studio.config import load_config
from ai_studio.db import DB
from ai_studio.tools import ToolContext
from ai_studio import module_witness as mw
from ai_studio.module_authorization import reserve_authorized
cfg=load_config(Path(sys.argv[1])); db=DB(cfg.db_path); req=json.loads(sys.argv[2])
ctx=ToolContext(cfg,db,'pdg',db.task(req['payload']['task_id']),['pdg'])
original=mw.seal
def crash(path,conn):
    original(path,conn)
    os._exit(79)
mw.seal=crash
with reserve_authorized(ctx,req['id'],req['payload'],asset_id='asset-test',revision=1,fixture_content=b'fictif'):
    pass
"""
        p = subprocess.run([sys.executable, "-c", script, str(self.dir), json.dumps(req)],
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 79, p.stderr)
        self.assertEqual(self.db.approval(req["id"])["status"], "approved")
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_operations")[0], 0)
        with self.assertRaises(mw.WitnessError):
            with self.reserve(req):
                self.fail("reprise non sûre")

    def test_ledger_terminal_tampering_refused(self):
        req = self.propose()
        self.approve(req)
        with self.reserve(req) as reservation:
            reservation.settle(.01)
        self.db.run("UPDATE costs SET usd=0")
        with self.assertRaises(mw.WitnessError):
            with self.reserve(req):
                self.fail("reprise non sûre")


class FixtureBackupTest(Base):
    def test_offline_multibase_restore_and_legacy_refusal(self):
        backup.make_backup(self.cfg, self.db, "legacy")
        ms.fixture_write(self.cfg, 1, b"version 1")
        with self.assertRaises(backup.BackupError):
            backup.make_backup(self.cfg, self.db, "online")
        self.db.conn.close()
        with module_access(self.cfg):
            with self.assertRaises(backup.BackupError):
                backup.make_offline_backup(self.cfg, "blocked")
        archive = backup.make_offline_backup(self.cfg, "coordinated")
        self.assertEqual(json.loads((archive / "manifeste.json").read_text())["version"], 4)
        self.assertEqual(backup.verify_dir(archive), [])
        ms.fixture_write(self.cfg, 2, b"version 2")
        with self.assertRaises(backup.BackupError):
            backup.restore(self.cfg, "legacy", force=True)
        backup.restore(self.cfg, "coordinated", force=True)
        self.db = DB(self.cfg.db_path)
        path = self.cfg.data_dir / ms.STORE
        self.assertEqual((path / "document.txt").read_bytes(), b"version 1")
        self.assertTrue(ms.validate_tree(path))

    def test_abrupt_multibase_restore_recovers_original_pair(self):
        ms.fixture_write(self.cfg, 1, b"version 1")
        self.db.conn.close()
        backup.make_offline_backup(self.cfg, "coordinated")
        ms.fixture_write(self.cfg, 2, b"version 2")
        db = DB(self.cfg.db_path)
        try:
            db.add_objective("Après capture")
        finally:
            db.conn.close()
        script = """
import os,sys
from pathlib import Path
from ai_studio.config import load_config
from ai_studio import backup, module_snapshot as ms
cfg=load_config(Path(sys.argv[1]))
original=os.replace
def crash(source,dest):
    if Path(source).name == ms.STORE + '.restauration':
        os._exit(81)
    return original(source,dest)
backup.os.replace=crash
backup.restore(cfg,'coordinated',force=True)
"""
        proc = subprocess.run([sys.executable, "-c", script, str(self.dir)],
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 81, proc.stderr)
        from ai_studio.process_lock import MaintenanceBusy
        with self.assertRaises(MaintenanceBusy):
            DB(self.cfg.db_path)
        self.assertIsNotNone(backup.recover_restore(self.cfg))
        self.db = DB(self.cfg.db_path)
        self.assertEqual(self.db.one("SELECT text FROM objectives")[0], "Après capture")
        self.assertEqual((self.cfg.data_dir / ms.STORE / "document.txt").read_bytes(), b"version 2")
        self.assertTrue(ms.validate_tree(self.cfg.data_dir / ms.STORE))

    def test_inconsistent_fixture_archive_refused(self):
        ms.fixture_write(self.cfg, 1, b"version 1")
        self.db.conn.close()
        archive = backup.make_offline_backup(self.cfg, "coordinated")
        import zipfile
        with zipfile.ZipFile(archive / ms.ARCHIVE, "a") as z:
            z.writestr("../foreign", "fictif")
        manifest = archive / "manifeste.json"
        data = json.loads(manifest.read_text())
        data["files"][ms.ARCHIVE] = {"size": (archive / ms.ARCHIVE).stat().st_size,
                                     "sha256": backup._sha256(archive / ms.ARCHIVE)}
        manifest.write_text(json.dumps(data))
        self.assertTrue(backup.verify_dir(archive))
        with self.assertRaises(backup.BackupError):
            backup.restore(self.cfg, "coordinated", force=True)
        self.db = DB(self.cfg.db_path)
        self.assertEqual((self.cfg.data_dir / ms.STORE / "document.txt").read_bytes(), b"version 1")


class OwnerPageTest(ServerBase):
    def test_owner_page_and_list_session(self):
        for path in ("/module-finance", "/module-finance.html", "/api/module-finance"):
            self.assertEqual(self.req("GET", path, session=False)[0], 401)
            self.assertEqual(self.req("GET", path)[0], 200)
        self.assertEqual(self.req("GET", "/api/module-finance")[1], [])
