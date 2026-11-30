"""Recettes croisées obligatoires avec les sources métiers épinglées par la CI.

Aucune branche n'est fusionnée. Les imports de packages sont limités à quatre
checkouts en lecture seule et ne sont utilisés que par ce lanceur de tests.
"""
import hashlib
import importlib.util
import io
import os
from pathlib import Path
import subprocess
import sys
import unittest
import wave

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
sys.path.insert(0,str(ROOT/"tests"))

REFS={
    "studio":("studio","383ddbd1c8e2b0c8fa9d510538d5f1da760b1e40"),
    "automation":("automation","7b7f1610ea11224db573b5fb518a660bd17e3625"),
    "multimedia":("cloud","09f697f0d2d030f10e6f3e57196f6028b65f5553"),
    "business":("crm","7c8d514ee481dde993e2b6556f4b63a77ade7494"),
}


def mount():
    import ai_studio
    for package,(folder,sha) in REFS.items():
        checkout=ROOT/".native-p2"/folder
        actual=subprocess.check_output(["git","-C",str(checkout),"rev-parse","HEAD"],text=True).strip()
        if actual!=sha:
            raise RuntimeError("Source métier inattendue: "+package)
        path=checkout/"ai_studio"/package
        name="ai_studio."+package
        spec=importlib.util.spec_from_file_location(name,path/"__init__.py",submodule_search_locations=[str(path)])
        module=importlib.util.module_from_spec(spec)
        sys.modules[name]=module
        spec.loader.exec_module(module)
        setattr(ai_studio,package,module)


mount()
from ai_studio import auth, backup, module_native_backup as nb, module_authorization as ma
from ai_studio.config import load_config
from ai_studio.db import DB
from ai_studio.module_maintenance import CoordinationError
from ai_studio.process_lock import MaintenanceBusy
from ai_studio.studio.repository import Store
from ai_studio.studio import media
from ai_studio.automation.workflows import Repository as AutomationRepository
from ai_studio.multimedia.repository import Repository as CloudRepository
from ai_studio.multimedia.contracts import Request, Conflict as CloudConflict
from ai_studio.multimedia.finance import FinanceAdapter
from ai_studio.multimedia.service import Service
from ai_studio.business.crm import CRM
from test_core import Base
from test_module_authorization import AuthMixin


def automation_document():
    def node(id,kind,config):
        return {"id":id,"type":kind,"type_version":1,"config":config,"position":{"x":0,"y":0}}
    return {"schema_version":1,"name":"Fixture","description":"","autonomy":3,"enabled":False,
            "nodes":[node("start","trigger.manual",{}),
                     node("research","agent.task",{"agent_id":"recherche","instruction":"Fictif"}),
                     node("review","control.approval",{"action":"accept_draft"})],
            "edges":[{"from":"start","output":"event","to":"research","input":"trigger"},
                     {"from":"research","output":"result","to":"review","input":"document"}],
            "budget":{"currency":"USD","max_run_microusd":0,"max_day_microusd":0,"max_month_microusd":0,"max_step_microusd":0},
            "limits":{"max_steps":10,"max_iterations":0,"max_parallel_steps":1,"max_duration_seconds":300,"max_retries":0}}


