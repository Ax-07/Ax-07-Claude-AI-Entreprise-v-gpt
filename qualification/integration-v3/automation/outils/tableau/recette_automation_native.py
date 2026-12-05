"""V10 host-boundary and representative P0 payload recipes.

The real native coordinator is not patched, and its V9 refusal must remain.
The P2 fixture carrier is in a separate disposable profile, never a renamed
Automation store; the actual native source fixture remains intact.
"""
import os
import subprocess
import sys
from pathlib import Path
from ai_studio import backup, module_snapshot as ms, module_native_backup as nb, module_authorization as ma
from ai_studio.automation.native_contract import validate_store, HostMaintenance
from ai_studio.automation.offline_recovery import FixtureArchive, OfflineRefusal
from ai_studio.automation.design import candidate
from ai_studio.automation.workflows import Repository
from ai_studio.automation.scheduler import Scheduler
from ai_studio.automation.engine import Engine
from ai_studio.automation.library import Library
from ai_studio.module_maintenance import CoordinationError, require_covered
from ai_studio.process_lock import acquire, MaintenanceBusy, journal_path
from ai_studio.db import DB
from test_core import Base
from test_module_authorization import AuthMixin

class NativeAutomationBoundaryTest(Base):
    def test_repository_transaction_and_initialization_obey_p0(self):
        path=self.cfg.data_dir/"automation.db"
        repo=Repository(path)
        wid=repo.create(candidate("research",None),author="owner")
        self.db.conn.close()
        before=path.read_bytes()
        script="""
import sys
from ai_studio.automation.native_contract import HostMaintenance
from ai_studio.automation.workflows import Repository
try:
    Repository(sys.argv[1])
except HostMaintenance:
    raise SystemExit(73)
raise SystemExit(74)
"""
        with acquire(self.cfg.db_path,exclusive=True):
            with self.assertRaises(HostMaintenance):
                repo.get(wid)
            result=subprocess.run([sys.executable,"-c",script,str(path)],capture_output=True,timeout=30)
            self.assertEqual(result.returncode,73,result.stderr)
        self.assertEqual(path.read_bytes(),before)
        with repo._transaction():
            with self.assertRaises(MaintenanceBusy):
                acquire(self.cfg.db_path,exclusive=True).close()
        self.assertEqual(repo.get(wid)["document"],candidate("research",None))

    def test_missing_native_store_with_sidecar_never_initialized(self):
        path=self.cfg.data_dir/"automation.db"
        self.assertFalse(path.exists())
        self.db.conn.close()
        for suffix in ("-journal","-wal","-shm"):
            sidecar=Path(str(path)+suffix)
            evidence=b"fixture orphan SQLite evidence"
            sidecar.write_bytes(evidence)
            try:
                with self.assertRaises(HostMaintenance):
                    Repository(path)
                self.assertFalse(path.exists())
                self.assertEqual(sidecar.read_bytes(),evidence)
            finally:
                # Only this disposable test's own synthetic sidecar.
                sidecar.unlink()
        self.assertFalse(path.exists())

    def test_v10_callback_under_native_freeze_and_v9_veto(self):
        path=self.cfg.data_dir/"automation.db"
        repo=Repository(path)
        wid=repo.create(candidate("video",None),author="owner")
        scheduler=Scheduler(path)
        schedule=scheduler.create(wid,version=1,request_key="native",definition={"kind":"event","topic":"demo"},mode="simulation")
        self.db.conn.close()
        with nb._offline(self.cfg),nb._freeze_sqlite(path):
            with self.assertRaises(OfflineRefusal):
                validate_store(path)
        scheduler.control(schedule["id"],action="disable",expected_revision=schedule["revision"])
        before=path.read_bytes()
        common=self.cfg.db_path.read_bytes()
        with nb._offline(self.cfg),nb._freeze_sqlite(path):
            self.assertEqual(validate_store(path)["schema_version"],10)
            self.assertFalse(validate_store(path)["global_restore_allowed"])
            with self.assertRaises(CoordinationError):
                nb._automation_check(path)
            with self.assertRaises(CoordinationError):
                require_covered(self.cfg)
        with self.assertRaises(CoordinationError):
            nb.capture(self.cfg,"v10-refused")
        self.assertFalse((self.cfg.data_dir/nb.ROOT/"v10-refused").exists())
        self.assertEqual(path.read_bytes(),before)
        self.assertEqual(self.cfg.db_path.read_bytes(),common)

