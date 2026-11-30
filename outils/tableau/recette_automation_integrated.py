"""Additional Automation-specific assertions on real, disposable P2 stores."""
import subprocess
import sys
import unittest
from pathlib import Path
from outils import recette_native_p2 as base
from ai_studio import backup, module_native_backup as nb, module_authorization as ma
from ai_studio.automation.workflows import Repository
from ai_studio.automation.native_contract import HostMaintenance, validate_store
from ai_studio.automation.scheduler import Scheduler
from ai_studio.automation.library import Library
from ai_studio.automation.connectors import Connectors
from ai_studio.module_maintenance import CoordinationError
from ai_studio.process_lock import MaintenanceBusy, journal_path
from ai_studio.db import DB

class AutomationIntegratedTest(base.NativeCoordinationTest):
    def assert_replayed(self):
        path=self.cfg.data_dir/"automation.db"
        self.assertEqual(Repository(path).get(self.wid)["document"],base.automation_document())
        self.assertEqual(Library(path).instantiate("fixture",1,self.instance_body),self.instance)
        self.assertEqual(Connectors(path).submit(self.connector_body),self.connector)
        self.db=DB(self.cfg.db_path)
        self.assertEqual(ma.receipt(self.cfg,self.db,self.aid)["reservation"]["state"],"settled")
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM costs")[0],2)

    def test_missing_native_store_cannot_reinitialize_before_restore(self):
        _,digest=self.snapshot()
        self.move_stores()
        path=self.cfg.data_dir/"automation.db"
        before=self.cfg.db_path.read_bytes()
        with self.assertRaises(HostMaintenance):
            Repository(path)
        self.assertFalse(path.exists())
        self.assertEqual(nb.restore_missing(self.cfg,"bundle",digest,confirmed=True),list(nb.TARGETS))
        self.assertEqual(self.cfg.db_path.read_bytes(),before)
        self.assert_replayed()

    def test_paused_schedule_blocks_actual_native_capture(self):
        path=self.cfg.data_dir/"automation.db"
        scheduler=Scheduler(path)
        item=scheduler.create(self.wid,version=1,request_key="native-schedule",
                              definition={"kind":"event","topic":"demo"},mode="simulation")
        self.db.conn.close()
        with self.assertRaisesRegex(CoordinationError,"Planification Automation"):
            nb.capture(self.cfg,"paused")
        self.assertFalse((self.cfg.data_dir/nb.ROOT/"paused").exists())
        scheduler.control(item["id"],action="disable",expected_revision=item["revision"])
        _,digest=nb.capture(self.cfg,"disabled")
        self.assertEqual(nb.verify(self.cfg,"disabled",digest)["stores"],list(nb.TARGETS))
        with nb._offline(self.cfg),nb._freeze_sqlite(path):
            self.assertEqual(validate_store(path)["non_disabled_schedules"],0)

    def test_crash_after_native_automation_publication_preserves_p0(self):
        _,digest=self.snapshot()
        self.move_stores()
        common=self.cfg.db_path.read_bytes()
        path=self.cfg.data_dir/"automation.db"
        script="""
import os,sys
from pathlib import Path
from outils import recette_native_p2
from ai_studio import module_native_backup as nb
from ai_studio.config import load_config
cfg=load_config(Path(sys.argv[1]))
original=os.rename
def crash(source,dest):
    result=original(source,dest)
    if Path(source).name=='automation.db.restauration':
        os._exit(85)
    return result
nb.os.rename=crash
nb.restore_missing(cfg,'bundle',sys.argv[2],confirmed=True)
raise SystemExit(86)
"""
        result=subprocess.run([sys.executable,"-B","-c",script,str(self.dir),digest],
                              capture_output=True,timeout=120)
        self.assertEqual(result.returncode,85,result.stderr)
        self.assertTrue(path.exists())
        self.assertTrue(journal_path(self.cfg.db_path).exists())
        with self.assertRaises(HostMaintenance):
            Repository(path)
        with self.assertRaises(MaintenanceBusy):
            DB(self.cfg.db_path)
        keep=backup.recover_restore(self.cfg)
        self.assertTrue((keep/"automation.db.restauration-interrompue").is_file())
        self.assertTrue((keep/"studio-arrangement.restauration-interrompue").is_dir())
        self.assertFalse(any((self.cfg.data_dir/k).exists() for k in nb.TARGETS))
        self.assertEqual(nb.restore_missing(self.cfg,"bundle",digest,confirmed=True),list(nb.TARGETS))
        self.assertEqual(self.cfg.db_path.read_bytes(),common)
        self.assert_replayed()

if __name__=="__main__":
    names=("test_missing_native_store_cannot_reinitialize_before_restore",
           "test_paused_schedule_blocks_actual_native_capture",
           "test_crash_after_native_automation_publication_preserves_p0")
    suite=unittest.TestSuite(AutomationIntegratedTest(name) for name in names)
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    if result.testsRun!=len(names) or result.skipped or not result.wasSuccessful():
        raise SystemExit(1)
