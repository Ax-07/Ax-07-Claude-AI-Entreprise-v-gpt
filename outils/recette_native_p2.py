"""Recettes croisées obligatoires avec les sources métiers épinglées par la CI.

Aucune branche n'est fusionnée. Les imports de packages sont limités à quatre
checkouts en lecture seule et ne sont utilisés que par ce lanceur de tests.
"""
import hashlib
import importlib.util
import io
import os
import sqlite3
from contextlib import closing
from datetime import date,timedelta
from pathlib import Path
import subprocess
import sys
import unittest
import wave

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
sys.path.insert(0,str(ROOT/"tests"))

REFS={
    "studio":("studio","812958fb44689ad86e571c6076d87bfe0cc25128"),
    "automation":("automation","f51433c99926d530b975ccfdb6efc04546571dfc"),
    "multimedia":("cloud","05ecf7c28542e627fd7b277e1daaacb265526d1a"),
    "business":("crm","74ab7b468187671fae3a0ef519bedcd58be59634"),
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
from ai_studio import auth, backup, medias, module_native_backup as nb, module_authorization as ma
from ai_studio import module_coordination as mc
from ai_studio.config import load_config
from ai_studio.db import DB
from ai_studio.module_maintenance import CoordinationError
from ai_studio.process_lock import MaintenanceBusy
from ai_studio.studio.repository import Store, uid, EMPTY_LICENSE
from ai_studio.studio import media
from ai_studio.studio.integration import transfer_media, reconcile_source
from ai_studio.studio.render.jobs import Queue
from ai_studio.studio.render.worker import run_one
from ai_studio.automation.workflows import Repository as AutomationRepository
from ai_studio.automation.library import Library
from ai_studio.automation.connectors import Connectors
from ai_studio.automation.engine import Engine
from ai_studio.automation.business_exchange import BusinessExchange
from ai_studio.multimedia.repository import Repository as CloudRepository
from ai_studio.multimedia.contracts import Request, Conflict as CloudConflict
from ai_studio.multimedia.finance import FinanceAdapter
from ai_studio.multimedia.service import Service
from ai_studio.multimedia.catalog import TRANSCRIPT_FORMAT, AUDIO_FORMAT
from ai_studio.multimedia.studio_source import verified_media_reference, revalidate_reference
from ai_studio.multimedia.transcript_fixture import inspect_transcript
from ai_studio.multimedia.locking import operation_lock
from ai_studio.video import _which
from ai_studio.business.crm import CRM
from ai_studio.business.commercial import Commercial
from ai_studio.business.billing import Billing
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


def billed_fixture(db,crm,cid):
    db.kv_set("crm_demo_initialized","1")
    c=Commercial(db,crm)
    offer=c.propose_offer("P2-FIXTURE",{"name":"Service P2 fictif","kind":"service",
          "description":"Prestation de démonstration","price_cents":101,"tax_bps":2000,
          "agent":"atelier","delay_hours":72})
    offer=c.decide_offer(offer["offer_id"],offer["revision"],offer["pending_version"]["digest"],"approve",True)
    due=(date.today()+timedelta(days=30)).isoformat()
    q=c.save_quote(cid,1,{"lines":[{"offer_id":offer["offer_id"],"version_id":offer["current_version"]["id"],
           "quantity":3,"discount_bps":1000}],"valid_until":due,"terms":"Conditions fictives",
           "delivery":"Délai fictif","fee_cents":25,"fee_tax_bps":2000})
    for decision in ("submit","validate","accept"):
        q=c.decide_quote(q["id"],q["revision"],q["version"]["digest"],decision,True)
    order=c.convert(q["id"],q["revision"],q["version"]["digest"],True)
    billing=Billing(db,crm)
    doc=billing.plan(order["id"],order["digest"],0,due,due,"Conditions fictives")[0]
    doc=billing.issue(doc["id"],doc["revision"],doc["version"]["digest"],True)
    v=doc["version"]["digest"]
    payment=billing.propose_payment(doc["id"],v,358,"p2-payment")
    payment=billing.decide_payment(payment["id"],payment["revision"],payment["digest"],"approve",True)
    billing.apply_event(payment["id"],billing.fixture_event(payment["id"],"succeeded"),True)
    credit=billing.credit(doc["id"],v,120,"Avoir après paiement",True)
    credit=billing.issue(credit["id"],credit["revision"],credit["version"]["digest"],True)
    refund=billing.propose_refund(doc["id"],v,payment["id"],credit["id"],120,"p2-refund")
    refund=billing.decide_payment(refund["id"],refund["revision"],refund["digest"],"approve",True)
    event=billing.fixture_event(refund["id"],"succeeded")
    result=billing.apply_event(refund["id"],event,True)
    return billing,doc,order,refund,event,result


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
        # Image réelle de recette, transférée par le port natif et versionnée.
        image=self.cfg.data_dir/"medias"/"fixture.png"
        image.parent.mkdir(exist_ok=True)
        subprocess.run([_which(self.cfg,"ffmpeg"),"-y","-f","lavfi","-i","color=c=blue:s=64x64",
                        "-frames:v","1","-threads","1",str(image)],capture_output=True,check=True,timeout=30)
        mid=medias.register(self.cfg,self.db,image,"Fixture","","fixture",status="approved")
        source=self.db.one("SELECT sha256,updated_at FROM medias WHERE id=?",(mid,))
        transfer=transfer_media(self.cfg,self.store,self.db,{"version":2,"kind":"socle_image","id":mid,
                                 "sha256":source["sha256"],"updated_at":source["updated_at"]})
        self.image=transfer["asset"]
        self.mid=mid
        self.store.set_license(self.image["id"],dict(EMPTY_LICENSE,status="owned",holder="Fixture"),EMPTY_LICENSE,expected_version=1)
        project=self.store.create("Studio fictif")
        project["document"]["asset_ids"]=[self.asset["id"],self.image["id"]]
        project["document"]["tracks"]=[{"id":uid(),"type":"audio","name":"Son","locked":False,"muted":False,"hidden":False,
            "clips":[{"id":uid(),"asset_id":self.asset["id"],"start":0,"source_in":0,"duration":240000}]},
            {"id":uid(),"type":"video","name":"Image","locked":False,"muted":False,"hidden":False,
            "clips":[{"id":uid(),"asset_id":self.image["id"],"start":0,"source_in":0,"duration":240000}]}]
        self.project=self.store.change(project["id"],1,"save",project["document"])
        self.auto=AutomationRepository(self.cfg.data_dir/"automation.db")
        self.wid=self.auto.create(automation_document(),author="owner")
        library=Library(self.cfg.data_dir/"automation.db")
        values={"name":"Fictif","duration_seconds":300}
        self.template=library.save("fixture",0,{"schema_version":1,"enabled":False,"recipe":"research","defaults":values},mode="simulation")
        preview=library.preview("fixture",1,values,mode="simulation")
        self.instance_body={"mode":"simulation","request_key":"native-instance","parameters":values,
                            "preview_digest":preview["preview_digest"],"confirmed":True}
        self.instance=library.instantiate("fixture",1,self.instance_body)
        doc=automation_document()
        doc["nodes"]=doc["nodes"][:2]
        doc["edges"]=doc["edges"][:1]
        doc["nodes"][1]["config"]["agent_id"]="ventes"
        wid=self.auto.create(doc,author="owner")
        engine=Engine(self.cfg.data_dir/"automation.db")
        rid=engine.start(wid,version=1,request_key=wid,mode="simulation")
        self.assertEqual(engine.run_until_blocked(rid),"succeeded")
        receipt=BusinessExchange(self.cfg.data_dir/"automation.db").submit({"schema_version":1,"mode":"simulation",
                    "run_id":rid,"node_id":"research","action":"core.mission","source_id":None})
        self.connector_body={"schema_version":1,"contract_version":1,"mode":"simulation","connector":"fixture.github",
                             "action":"preview_issue","source_id":receipt["id"],"confirmed":True}
        self.connector=Connectors(self.cfg.data_dir/"automation.db").submit(self.connector_body)
        self.cloud=CloudRepository(self.cfg.data_dir/"multimedia"/"jobs.sqlite3")
        service=Service(self.cloud)
        self.job=service.create("native-test",Request("demo","demo-video","text_to_video","Fixture",2,"16:9"))
        self.cloud.request_approval(self.job["id"])
        self.cloud.approve_demo(self.job["id"],self.job["request_hash"],"demo-approval")
        service.submit_next(self.job["id"])
        service.poll(self.job["id"])
        service.poll(self.job["id"])
        self.media=service.download(self.job["id"])
        self.transcript_request=Request("elevenlabs","fixture-stt","speech_to_text","Fictional transcription",2,TRANSCRIPT_FORMAT,"fixture-audio")
        self.transcript_job=service.create("native-transcript",self.transcript_request)
        self.cloud.request_approval(self.transcript_job["id"])
        self.cloud.approve_demo(self.transcript_job["id"],self.transcript_job["request_hash"],"transcript-approval")
        service.submit_next(self.transcript_job["id"])
        service.poll(self.transcript_job["id"])
        service.poll(self.transcript_job["id"])
        self.transcript=service.download(self.transcript_job["id"])
        self.assertEqual(self.transcript["state"],"verified")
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
        queue=Queue(self.store)
        queued=queue.enqueue(self.project["id"],self.project["revision"],"draft")
        export=run_one(self.cfg,queue)
        self.assertEqual(export["status"],"succeeded")
        dest,digest=self.snapshot()
        self.assertEqual(nb.verify(self.cfg,"bundle",digest)["stores"],list(nb.TARGETS))
        before=backup._sha256(self.cfg.db_path)
        with self.assertRaisesRegex(CoordinationError,"existant"):
            nb.restore_missing(self.cfg,"bundle",digest,confirmed=True)
        self.move_stores()
        self.assertEqual(nb.restore_missing(self.cfg,"bundle",digest,confirmed=True),list(nb.TARGETS))
        self.assertEqual(backup._sha256(self.cfg.db_path),before)
        self.assertEqual(Store(self.cfg).get(self.project["id"]),self.project)
        self.assertIn(self.asset["sha256"],{row["sha256"] for row in Store(self.cfg).media_list()})
        restored=Queue(Store(self.cfg))
        self.assertEqual(restored.get(queued["id"]),export)
        self.assertIsNone(run_one(self.cfg,restored))
        self.assertEqual(backup._sha256(restored.root/export["result"]["filename"]),export["result"]["sha256"])
        self.assertEqual(AutomationRepository(self.cfg.data_dir/"automation.db").get(self.wid)["document"],automation_document())
        library=Library(self.cfg.data_dir/"automation.db")
        self.assertEqual(library.get("fixture",1),self.template)
        self.assertEqual(library.instantiate("fixture",1,self.instance_body),self.instance)
        self.assertEqual(Connectors(self.cfg.data_dir/"automation.db").submit(self.connector_body),self.connector)
        with Store(self.cfg).transaction() as conn:
            from ai_studio.studio.provenance import history
            self.assertEqual(len(history(conn,self.image["id"])["versions"]),2)
        self.assertEqual(Service(CloudRepository(self.cfg.data_dir/"multimedia"/"jobs.sqlite3")).download(self.job["id"])["sha256"],self.media["sha256"])
        restored_cloud=CloudRepository(self.cfg.data_dir/"multimedia"/"jobs.sqlite3")
        result=Service(restored_cloud).download(self.transcript_job["id"])
        self.assertEqual(result["sha256"],self.transcript["sha256"])
        json_path=restored_cloud.path.with_name(restored_cloud.path.name+".media")/result["token"]/"result.json"
        self.assertEqual(inspect_transcript(json_path.read_bytes(),self.transcript_request)["language"],"fr")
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
        # Sidecar fictif orphelin : ni suppression ni écrasement par l'hôte.
        sidecar=self.cfg.data_dir/"automation.db-journal"
        sidecar.write_bytes(b"fixture interrupted journal")
        with self.assertRaises(CoordinationError):
            nb.restore_missing(self.cfg,"bundle",digest,confirmed=True)
        self.assertEqual(sidecar.read_bytes(),b"fixture interrupted journal")
        sidecar.unlink()  # uniquement le faux fichier créé par cette recette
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

    def test_locked_cloud_inventory_and_tampered_json(self):
        live=self.cloud.path.parent
        with operation_lock(live/"jobs.sqlite3.operation.lock"):
            inv=nb._inventory(live,exclude=nb.CLOUD_LOCKS)
            self.assertNotIn("jobs.sqlite3.operation.lock",inv)
            self.assertIn("jobs.sqlite3",inv)
        path=self.cloud.path.with_name(self.cloud.path.name+".media")/self.transcript["token"]/"result.json"
        path.write_bytes(b"{}")
        self.db.conn.close()
        with self.assertRaises((ValueError,RuntimeError)):
            nb.capture(self.cfg,"corrupt")
        self.assertFalse((self.cfg.data_dir/nb.ROOT/"corrupt").exists())

    def test_pending_export_and_missing_result_refused(self):
        queue=Queue(self.store)
        job=queue.enqueue(self.project["id"],self.project["revision"],"draft")
        self.db.conn.close()
        with self.assertRaisesRegex(CoordinationError,"Export Studio non couvert"):
            nb.capture(self.cfg,"pending")
        result=run_one(self.cfg,queue)
        self.assertEqual(result["status"],"succeeded")
        (queue.root/result["result"]["filename"]).rename(queue.root/"preserved.mp4")
        with self.assertRaisesRegex(CoordinationError,"Export Studio non couvert"):
            nb.capture(self.cfg,"missing")
        self.assertFalse((self.cfg.data_dir/nb.ROOT/"missing").exists())

    def test_revoked_source_restores_only_restricted_history(self):
        # Le propriétaire a retiré l'approbation de cette fixture. Sans
        # décision restrictive Studio, le bundle doit rester interdit.
        self.db.run("UPDATE medias SET status='rejected' WHERE id=?",(self.mid,))
        self.db.conn.close()
        with self.assertRaisesRegex(CoordinationError,"Provenance Studio"):
            nb.capture(self.cfg,"unreconciled")
        self.db=DB(self.cfg.db_path)
        decision=reconcile_source(self.cfg,self.store,self.db,self.image["id"],expected_version=2,confirmed=True)
        self.assertEqual(decision["status"],"restricted")
        dest,digest=self.snapshot()
        self.move_stores()
        nb.restore_missing(self.cfg,"bundle",digest,confirmed=True)
        restored=Store(self.cfg)
        with restored.transaction() as conn:
            from ai_studio.studio.provenance import history
            versions=history(conn,self.image["id"])["versions"]
            self.assertEqual(len(versions),3)
            self.assertEqual(versions[-1]["license"]["status"],"restricted")
        from ai_studio.studio.models import StudioError
        with self.assertRaises(StudioError):
            Queue(restored).enqueue(self.project["id"],self.project["revision"],"draft")

    def test_billing_and_native_cloud_references_survive_roundtrip(self):
        billing,doc,order,refund,event,result=billed_fixture(self.db,self.crm,self.cid)
        board=billing.board()
        self.assertEqual(board["orders"][0]["billing_summary"]["net_received_cents"],238)
        refs=[verified_media_reference(self.cloud,self.job["id"])]
        service=Service(self.cloud)
        for key,request in (("png",Request("demo","demo-image","text_to_image","Fixture",1,"1:1")),
                            ("wav",Request("elevenlabs","fixture-tts","text_to_speech","Fixture",2,AUDIO_FORMAT,"fixture-voice-a"))):
            job=service.create(key,request)
            self.cloud.request_approval(job["id"])
            self.cloud.approve_demo(job["id"],job["request_hash"],"approval-"+key)
            service.submit_next(job["id"])
            service.poll(job["id"])
            service.poll(job["id"])
            self.assertEqual(service.download(job["id"])["state"],"verified")
            refs.append(verified_media_reference(self.cloud,job["id"]))
        with self.assertRaises(CloudConflict):
            verified_media_reference(self.cloud,self.transcript_job["id"])
        self.assertTrue(all(ref["rights_granted"] is False for ref in refs))
        dest,digest=self.snapshot()
        before=backup._sha256(self.cfg.db_path)
        self.move_stores()
        nb.restore_missing(self.cfg,"bundle",digest,confirmed=True)
        self.assertEqual(backup._sha256(self.cfg.db_path),before)
        repo=CloudRepository(self.cfg.data_dir/"multimedia"/"jobs.sqlite3")
        for ref in refs:
            self.assertEqual(revalidate_reference(repo,ref),ref)
        self.db=DB(self.cfg.db_path)
        restored=Billing(self.db,CRM(self.db))
        self.assertEqual(restored.board(),board)
        self.assertEqual(restored.apply_event(refund["id"],event,True),result)
        self.assertEqual([r[0] for r in self.db.q("SELECT amount_cents FROM sales ORDER BY id")],[358,-120])
        self.assertEqual(restored.c.mission(order["id"])["status"],"paused")
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM costs")[0],2)

    def test_live_and_pending_cloud_refused(self):
        with self.assertRaises(MaintenanceBusy):
            nb.capture(self.cfg,"busy")
        self.cloud.create("pending",Request("demo","demo-video","text_to_video","Fixture",2,"16:9"))
        self.db.conn.close()
        with self.assertRaisesRegex(CoordinationError,"Cloud non terminale"):
            nb.capture(self.cfg,"pending")
        self.assertFalse((self.cfg.data_dir/nb.ROOT/"pending").exists())


class BillingGuardTest(Base):
    def test_legacy_and_native_receipt_tampering_refused(self):
        crm=CRM(self.db)
        cid=crm.contact("billing@example.invalid","Client fictif")
        billing,doc,order,refund,event,result=billed_fixture(self.db,crm,cid)
        archive=self.dir/"billing-proof.sqlite"
        with closing(sqlite3.connect(archive)) as copy:
            self.db.conn.backup(copy)
        self.db.conn.close()
        mc.guard_shared_restore(self.cfg,archive)
        with closing(mc._open(archive)) as saved:
            nb._billing_check(saved)
        # Alter only the disposable archived receipt. All CRM tables stay
        # identical: this is the formerly uncovered restore boundary.
        with closing(sqlite3.connect(archive)) as copy:
            copy.execute("DROP TRIGGER crm_billing_sales_no_update")
            copy.execute("UPDATE sales SET amount_cents=-119 WHERE id=?",("hq-demo-payment-"+str(refund["id"]),))
            copy.commit()
        with self.assertRaisesRegex(CoordinationError,"Reçus de facturation CRM"):
            mc.guard_shared_restore(self.cfg,archive)
        with closing(mc._open(archive)) as saved:
            with self.assertRaisesRegex(CoordinationError,"facturation CRM"):
                nb._billing_check(saved)
        self.db=DB(self.cfg.db_path)
        self.assertEqual(Billing(self.db,CRM(self.db)).balance(doc["id"])["net_received_cents"],238)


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
    program=unittest.main(verbosity=2,exit=False)
    result=program.result
    if result.testsRun!=9 or result.skipped:
        raise SystemExit("Recette native incomplète : 9 tests requis sans exclusion.")
    raise SystemExit(0 if result.wasSuccessful() else 1)