class PayloadCoordinationTest(AuthMixin,Base):
    def test_representative_v10_payload_p0_restore_and_crash(self):
        self.init_case()
        req=self.propose()
        self.approve(req)
        with self.reserve(req) as reservation:
            reservation.settle(.01)
        with FixtureArchive() as source, FixtureArchive() as newer:
            lib=Library(source.path)
            doc={"schema_version":1,"enabled":False,"recipe":"research",
                 "defaults":{"name":"Fixture P0","duration_seconds":300}}
            lib.save("demo",0,doc,mode="simulation")
            params=doc["defaults"]
            p=lib.preview("demo",1,params,mode="simulation")
            body={"mode":"simulation","request_key":"instance","parameters":params,
                  "preview_digest":p["preview_digest"],"confirmed":True}
            instance=lib.instantiate("demo",1,body)
            engine=Engine(source.path)
            rid=engine.start(instance["workflow_id"],version=1,request_key="run",mode="simulation")
            self.assertEqual(engine.run_until_blocked(rid),"succeeded")
            old,digest=source.capture()
            Repository(newer.path).create(candidate("video",None),author="owner")
            recent,recent_digest=newer.capture()
            source_before=source.path.read_bytes()
            # This is P0's own fixture carrier, NOT the native store.
            self.assertFalse((self.cfg.data_dir/"automation.db").exists())
            ms.fixture_write(self.cfg,1,old)
            self.db.conn.close()
            saved=backup.make_offline_backup(self.cfg,"automation-payload")
            self.assertEqual(backup.verify_dir(saved),[])
            ms.fixture_write(self.cfg,2,recent)
            script="""
import os,sys
from pathlib import Path
from ai_studio.config import load_config
from ai_studio import backup,module_snapshot as ms
cfg=load_config(Path(sys.argv[1]))
original=os.replace
def crash(source,dest):
    if Path(source).name==ms.STORE+'.restauration':
        os._exit(81)
    return original(source,dest)
backup.os.replace=crash
backup.restore(cfg,'automation-payload',force=True)
"""
            result=subprocess.run([sys.executable,"-c",script,str(self.dir)],capture_output=True,timeout=90)
            self.assertEqual(result.returncode,81,result.stderr)
            self.assertTrue(journal_path(self.cfg.db_path).exists())
            with self.assertRaises(MaintenanceBusy):
                DB(self.cfg.db_path)
            with self.assertRaises(HostMaintenance):
                Repository(self.cfg.data_dir/"automation.db")
            self.assertFalse((self.cfg.data_dir/"automation.db").exists())
            backup.recover_restore(self.cfg)
            self.assertEqual((self.cfg.data_dir/ms.STORE/"document.txt").read_bytes(),recent)
            self.assertTrue(ms.validate_tree(self.cfg.data_dir/ms.STORE))
            backup.restore(self.cfg,"automation-payload",force=True)
            self.assertEqual((self.cfg.data_dir/ms.STORE/"document.txt").read_bytes(),old)
            restored=source.restore(old,expected_digest=digest,confirmed=True)
            self.assertEqual(Library(restored).instantiate("demo",1,body),instance)
            self.assertEqual(Engine(restored).get(rid)["state"],"succeeded")
            self.assertEqual(source.path.read_bytes(),source_before)
            self.db=DB(self.cfg.db_path)
            self.assertEqual(ma.receipt(self.cfg,self.db,req["id"])["reservation"]["state"],"settled")
            self.assertEqual(self.db.one("SELECT COUNT(*) FROM costs")[0],1)
            self.assertFalse((self.cfg.data_dir/"automation.db").exists())