class NativeCoordinationTest(AuthMixin,Base):
    def setUp(self):
        super().setUp()
        self.init_case()
        self.cfg.data["budget"].update(daily_usd=5,monthly_usd=5,per_task_usd=5)
        self.cfg.data["missions"]["max_usd_per_mission"]=5
        self.store=Store(self.cfg)
        raw=io.BytesIO()
        with wave.open(raw,"wb") as w:
            w.setnchannels(1);w.setsampwidth(2);w.setframerate(8000);w.writeframes(b"\0\0"*8000)
        data=raw.getvalue()
        self.asset=media.import_stream(self.cfg,self.store,io.BytesIO(data),"fixture.wav",len(data))
        self.project=self.store.create("Studio fictif")
        self.auto=AutomationRepository(self.cfg.data_dir/"automation.db")
        self.wid=self.auto.create(automation_document(),author="owner")
        self.cloud=CloudRepository(self.cfg.data_dir/"multimedia"/"jobs.sqlite3")
        service=Service(self.cloud)
        self.job=service.create("native-test",Request("demo","demo-video","text_to_video","Fixture",2,"16:9"))
        self.cloud.request_approval(self.job["id"])
        self.cloud.approve_demo(self.job["id"],self.job["request_hash"],"demo-approval")
        service.submit_next(self.job["id"])
        service.poll(self.job["id"])
        service.poll(self.job["id"])
        self.media=service.download(self.job["id"])
        # Même contrat financier natif que la branche Cloud, sans transport.
        adapter=FinanceAdapter(self.cfg,self.db,self.cloud)
        task=self.db.add_task("Mission financière fictive","creative",objective_id=self.db.add_objective("Fictif"))
        paid=self.cloud.create_runway_simulation("native-finance",Request("runway","gen4.5","text_to_video","Fixture",2,"16:9"))
        self.quote=adapter.prepare(paid["id"],task)
        adapter.authorize(self.quote.job_id,self.quote.fingerprint,confirmed=True,session=auth.get_key(self.cfg))
        adapter.reserve(self.quote.job_id,self.quote.fingerprint)
        adapter.settle(self.quote.job_id,self.quote.fingerprint,120000)
        self.cloud.cancel_local(paid["id"])
        self.crm=CRM(self.db)
        self.cid=self.crm.contact("demo@example.invalid","Fictif")
        req=self.propose()
        self.approve(req)
        with self.reserve(req) as reservation:
            reservation.settle(.01)
        self.aid=req["id"]

    def snapshot(self):
        self.db.conn.close()
        return nb.capture(self.cfg,"bundle")

    def move_stores(self):
        preserved=self.dir/"preserved"
        preserved.mkdir()
        for key in nb.TARGETS:
            (self.cfg.data_dir/key).rename(preserved/key)

    def test_roundtrip_actual_stores_and_common_receipt(self):
        dest,digest=self.snapshot()
        self.assertEqual(nb.verify(self.cfg,"bundle",digest)["stores"],list(nb.TARGETS))
        before=backup._sha256(self.cfg.db_path)
        with self.assertRaisesRegex(CoordinationError,"existant"):
            nb.restore_missing(self.cfg,"bundle",digest,confirmed=True)
        self.move_stores()
        self.assertEqual(nb.restore_missing(self.cfg,"bundle",digest,confirmed=True),list(nb.TARGETS))
        self.assertEqual(backup._sha256(self.cfg.db_path),before)
        self.assertEqual(Store(self.cfg).get(self.project["id"]),self.project)
        self.assertEqual(Store(self.cfg).media_list()[0]["sha256"],self.asset["sha256"])
        self.assertEqual(AutomationRepository(self.cfg.data_dir/"automation.db").get(self.wid)["document"],automation_document())
        self.assertEqual(Service(CloudRepository(self.cfg.data_dir/"multimedia"/"jobs.sqlite3")).download(self.job["id"])["sha256"],self.media["sha256"])
        self.db=DB(self.cfg.db_path)
        self.assertEqual(CRM(self.db).search()[0]["id"],self.cid)
        self.assertEqual(ma.receipt(self.cfg,self.db,self.aid)["reservation"]["state"],"settled")
        adapter=FinanceAdapter(self.cfg,self.db,CloudRepository(self.cfg.data_dir/"multimedia"/"jobs.sqlite3"))
        self.assertEqual(adapter.status(self.quote.job_id,self.quote.fingerprint)["financial_state"],"settled")
        with self.assertRaises(CloudConflict):
            adapter.reserve(self.quote.job_id,self.quote.fingerprint)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM costs")[0],2)

    def test_divergence_and_wrong_manifest_refused(self):
        dest,digest=self.snapshot()
        self.move_stores()
        with self.assertRaisesRegex(CoordinationError,"Empreinte"):
            nb.restore_missing(self.cfg,"bundle","0"*64,confirmed=True)
        self.db=DB(self.cfg.db_path)
        self.db.add_objective("Après capture")
        self.db.conn.close()
        with self.assertRaisesRegex(CoordinationError,"Historique commun"):
            nb.restore_missing(self.cfg,"bundle",digest,confirmed=True)
        self.assertFalse(any((self.cfg.data_dir/k).exists() for k in nb.TARGETS))

    def test_interprocess_crash_rolls_back_missing_stores(self):
        dest,digest=self.snapshot()
        self.move_stores()
        p=subprocess.run([sys.executable,str(Path(__file__).resolve()),"--crash",str(self.dir),digest],
                         capture_output=True,text=True,timeout=120)
        self.assertEqual(p.returncode,83,p.stderr)
        with self.assertRaises(MaintenanceBusy):
            DB(self.cfg.db_path)
        keep=backup.recover_restore(self.cfg)
        self.assertTrue((keep/"studio-arrangement.restauration-interrompue").is_dir())
        self.assertFalse(any((self.cfg.data_dir/k).exists() for k in nb.TARGETS))
        self.assertEqual(nb.restore_missing(self.cfg,"bundle",digest,confirmed=True),list(nb.TARGETS))

    def test_live_and_pending_cloud_refused(self):
        with self.assertRaises(MaintenanceBusy):
            nb.capture(self.cfg,"busy")
        self.cloud.create("pending",Request("demo","demo-video","text_to_video","Fixture",2,"16:9"))
        self.db.conn.close()
        with self.assertRaisesRegex(CoordinationError,"Cloud non terminale"):
            nb.capture(self.cfg,"pending")
        self.assertFalse((self.cfg.data_dir/nb.ROOT/"pending").exists())


if __name__=="__main__":
    if len(sys.argv)>1 and sys.argv[1]=="--crash":
        cfg=load_config(Path(sys.argv[2]))
        original=os.rename
        def crash(source,dest):
            if Path(source).name=="automation.db.restauration":
                os._exit(83)
            return original(source,dest)
        nb.os.rename=crash
        nb.restore_missing(cfg,"bundle",sys.argv[3],confirmed=True)
        raise SystemExit(84)
    unittest.main(verbosity=2)
