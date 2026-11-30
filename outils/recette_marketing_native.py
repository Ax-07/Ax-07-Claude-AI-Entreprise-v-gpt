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
import shutil
from contextlib import closing
import sqlite3

ROOT=Path(__file__).resolve().parents[1]
PINS={
    "socle": "decec1656121627c65d074d47e47991a8b130504",
    "studio": "1ea79384df4c3581407ce39901c950066e959e9d",
    "cloud": "ae5bf4c1e26639646c1a27c59b991c85c743ffeb",
    "automation": "ff29cc99973e57a75854d87f83cd016739860ef0"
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
from ai_studio.multimedia.studio_source import verified_media_reference, _read_source
from ai_studio.multimedia.media import media_filename
from ai_studio.multimedia.repository import Repository as NativeCloudRepository
from ai_studio.automation.workflows import Repository
from ai_studio.automation.engine import Engine
from ai_studio.automation.business_exchange import BusinessExchange
from ai_studio.automation.connectors import Connectors
from ai_studio.business.crm import CRM, Conflict
from ai_studio.business.marketing import Marketing
from ai_studio.business.marketing_native import compose, compose_linked, compose_media, anchor_instruction
from ai_studio.business.commercial import fingerprint
from ai_studio.module_coordination import _open, _regular
from ai_studio.automation.validation import canonical as auto_canonical, parse as auto_parse
from ai_studio.studio.provenance import history as provenance_history
from ai_studio.video import _which

def prepared(m,kind,key,data):
    r=m.save(kind,key,0,None,"draft",data,True)
    return m.save(kind,key,r["revision"],r["digest"],"prepared",data,True)

def editorial(m,channel="email",suffix="native"):
    b=prepared(m,"brand","brand-"+suffix,{"name":"Fixture","positioning":"Fictif","tone":"Clair","language":"fr"})
    c=prepared(m,"campaign","campaign-"+suffix,{"name":"Fixture","objective":"Fictif","channel":channel,
        "start_on":"2026-11-01","end_on":"2026-12-31","segment_tag":"","brand_key":b["entity_key"],
        "brand_revision":b["revision"],"brand_digest":b["digest"]})
    i=prepared(m,"item","item-"+suffix,{"title":"Fixture","brief":"Fictif","planned_on":"2026-12-01",
        "campaign_key":c["entity_key"],"campaign_revision":c["revision"],"campaign_digest":c["digest"]})
    d=m.review(i["entity_key"],i["revision"],i["digest"],0,None,"draft","Texte fictif","",True)
    m.review(i["entity_key"],i["revision"],i["digest"],1,d["digest"],"approved","Texte fictif","Validation",True)
    return b,m.handoff(i["entity_key"])

def automation_document(instruction="Fictif"):
    def node(id,kind,config):
        return {"id":id,"type":kind,"type_version":1,"config":config,"position":{"x":0,"y":0}}
    return {"schema_version":1,"name":"Fixture","description":"","autonomy":3,"enabled":False,
            "nodes":[node("start","trigger.manual",{}),node("draft","agent.task",{"agent_id":"marketing","instruction":instruction})],
            "edges":[{"from":"start","output":"event","to":"draft","input":"trigger"}],
            "budget":{"currency":"USD","max_run_microusd":0,"max_day_microusd":0,"max_month_microusd":0,"max_step_microusd":0},
            "limits":{"max_steps":10,"max_iterations":0,"max_parallel_steps":1,"max_duration_seconds":300,"max_retries":0}}

def mail_receipt(path,instruction):
    wid=Repository(path).create(automation_document(instruction),author="owner")
    engine=Engine(path)
    rid=engine.start(wid,version=1,request_key=wid,mode="simulation")
    if engine.run_until_blocked(rid)!="succeeded": raise AssertionError("Simulation native échouée")
    receipt=BusinessExchange(path).submit({"schema_version":1,"mode":"simulation","run_id":rid,
        "node_id":"draft","action":"commerce.dossier","source_id":None})
    return Connectors(path).submit({"schema_version":1,"contract_version":1,"mode":"simulation",
        "connector":"fixture.mail","action":"preview_draft","source_id":receipt["id"],"confirmed":True})


def write_json(path,value):
    path.write_text(json.dumps(value,ensure_ascii=True,sort_keys=True,indent=2),encoding="utf-8")


def export_raw_proofs(bundle,output,evidence,editorial_handoff):
    # Only the disposable fixtures from this recipe, not an export port for
    # real profiles. Include bytes and native preimages for independent audit.
    studio=evidence["studio"]
    shutil.copyfile(bundle/"studio-arrangement"/"exports"/studio["id"]/"result.mp4",output/"studio-fixture.mp4")
    with closing(_open(bundle/"studio-arrangement"/"projects.sqlite3")) as db:
        db.row_factory=sqlite3.Row
        provenance=[provenance_history(db,x["asset_id"]) for x in studio["license_evidence"]]
    for ref,record in zip(studio["license_evidence"],provenance):
        assert fingerprint(record)==ref["provenance_digest"]
    write_json(output/"studio-provenance.json",provenance)
    p2=json.loads((bundle/"manifest.json").read_text(encoding="utf-8"))
    media_paths={"studio-fixture.mp4":("studio-arrangement/exports/"+studio["id"]+"/result.mp4")}
    cloud_db=bundle/"multimedia"/"jobs.sqlite3"
    cloud_preimages=[]
    for index,ref in enumerate(evidence["cloud"]):
        # Resolve exactly the same filename as the native validator. No glob,
        # guessed suffix, alternate store or first matching file.
        assert _read_source(cloud_db,ref["id"],immutable=True)==ref
        with closing(_open(cloud_db)) as db:
            db.row_factory=sqlite3.Row
            job=NativeCloudRepository._get(db,ref["id"])
            request_raw=job["request_json"]
            request=Request(**json.loads(request_raw))
            attempt=db.execute("SELECT * FROM media_attempts WHERE job_id=? AND attempt=?",
                               (ref["id"],ref["attempt"])).fetchone()
            assert attempt is not None and attempt["state"]=="verified"
            cloud_preimages.append({"id":ref["id"],"revision":job["revision"],
                "request":json.loads(request_raw),"request_sha256":job["request_hash"],
                "attempt":{k:attempt[k] for k in ("attempt","token","state","sha256","size_bytes","width","height","duration_ms")}})
        folder=cloud_db.with_name(cloud_db.name+".media")/ref["token"]
        source=folder/media_filename(request)
        _regular(folder.parent,directory=True);_regular(folder,directory=True);_regular(source)
        rel=source.relative_to(bundle).as_posix()
        assert p2["files"].get(rel)==ref["sha256"], "Média Cloud absent du manifeste natif exact: "+rel
        target=output/("cloud-fixture-"+str(index)+".mp4")
        shutil.copyfile(source,target)
        assert hashlib.sha256(target.read_bytes()).hexdigest()==ref["sha256"]
        assert target.stat().st_size==ref["size_bytes"]
        media_paths[target.name]=rel
    write_json(output/"media-source-paths.json",media_paths)
    write_json(output/"cloud-native-preimages.json",cloud_preimages)
    with closing(_open(bundle/"studio-arrangement"/"exports.sqlite3")) as db:
        db.row_factory=sqlite3.Row
        row=db.execute("SELECT * FROM export_jobs WHERE id=?",(studio["id"],)).fetchone()
        assert row is not None and row["status"]=="succeeded"
        write_json(output/"studio-export-preimage.json",{"id":row["id"],"project_id":row["project_id"],
            "revision":row["revision"],"status":row["status"],"plan":json.loads(row["plan"]),"result":json.loads(row["result"])})
    assert hashlib.sha256((output/"studio-fixture.mp4").read_bytes()).hexdigest()==studio["sha256"]
    assert (output/"studio-fixture.mp4").stat().st_size==studio["size_bytes"]
    shutil.copyfile(bundle/"manifest.json",output/"p2-manifest.json")
    assert hashlib.sha256((output/"p2-manifest.json").read_bytes()).hexdigest()==evidence["bundle_digest"]
    export_automation_preimages(bundle,output,evidence,"automation-native-preimages.json")
    write_json(output/"editorial-handoff.json",editorial_handoff)


def export_automation_preimages(bundle,output,evidence,filename):
    with closing(_open(bundle/"automation.db")) as db:
        db.row_factory=sqlite3.Row
        connector=db.execute("SELECT * FROM automation_connector_receipts WHERE id=?",(evidence["automation"]["id"],)).fetchone()
        result=auto_parse(connector["result"]);request=auto_parse(connector["request"])
        source=db.execute("SELECT * FROM automation_business_exchanges WHERE id=?",(result["source_id"],)).fetchone()
        source_result=auto_parse(source["receipt"]);source_request=auto_parse(source["request"])
        rev=Repository._revision(db,result["workflow_id"],result["version"])
        step=db.execute("SELECT output FROM automation_steps WHERE run_id=? AND node_id=?",(result["run_id"],result["node_id"])).fetchone()
        assert hashlib.sha256(auto_canonical([request,result])).hexdigest()==connector["digest"]==evidence["automation"]["receipt_digest"]
        assert hashlib.sha256(auto_canonical([source_request,source_result])).hexdigest()==source["digest"]==result["source_digest"]
        assert hashlib.sha256(auto_canonical(rev["document"])).hexdigest()==rev["digest"]
        assert hashlib.sha256(step["output"]).hexdigest()==source_result["output_digest"]
        write_json(output/filename,{"connector":{"request":request,"result":result,"digest":connector["digest"]},
            "source":{"request":source_request,"result":source_result,"digest":source["digest"]},
            "workflow":rev["document"],"workflow_digest":rev["digest"],"output":auto_parse(step["output"])})


def hashes(root):
    return {str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest() for p in root.rglob("*") if p.is_file()}

class NativeMarketing(unittest.TestCase):
    def test_native_historical_composition_and_refusals(self):
        with tempfile.TemporaryDirectory(prefix="marketing-native-fixture-") as tmp:
            root=Path(tmp)
            (root/"config.json").write_text(json.dumps({"budget":{"daily_usd":0,"monthly_usd":0,"per_task_usd":0}}),encoding="utf-8")
            cfg=load_config(root)
            demo_path=root/"marketing-demo.sqlite"
            demo=DB(demo_path)
            try:
                demo.kv_set("crm_demo_initialized","1")
                m=Marketing(demo,CRM(demo))
                brand,handoff=editorial(m)
                media_brand,media_handoff=editorial(m,"video","video-native")
                extra_media={channel:editorial(m,channel,channel+"-native") for channel in ("web","social")}
            finally:demo.conn.close()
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
                connector=mail_receipt(auto,"Fictif")
                linked_connector=mail_receipt(auto,anchor_instruction(handoff["digest"]))
                for table in ("sales","tasks","costs","approvals"):
                    self.assertEqual(db.one("SELECT COUNT(*) FROM "+table)[0],0)
            finally: db.conn.close()
            bundle,digest=native.capture(cfg,"marketing-fixture")
            demo=DB(demo_path)
            try:
                m=Marketing(demo,CRM(demo))
                self.assertEqual(handoff,m.handoff("item-native"))
                self.assertEqual(media_handoff,m.handoff("item-video-native"))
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
                # Unrelated historical receipt cannot pass the strict link port.
                with self.assertRaises(Conflict):compose_linked(m,cfg,**args)
                linked_args={**args,"automation_receipt_id":linked_connector["id"]}
                linked=compose_linked(m,cfg,**linked_args)
                self.assertTrue(linked["editorial_link_proven"])
                self.assertEqual(linked["automation"]["editorial_anchor"]["editorial_digest"],handoff["digest"])
                self.assertFalse(linked["campaign_execution_proven"])
                self.assertFalse(linked["authorization"])
                self.assertEqual(linked,compose_linked(m,cfg,**linked_args))
                media_args={k:v for k,v in args.items() if k!="automation_receipt_id"}
                with self.assertRaises(Conflict):compose_media(m,cfg,**media_args)
                media_args.update(item_key="item-video-native",expected_handoff_digest=media_handoff["digest"])
                media_evidence=compose_media(m,cfg,**media_args)
                self.assertEqual(media_evidence["channel"],"video")
                self.assertIsNone(media_evidence["automation"])
                self.assertFalse(media_evidence["editorial_link_proven"])
                self.assertFalse(media_evidence["authorization"])
                with self.assertRaises(Conflict):compose_linked(m,cfg,**media_args,automation_receipt_id=linked_connector["id"])
                other_proofs={}
                for channel,(parent,hand) in extra_media.items():
                    self.assertEqual(m.handoff(hand["item"]["key"]),hand)
                    channel_args={**media_args,"item_key":hand["item"]["key"],"expected_handoff_digest":hand["digest"]}
                    proof=compose_media(m,cfg,**channel_args)
                    self.assertEqual(proof["channel"],channel)
                    self.assertEqual(proof["editorial_digest"],hand["digest"])
                    self.assertIsNone(proof["automation"])
                    self.assertFalse(proof["editorial_link_proven"])
                    self.assertFalse(proof["campaign_execution_proven"])
                    self.assertFalse(proof["authorization"])
                    self.assertFalse(proof["external_effect"])
                    self.assertEqual(proof,compose_media(m,cfg,**channel_args))
                    with self.assertRaises(Conflict):compose_linked(m,cfg,**channel_args,automation_receipt_id=linked_connector["id"])
                    other_proofs[channel]=proof
                for proof in (linked,media_evidence,*other_proofs.values()):
                    self.assertEqual(proof["digest"],fingerprint({k:v for k,v in proof.items() if k!="digest"}))
                for override in ({"confirm":False},{"cloud_references":[ref,ref]},{"bundle_digest":"0"*64},
                                 {"expected_handoff_digest":"0"*64}):
                    with self.assertRaises((ValueError,RuntimeError)):compose_linked(m,cfg,**{**linked_args,**override})
                for override in ({"confirm":False},{"bundle_digest":"0"*64},{"expected_handoff_digest":"0"*64},
                    {"cloud_references":[{**ref,"sha256":"0"*64}]},{"automation_receipt_id":"0"*64}):
                    with self.assertRaises((ValueError,RuntimeError)):compose(m,cfg,**{**args,**override})
                self.assertEqual(hashes(bundle),before)
                self.assertEqual(list(demo.conn.iterdump()),logical)
                m.save("brand",brand["entity_key"],brand["revision"],brand["digest"],"archived",brand["data"],True)
                with self.assertRaises(Conflict):compose(m,cfg,**args)
                with self.assertRaises(Conflict):compose_linked(m,cfg,**linked_args)
                self.assertEqual(hashes(bundle),before)
                output=ROOT/"artifacts"/"marketing-native"
                output.mkdir(parents=True,exist_ok=True)
                write_json(output/"marketing-native-evidence.json",result)
                write_json(output/"marketing-native-linked-evidence.json",linked)
                write_json(output/"marketing-native-media-evidence.json",media_evidence)
                write_json(output/"media-editorial-handoff.json",media_handoff)
                for channel,proof in other_proofs.items():
                    write_json(output/("marketing-native-"+channel+"-evidence.json"),proof)
                    write_json(output/(channel+"-editorial-handoff.json"),extra_media[channel][1])
                export_raw_proofs(bundle,output,linked,handoff)
                export_automation_preimages(bundle,output,result,"automation-unlinked-preimages.json")
                self.assertEqual(hashes(bundle),before)
                files={p.name:{"sha256":hashlib.sha256(p.read_bytes()).hexdigest(),"size":p.stat().st_size}
                       for p in sorted(output.iterdir()) if p.is_file() and p.name!="manifest.json"}
                write_json(output/"manifest.json",{"schema_version":2,"pins":PINS,"bundle_digest":digest,
                    "evidence_digest":result["digest"],"linked_evidence_digest":linked["digest"],
                    "media_evidence_digest":media_evidence["digest"],"channel_evidence_digests":{k:v["digest"] for k,v in other_proofs.items()},"files":files,
                    "authorization":False,"external_effect":False})
            finally:demo.conn.close()

if __name__=="__main__":
    result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(NativeMarketing))
    raise SystemExit(0 if result.wasSuccessful() and result.testsRun==1 and not result.skipped else 1)
