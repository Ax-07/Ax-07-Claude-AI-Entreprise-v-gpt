"""Native cross-branch marketing recipe on temporary, fictional profiles only."""
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import wave
import os

ROOT=Path(__file__).resolve().parents[1]
PINS={
    "socle": "decec1656121627c65d074d47e47991a8b130504",
    "studio": "1ea79384df4c3581407ce39901c950066e959e9d",
    "cloud": "ae5bf4c1e26639646c1a27c59b991c85c743ffeb",
    "automation": "900a210146e6fd47780d2be5e804c5cd2012f26c"
}
BASE=ROOT/".native-marketing"
for folder,sha in PINS.items():
    actual=subprocess.check_output(["git","-C",str(BASE/folder),"rev-parse","HEAD"],text=True).strip()
    if actual!=sha: raise RuntimeError("Unexpected native source: "+folder)
# Use the actual host, not the legacy common implementation of the CRM branch.
sys.path.insert(0,str(BASE/"socle"))
import ai_studio
for folder in ("studio","cloud","automation"):
    ai_studio.__path__.append(str(BASE/folder/"ai_studio"))
ai_studio.__path__.append(str(ROOT/"ai_studio"))

from ai_studio.config import load_config
from ai_studio.db import DB
from ai_studio import medias, module_native_backup as native
from ai_studio.studio.repository import Store, uid, EMPTY_LICENSE
from ai_studio.studio import media
from ai_studio.studio.integration import transfer_media
from ai_studio.studio.render.jobs import Queue
from ai_studio.studio.render.worker import run_one
from ai_studio.multimedia.repository import Repository as CloudRepository
from ai_studio.multimedia.contracts import Request
from ai_studio.multimedia.service import Service
from ai_studio.multimedia.studio_source import verified_media_reference
from ai_studio.automation.workflows import Repository
from ai_studio.automation.engine import Engine
from ai_studio.automation.business_exchange import BusinessExchange
from ai_studio.automation.connectors import Connectors
from ai_studio.business.crm import CRM, Conflict
from ai_studio.business.marketing import Marketing
from ai_studio.business.marketing_native import compose
from ai_studio.business.commercial import fingerprint
from ai_studio.video import _which

def prepared(m,kind,key,data):
    r=m.save(kind,key,0,None,"draft",data,True)
    return m.save(kind,key,r["revision"],r["digest"],"prepared",data,True)

def editorial(m):
    b=prepared(m,"brand","brand-native",{"name":"Fixture","positioning":"Fictif","tone":"Clair","language":"fr"})
    c=prepared(m,"campaign","campaign-native",{"name":"Fixture","objective":"Fictif","channel":"email",
        "start_on":"2026-11-01","end_on":"2026-12-31","segment_tag":"","brand_key":b["entity_key"],
        "brand_revision":b["revision"],"brand_digest":b["digest"]})
    i=prepared(m,"item","item-native",{"title":"Fixture","brief":"Fictif","planned_on":"2026-12-01",
        "campaign_key":c["entity_key"],"campaign_revision":c["revision"],"campaign_digest":c["digest"]})
    d=m.review(i["entity_key"],i["revision"],i["digest"],0,None,"draft","Texte fictif","",True)
    m.review(i["entity_key"],i["revision"],i["digest"],1,d["digest"],"approved","Texte fictif","Validation",True)
    return b,m.handoff(i["entity_key"])

def automation_document():
    def node(id,kind,config):
        return {"id":id,"type":kind,"type_version":1,"config":config,"position":{"x":0,"y":0}}
    return {"schema_version":1,"name":"Fixture","description":"","autonomy":3,"enabled":False,
            "nodes":[node("start","trigger.manual",{}),node("draft","agent.task",{"agent_id":"marketing","instruction":"Fictif"})],
            "edges":[{"from":"start","output":"event","to":"draft","input":"trigger"}],
            "budget":{"currency":"USD","max_run_microusd":0,"max_day_microusd":0,"max_month_microusd":0,"max_step_microusd":0},
            "limits":{"max_steps":10,"max_iterations":0,"max_parallel_steps":1,"max_duration_seconds":300,"max_retries":0}}

def hashes(root):
    return {str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest() for p in root.rglob("*") if p.is_file()}

class NativeMarketing(unittest.TestCase):
    def test_native_historical_composition_and_refusals(self):
        with tempfile.TemporaryDirectory(prefix="marketing-native-fixture-") as tmp:
            root=Path(tmp)
            (root/"config.json").write_text(json.dumps({"budget":{"daily_usd":0,"monthly_usd":0,"per_task_usd":0}}),encoding="utf-8")
            cfg=load_config(root)
            db=DB(cfg.db_path)
            try:
                store=Store(cfg)
                raw=io.BytesIO()
                with wave.open(raw,"wb") as w:
                    w.setnchannels(1);w.setsampwidth(2);w.setframerate(8000);w.writeframes(b"\0\0"*8000)
                data=raw.getvalue()
                audio=media.import_stream(cfg,store,io.BytesIO(data),"fixture.wav",len(data))
                image=cfg.data_dir/"medias"/"fixture.png"
                image.parent.mkdir(exist_ok=True)
                subprocess.run([_which(cfg,"ffmpeg"),"-y","-f","lavfi","-i","color=c=blue:s=64x64",
                    "-frames:v","1","-threads","1",str(image)],capture_output=True,check=True,timeout=30)
                mid=medias.register(cfg,db,image,"Fixture","","fixture",status="approved")
                source=db.one("SELECT sha256,updated_at FROM medias WHERE id=?",(mid,))
                asset=transfer_media(cfg,store,db,{"version":2,"kind":"socle_image","id":mid,
                    "sha256":source["sha256"],"updated_at":source["updated_at"]})["asset"]
                store.set_license(asset["id"],dict(EMPTY_LICENSE,status="owned",holder="Fixture"),EMPTY_LICENSE,expected_version=1)
                project=store.create("Studio fictif")
                project["document"]["asset_ids"]=[audio["id"],asset["id"]]
                project["document"]["tracks"]=[{"id":uid(),"type":"audio","name":"Son","locked":False,"muted":False,"hidden":False,
                    "clips":[{"id":uid(),"asset_id":audio["id"],"start":0,"source_in":0,"duration":240000}]},
                    {"id":uid(),"type":"video","name":"Image","locked":False,"muted":False,"hidden":False,
                    "clips":[{"id":uid(),"asset_id":asset["id"],"start":0,"source_in":0,"duration":240000}]}]
                project=store.change(project["id"],1,"save",project["document"])
                queue=Queue(store)
                queued=queue.enqueue(project["id"],project["revision"],"draft")
                export=run_one(cfg,queue)
                self.assertEqual(export["status"],"succeeded")
                cloud=CloudRepository(cfg.data_dir/"multimedia"/"jobs.sqlite3")
                service=Service(cloud)
                job=service.create("native-marketing",Request("demo","demo-video","text_to_video","Fixture",2,"16:9"))
                cloud.request_approval(job["id"])
                cloud.approve_demo(job["id"],job["request_hash"],"demo-approval")
                service.submit_next(job["id"]);service.poll(job["id"]);service.poll(job["id"]);service.download(job["id"])
                ref=verified_media_reference(cloud,job["id"])
                auto=cfg.data_dir/"automation.db"
                wid=Repository(auto).create(automation_document(),author="owner")
                engine=Engine(auto)
                rid=engine.start(wid,version=1,request_key=wid,mode="simulation")
                self.assertEqual(engine.run_until_blocked(rid),"succeeded")
                receipt=BusinessExchange(auto).submit({"schema_version":1,"mode":"simulation","run_id":rid,
                    "node_id":"draft","action":"commerce.dossier","source_id":None})
                connector=Connectors(auto).submit({"schema_version":1,"contract_version":1,"mode":"simulation",
                    "connector":"fixture.mail","action":"preview_draft","source_id":receipt["id"],"confirmed":True})
                for table in ("sales","tasks","costs","approvals"):
                    self.assertEqual(db.one("SELECT COUNT(*) FROM "+table)[0],0)
            finally: db.conn.close()
            bundle,digest=native.capture(cfg,"marketing-fixture")
            demo=DB(root/"marketing-demo.sqlite")
            try:
                demo.kv_set("crm_demo_initialized","1")
                m=Marketing(demo,CRM(demo));brand,handoff=editorial(m)
                args={"item_key":"item-native","expected_handoff_digest":handoff["digest"],
                    "bundle_name":"marketing-fixture","bundle_digest":digest,"studio_export_id":queued["id"],
                    "cloud_references":[ref],"automation_receipt_id":connector["id"],"confirm":True}
                before=hashes(bundle);logical=list(demo.conn.iterdump())
                result=compose(m,cfg,**args)
                self.assertEqual(result["digest"],fingerprint({k:v for k,v in result.items() if k!="digest"}))
                self.assertEqual(result["studio"]["sha256"],export["result"]["sha256"])
                self.assertEqual(result["cloud"],[ref])
                self.assertEqual(result["automation"]["receipt_digest"],connector["receipt_digest"])
                self.assertFalse(result["authorization"]);self.assertFalse(result["campaign_execution_proven"])
                self.assertEqual(result,compose(m,cfg,**args))
                for override in ({"confirm":False},{"bundle_digest":"0"*64},{"expected_handoff_digest":"0"*64},
                    {"cloud_references":[{**ref,"sha256":"0"*64}]},{"automation_receipt_id":"0"*64}):
                    with self.assertRaises((ValueError,RuntimeError)):compose(m,cfg,**{**args,**override})
                self.assertEqual(hashes(bundle),before)
                self.assertEqual(list(demo.conn.iterdump()),logical)
                m.save("brand",brand["entity_key"],brand["revision"],brand["digest"],"archived",brand["data"],True)
                with self.assertRaises(Conflict):compose(m,cfg,**args)
                self.assertEqual(hashes(bundle),before)
                output=ROOT/"artifacts"/"marketing-native"
                output.mkdir(parents=True,exist_ok=True)
                (output/"marketing-native-evidence.json").write_text(json.dumps(result,ensure_ascii=True,sort_keys=True,indent=2),encoding="utf-8")
                (output/"manifest.json").write_text(json.dumps({"pins":PINS,"bundle_digest":digest,
                    "evidence_digest":result["digest"],"authorization":False,"external_effect":False},sort_keys=True,indent=2),encoding="utf-8")
            finally:demo.conn.close()

if __name__=="__main__":
    result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(NativeMarketing))
    raise SystemExit(0 if result.wasSuccessful() and result.testsRun==1 and not result.skipped else 1)
