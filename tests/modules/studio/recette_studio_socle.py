"""I1 : services P2 réels dans un assemblage de test éphémère, données fictives."""
from dataclasses import replace
import hashlib
import io
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import wave
import zlib
from unittest.mock import patch

from ai_studio import backup, medias, module_authorization as ma, module_maintenance as mm, module_snapshot as ms
from ai_studio.config import load_config
from ai_studio.db import DB
from ai_studio.studio import provenance
from ai_studio.studio.guard import import_gate
from ai_studio.studio.stream import verified_blob
from ai_studio.studio.render.jobs import Queue
from ai_studio.studio.render.worker import run_one
from ai_studio.studio.templates.repository import Catalog
from ai_studio.llm import BudgetExceeded
from ai_studio.module_contracts import ModuleRegistry, ModuleContractError
from ai_studio.process_lock import acquire, MaintenanceBusy
from ai_studio.tools import REGISTRY, allowed_tools
from ai_studio.studio import archive, integration, media
from ai_studio.studio.models import Conflict, Missing, StudioError,TICKS
from ai_studio.studio.repository import Store,EMPTY_LICENSE
from ai_studio.studio.arrangement.repository import Arrangement
from ai_studio.studio.arrangement.providers import LocalSimulation
from test_core import Base
from test_server import ServerBase
from integration.test_module_services import acquired


class FakeProvider:
    def propose(self,context):
        return LocalSimulation().propose(context)


def project(cfg):
    store=Store(cfg)
    buffer=io.BytesIO()
    with wave.open(buffer,"wb") as w:
        w.setnchannels(1);w.setsampwidth(2);w.setframerate(8000)
        w.writeframes(b"\0\0"*16000)
    data=buffer.getvalue()
    a=media.import_stream(cfg,store,io.BytesIO(data),"fictif.wav",len(data))
    store.set_license(a["id"],{**EMPTY_LICENSE,"status":"owned"},EMPTY_LICENSE)
    p=store.create("Montage I1 fictif")
    service=Arrangement(store,FakeProvider(),cfg=cfg)
    q=service.propose(p["id"],1,"Fictif",TICKS,[a["id"]])
    return store,service,p,q


def decision(p,q):
    return p["id"],q["id"],q["revision"],q["digest"]


class ReviewHTTPTest(ServerBase):
    def test_socle_owner_review_is_not_studio_approval(self):
        store,service,p,q=project(self.cfg)
        ctx=acquired(self.cfg,self.db)
        registry=ModuleRegistry()
        tools_before=set(REGISTRY);allowed_before=allowed_tools(ctx)
        manifest=integration.register_review(registry,self.cfg,store)
        self.assertEqual(manifest.contract_version,2)
        self.assertEqual(manifest.tools,("request_owner_decision",))
        self.assertEqual(set(REGISTRY),tools_before)
        self.assertEqual(allowed_tools(ctx),allowed_before)
        ref=integration.review_reference(store,p["id"],q["id"])
        for bad in ({**ref,"digest":"0"*64},{**ref,"approve":True},{**ref,"version":True}):
            with self.assertRaises(ModuleContractError):
                registry.run(manifest.id,ctx,bad)
        for bad in ({**ref,"digest":"x"*64},{**ref,"approve":True},{**ref,"version":True}):
            with self.assertRaises(StudioError):
                integration.validate_review(bad)
        # Même une référence syntaxiquement valide ne permet pas de contourner le port hôte.
        with self.assertRaises(ModuleContractError):
            registry.run(manifest.id,ctx,ref)
        with self.assertRaises(ModuleContractError):
            integration.request_review(registry,self.cfg,store,replace(ctx,allowed=frozenset()),p["id"],q["id"])
        with self.assertRaises(ModuleContractError):
            integration.request_review(registry,self.cfg,store,replace(ctx,cfg=object()),p["id"],q["id"])
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM approvals")[0],0)
        integration.request_review(registry,self.cfg,store,ctx,p["id"],q["id"])
        a=self.db.one("SELECT id,status,action,payload FROM approvals")
        self.assertEqual((a["status"],a["action"]),("pending","decision"))
        self.assertIn(q["digest"],a["payload"])
        self.assertNotIn("fictif.wav",a["payload"])
        url="/api/approvals/"+str(a["id"])
        body={"decision":"approve","note":"Relecture informative fictive"}
        self.assertEqual(self.req("POST",url,body,{"X-AI-Studio":"1"},session=False)[0],401)
        self.assertEqual(self.req("POST",url,body,{"X-AI-Studio":"1","Origin":"https://example.invalid"})[0],403)
        self.assertEqual(self.post(url,body)[0],200)
        self.assertEqual(self.db.approval(a["id"])["status"],"approved")
        self.assertEqual(service.get(p["id"],q["id"])["status"],"pending")
        with self.assertRaises(Conflict):
            service.apply(*decision(p,q))
        self.assertEqual(store.get(p["id"]),p)
        self.db.set_task(ctx.task["id"],status="done")
        with self.assertRaises(ModuleContractError):
            integration.request_review(registry,self.cfg,store,ctx,p["id"],q["id"])
        self.assertEqual(set(REGISTRY),tools_before)


class CrossContractTest(Base):
    def test_financial_fixture_uses_only_socle_r05(self):
        store,service,p,q=project(self.cfg)
        ref=integration.review_reference(store,p["id"],q["id"])
        content=json.dumps(ref,sort_keys=True,separators=(",",":")).encode()
        ctx=acquired(self.cfg,self.db)
        reference=ma.fixture_reference(q["id"],q["revision"],content)
        req=ma.propose(ctx,module_id=integration.MODULE_ID,operation_id=q["id"],micros=10000,reference=reference)
        args={"asset_id":q["id"],"revision":q["revision"],"fixture_content":content}
        with patch("ai_studio.llm._http_post_json",side_effect=AssertionError("transport interdit")) as transport:
            with self.assertRaises(ModuleContractError):
                with ma.reserve_authorized(ctx,req["id"],req["payload"],**args):
                    self.fail("autorisation absente")
            ma.decide_owner(self.cfg,self.db,req["id"],{"decision":"approve","digest":req["digest"]})
            with self.assertRaises(ModuleContractError):
                with ma.reserve_authorized(ctx,req["id"],req["payload"],**{**args,"fixture_content":b"modifie"}):
                    self.fail("référence différente")
            with ma.reserve_authorized(ctx,req["id"],req["payload"],**args) as reservation:
                reservation.settle(.005)
            self.assertEqual(ma.receipt(self.cfg,self.db,req["id"])["status"],"consumed")
            with self.assertRaises((ModuleContractError,BudgetExceeded)):
                with ma.reserve_authorized(ctx,req["id"],req["payload"],**args):
                    self.fail("rejeu")
            transport.assert_not_called()
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM costs")[0],1)
        self.assertEqual(service.get(p["id"],q["id"])["status"],"pending")
        self.assertEqual(store.get(p["id"]),p)

    def test_approved_socle_image_reference_is_opaque_and_revocable(self):
        def chunk(name,data):
            return struct.pack(">I",len(data))+name+data+struct.pack(">I",zlib.crc32(name+data)&0xffffffff)
        png=(b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",1,1,8,2,0,0,0))+
             chunk(b"IDAT",zlib.compress(b"\0\xff\0\0"))+chunk(b"IEND",b""))
        folder=medias.medias_dir(self.cfg);folder.mkdir(exist_ok=True)
        path=folder/"fictif.png";path.write_bytes(png)
        mid=medias.register(self.cfg,self.db,path,"Fictif","","fixture",status="pending")
        ref={"version":1,"kind":"socle_image","id":mid,"sha256":hashlib.sha256(png).hexdigest()}
        with self.assertRaises(StudioError):
            integration.approved_media_reference(self.cfg,self.db,ref)
        medias.decide(self.db,{"media_id":mid},True)
        self.assertEqual(integration.approved_media_reference(self.cfg,self.db,ref),ref)
        self.assertFalse(self.db.conn.in_transaction)
        self.db.conn.execute("BEGIN")
        try:
            with self.assertRaises(StudioError):
                integration.approved_media_reference(self.cfg,self.db,ref)
            self.assertTrue(self.db.conn.in_transaction)
        finally:
            self.db.conn.rollback()
        for bad in ({**ref,"path":str(path)},{**ref,"id":True},{**ref,"sha256":"0"*64}):
            with self.assertRaises(StudioError):
                integration.approved_media_reference(self.cfg,self.db,bad)
        path.write_bytes(b"modifie")
        with self.assertRaises(StudioError):
            integration.approved_media_reference(self.cfg,self.db,ref)
        path.write_bytes(png)
        medias.decide(self.db,{"media_id":mid},False)
        with self.assertRaises(StudioError):
            integration.approved_media_reference(self.cfg,self.db,ref)
        # L'hôte doit refuser un chemin hors médiathèque avant lecture.
        outside=self.dir/"outside.png";outside.write_bytes(png)
        other=medias.register(self.cfg,self.db,outside,"Fictif","","fixture",status="approved")
        with patch.object(medias,"get_approved",side_effect=AssertionError("lecture hors périmètre")):
            with self.assertRaises(StudioError):
                integration.approved_media_reference(self.cfg,self.db,{**ref,"id":other})

    def test_p0_barrier_and_global_backup_refusal_local_zip_inert(self):
        self.assertEqual(integration.backup_preflight(self.cfg)["global_coverage"],"no_dedicated_store")
        store,service,p,q=project(self.cfg)
        service.approve(*decision(p,q))
        with self.assertRaises(mm.CoordinationError):
            integration.backup_preflight(self.cfg)
        with self.assertRaises(backup.BackupError):
            backup.make_backup(self.cfg,self.db,"refuse-fixture")
        self.assertFalse((backup.backup_dir(self.cfg)/"refuse-fixture").exists())
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);target=root/"studio.zip";dest=root/"restored"
            integration.export_studio_only(self.cfg,store,target)
            archive.restore_backup(self.cfg,target,dest)
            restored=Store(SimpleNamespace(data_dir=dest,get=self.cfg.get))
            inert=Arrangement(restored)
            self.assertEqual(restored.get(p["id"]),p)
            self.assertEqual(inert.audit(p["id"])[0]["status"],"approved")
            for action in (inert.approve,inert.reject,inert.apply):
                with self.assertRaises(Missing):
                    action(*decision(p,q))
        self.db.conn.close()
        with mm.module_access(self.cfg):
            with self.assertRaises(MaintenanceBusy):
                with acquire(self.cfg.db_path,exclusive=True):
                    self.fail("maintenance simultanée")
        with acquire(self.cfg.db_path,exclusive=True):
            with self.assertRaises(MaintenanceBusy):
                integration.backup_preflight(self.cfg)
        with self.assertRaises(backup.BackupError):
            backup.make_offline_backup(self.cfg,"refuse-offline-fixture")
        # Base de test rouverte pour le tearDown de la classe du socle.
        from ai_studio.db import DB
        self.db=DB(self.cfg.db_path)


def image_fixture(cfg,db):
    def chunk(name,data):
        return struct.pack(">I",len(data))+name+data+struct.pack(">I",zlib.crc32(name+data)&0xffffffff)
    png=(b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",2,2,8,2,0,0,0))+
         chunk(b"IDAT",zlib.compress((b"\0"+b"\xff\0\0"*2)*2))+chunk(b"IEND",b""))
    folder=medias.medias_dir(cfg);folder.mkdir(exist_ok=True)
    path=folder/"transfert-fictif.png";path.write_bytes(png)
    mid=medias.register(cfg,db,path,"Fictif","","fixture",status="pending")
    medias.decide(db,{"media_id":mid},True)
    row=db.one("SELECT updated_at FROM medias WHERE id=?",(mid,))
    return {"version":2,"kind":"socle_image","id":mid,"sha256":hashlib.sha256(png).hexdigest(),
            "updated_at":row["updated_at"]},path


class TransferAndCoordinationTest(Base):
    def test_exact_transfer_license_history_and_v4_restore(self):
        ref,path=image_fixture(self.cfg,self.db)
        store=Store(self.cfg)
        for bad in ({**ref,"updated_at":"obsolete"},{**ref,"sha256":"0"*64},{**ref,"path":str(path)}):
            with self.assertRaises(StudioError):
                integration.transfer_media(self.cfg,store,self.db,bad)
        self.assertEqual(store.media_list(),[])
        imported=integration.transfer_media(self.cfg,store,self.db,ref)
        aid=imported["asset"]["id"]
        self.assertEqual(imported["asset"]["license"],EMPTY_LICENSE)
        self.assertEqual(imported["provenance"]["source"],ref)
        self.assertEqual(integration.transfer_media(self.cfg,store,self.db,ref),imported)
        self.assertFalse(self.db.conn.in_transaction)
        self.assertEqual(len(store.media_list()),1)
        owned={**EMPTY_LICENSE,"status":"owned"}
        store.set_license(aid,owned,EMPTY_LICENSE,expected_version=1)
        p=store.create("I2 fictif")
        service=Arrangement(store,FakeProvider(),cfg=self.cfg)
        q=service.propose(p["id"],1,"Image synthétique",TICKS,[aid])
        service.approve(*decision(p,q))
        store.set_license(aid,EMPTY_LICENSE,owned,expected_version=2)
        store.set_license(aid,owned,EMPTY_LICENSE,expected_version=3)
        with self.assertRaises(Conflict):
            store.set_license(aid,EMPTY_LICENSE,owned,expected_version=2)
        with self.assertRaisesRegex(StudioError,"Version de licence"):
            service.apply(*decision(p,q))
        self.assertEqual(store.get(p["id"]),p)
        with store.transaction() as conn:
            record=provenance.history(conn,aid)
        self.assertEqual([x["version"] for x in record["versions"]],[1,2,3,4])
        self.assertEqual([x["license"] for x in record["versions"]],[EMPTY_LICENSE,owned,EMPTY_LICENSE,owned])
        # Une référence socle révoquée ne peut pas être transférée de nouveau.
        medias.decide(self.db,{"media_id":ref["id"]},False)
        with self.assertRaises(StudioError):
            integration.transfer_media(self.cfg,store,self.db,ref)
        self.assertEqual(store.media_list()[0]["license"],owned)
        target=self.dir/"media-v4.zip";dest=self.dir/"restored-v4"
        archive.export(store,target)
        manifest=archive.snapshot(store)
        self.assertEqual(manifest["version"],4)
        self.assertEqual(manifest["media_provenance"],[record])
        import copy
        for change in ("source","version","license"):
            bad=copy.deepcopy(manifest)
            item=bad["media_provenance"][0]
            if change=="source": item["source"]["sha256"]="0"*64
            if change=="version": item["versions"][1]["version"]=3
            if change=="license": item["versions"][-1]["license"]=EMPTY_LICENSE
            with self.assertRaises(StudioError):
                archive.validate_manifest(bad)
        result=archive.restore_backup(self.cfg,target,dest)
        self.assertEqual(result["media_provenance"],1)
        restored=Store(SimpleNamespace(data_dir=dest,get=self.cfg.get))
        with restored.transaction() as conn:
            self.assertEqual(provenance.history(conn,aid),record)
        inert=Arrangement(restored)
        self.assertEqual(inert.audit(p["id"])[0]["status"],"approved")
        with self.assertRaises(Missing):
            inert.apply(*decision(p,q))
        self.assertEqual(archive.snapshot(restored)["media_provenance"],[record])

    def test_native_barrier_covers_store_stream_worker_archive_and_arrangement(self):
        store,service,p,q=project(self.cfg)
        aid=store.media_list()[0]["id"]
        queue=Queue(store)
        catalog=Catalog(store)
        self.db.conn.close()
        try:
            for gate in (store.transaction(),import_gate(store),verified_blob(store,aid),queue.worker_gate()):
                with gate:
                    with self.assertRaises(MaintenanceBusy):
                        with acquire(self.cfg.db_path,exclusive=True):
                            self.fail("barrière non détenue")
            with acquire(self.cfg.db_path,exclusive=True):
                calls=(lambda:Store(self.cfg),lambda:store.get(p["id"]),
                       lambda:service.approve(*decision(p,q)),lambda:service.propose(p["id"],1,"Refus",TICKS,[aid]),
                       lambda:catalog.list(),lambda:queue.list(),lambda:run_one(self.cfg,queue),
                       lambda:archive.export(store,self.dir/"refused.zip"))
                for call in calls:
                    with self.assertRaises(Conflict):
                        call()
            self.assertFalse((self.dir/"refused.zip").exists())
            report=integration.inspect_offline(self.cfg)
            self.assertEqual(report["studio"],{"present":True,"version":2,"restore":"native_adapter_required"})
            self.assertEqual(service.get(p["id"],q["id"])["status"],"pending")
        finally:
            self.db=DB(self.cfg.db_path)

    def test_studio_archive_fixture_coordinated_crash_and_restore(self):
        # Deux profils fictifs distincts : ne jamais contourner require_covered
        # du vrai store Studio. Le second contient uniquement le payload de recette P2.
        store,service,p,q=project(self.cfg)
        service.approve(*decision(p,q))
        source=self.dir/"before-studio.zip";archive.export(store,source)
        profile=self.dir/"fixture-profile";profile.mkdir()
        target=load_config(profile)
        db=DB(target.db_path)
        try:
            db.add_objective("Paire initiale")
        finally:
            db.conn.close()
        ms.fixture_write(target,1,source.read_bytes())
        initial=backup.make_offline_backup(target,"coordinated")
        self.assertEqual(backup.verify_dir(initial),[])
        self.assertEqual(json.loads((initial/"manifeste.json").read_text())["version"],4)
        applied=service.apply(*decision(p,q))["project"]
        current=self.dir/"current-studio.zip";archive.export(store,current)
        ms.fixture_write(target,2,current.read_bytes())
        db=DB(target.db_path)
        try:
            db.add_objective("Paire récente")
        finally:
            db.conn.close()
        script="""
import os,sys
from pathlib import Path
from ai_studio.config import load_config
from ai_studio import backup,module_snapshot as ms
cfg=load_config(Path(sys.argv[1]))
original=os.replace
def crash(source,destination):
    if Path(source).name==ms.STORE+'.restauration':
        os._exit(81)
    return original(source,destination)
backup.os.replace=crash
backup.restore(cfg,'coordinated',force=True)
"""
        result=subprocess.run([sys.executable,"-c",script,str(profile)],capture_output=True,text=True,timeout=60)
        self.assertEqual(result.returncode,81,result.stderr)
        with self.assertRaises(MaintenanceBusy):
            DB(target.db_path)
        # Le Studio coopératif doit lui aussi refuser l'accès pendant le journal.
        with self.assertRaises(Conflict):
            Store(target)
        self.assertIsNotNone(backup.recover_restore(target))
        self.assertEqual((target.data_dir/ms.STORE/"document.txt").read_bytes(),current.read_bytes())
        self.assertTrue(ms.validate_tree(target.data_dir/ms.STORE))
        db=DB(target.db_path)
        try:
            self.assertEqual(db.one("SELECT COUNT(*) FROM objectives")[0],2)
        finally:
            db.conn.close()
        # Restauration réelle de la paire fictive, via le service P0 existant.
        backup.restore(target,"coordinated",force=True)
        self.assertEqual((target.data_dir/ms.STORE/"document.txt").read_bytes(),source.read_bytes())
        db=DB(target.db_path)
        try:
            self.assertEqual(db.one("SELECT COUNT(*) FROM objectives")[0],1)
        finally:
            db.conn.close()
        zip_copy=self.dir/"fixture-recovered.zip"
        zip_copy.write_bytes((target.data_dir/ms.STORE/"document.txt").read_bytes())
        dest=self.dir/"fixture-studio-restored"
        archive.restore_backup(self.cfg,zip_copy,dest)
        restored=Store(SimpleNamespace(data_dir=dest,get=self.cfg.get))
        self.assertEqual(restored.get(p["id"]),p)
        inert=Arrangement(restored)
        self.assertEqual(inert.audit(p["id"])[0]["status"],"approved")
        with self.assertRaises(Missing):
            inert.apply(*decision(p,q))
        # La source native et son montage appliqué n'ont jamais été restaurés.
        self.assertEqual(store.get(p["id"]),applied)
        with self.assertRaises(mm.CoordinationError):
            integration.backup_preflight(self.cfg)


class MissionAndRightsTest(Base):
    def test_mission_reference_restricts_existing_p2_permissions(self):
        from ai_studio.studio.mission import bind_owner,bind_media_owner
        from ai_studio.tools import ToolContext
        store,service,p,q=project(self.cfg)
        first=self.db.add_objective("Mission fictive A")
        other=self.db.add_objective("Mission fictive B")
        def context(oid):
            tid=self.db.add_task("Tâche fictive","pdg",objective_id=oid)
            return ToolContext(self.cfg,self.db,"pdg",self.db.claim_task(tid,0),["pdg"])
        ctx=context(first);wrong=context(other)
        registry=ModuleRegistry();integration.register_review(registry,self.cfg,store)
        with self.assertRaises(ModuleContractError):
            integration.request_review(registry,self.cfg,store,ctx,p["id"],q["id"])
        with self.assertRaises(StudioError):
            bind_owner(self.cfg,store,self.db,p["id"],first,confirmed=False)
        self.assertEqual(bind_owner(self.cfg,store,self.db,p["id"],first,confirmed=True),
                         {"version":1,"objective_id":first})
        with self.assertRaises(Conflict):
            bind_owner(self.cfg,store,self.db,p["id"],other,confirmed=True)
        for denied in (wrong,acquired(self.cfg,self.db),replace(ctx,allowed=frozenset())):
            with self.assertRaises(ModuleContractError):
                integration.request_review(registry,self.cfg,store,denied,p["id"],q["id"])
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM approvals")[0],0)
        with self.assertRaises(ModuleContractError):
            integration.request_review(registry,self.cfg,store,ctx,p["id"],q["id"])
        for item in q["analysis"]:
            bind_media_owner(self.cfg,store,self.db,p["id"],item["id"],confirmed=True)
        integration.request_review(registry,self.cfg,store,ctx,p["id"],q["id"])
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM approvals")[0],1)
        self.db.run("UPDATE objectives SET status='paused' WHERE id=?",(first,))
        with self.assertRaises(ModuleContractError):
            integration.request_review(registry,self.cfg,store,ctx,p["id"],q["id"])
        self.assertEqual(service.get(p["id"],q["id"])["status"],"pending")

    def test_source_revocation_is_restrictive_and_persistent(self):
        ref,path=image_fixture(self.cfg,self.db)
        store=Store(self.cfg)
        aid=integration.transfer_media(self.cfg,store,self.db,ref)["asset"]["id"]
        owned={**EMPTY_LICENSE,"status":"owned"}
        store.set_license(aid,owned,EMPTY_LICENSE,expected_version=1)
        p=store.create("Montage droits fictifs")
        service=Arrangement(store,FakeProvider(),cfg=self.cfg)
        q=service.propose(p["id"],1,"Image",TICKS,[aid])
        service.approve(*decision(p,q))
        self.assertEqual(integration.reconcile_source(self.cfg,store,self.db,aid,expected_version=2,confirmed=True),
                         {"status":"source_exact","version":2})
        medias.decide(self.db,{"media_id":ref["id"]},False)
        with self.assertRaises(StudioError):
            integration.reconcile_source(self.cfg,store,self.db,aid,expected_version=2,confirmed=False)
        self.assertEqual(integration.reconcile_source(self.cfg,store,self.db,aid,expected_version=2,confirmed=True),
                         {"status":"restricted","version":3})
        with self.assertRaises(StudioError):
            service.apply(*decision(p,q))
        restricted=store.media_list()[0]["license"]
        self.assertEqual(restricted["status"],"restricted")
        with self.assertRaises(Conflict):
            integration.reconcile_source(self.cfg,store,self.db,aid,expected_version=2,confirmed=True)
        medias.decide(self.db,{"media_id":ref["id"]},True)
        with self.assertRaises(StudioError):
            Store(self.cfg).set_license(aid,owned,restricted,expected_version=3)
        dest=self.dir/"revoked-restored";target=self.dir/"revoked.zip"
        archive.export(store,target)
        archive.restore_backup(self.cfg,target,dest)
        restored=Store(SimpleNamespace(data_dir=dest,get=self.cfg.get))
        with self.assertRaises(StudioError):
            restored.set_license(aid,owned,restricted,expected_version=3)

    def test_queued_export_cannot_publish_after_license_aba_or_source_restriction(self):
        ref,path=image_fixture(self.cfg,self.db)
        store=Store(self.cfg)
        aid=integration.transfer_media(self.cfg,store,self.db,ref)["asset"]["id"]
        owned={**EMPTY_LICENSE,"status":"owned"}
        store.set_license(aid,owned,EMPTY_LICENSE,expected_version=1)
        p=store.create("Montage E1 droits")
        service=Arrangement(store,FakeProvider(),cfg=self.cfg)
        q=service.propose(p["id"],1,"Image",TICKS,[aid])
        service.approve(*decision(p,q))
        current=service.apply(*decision(p,q))["project"]
        queue=Queue(store)
        first=queue.enqueue(p["id"],current["revision"],"draft")
        store.set_license(aid,EMPTY_LICENSE,owned,expected_version=2)
        store.set_license(aid,owned,EMPTY_LICENSE,expected_version=3)
        result=run_one(self.cfg,queue)
        self.assertEqual(result["status"],"failed")
        self.assertIn("Version de licence",result["error"])
        self.assertFalse((queue.root/first["id"]/"result.mp4").exists())
        second=queue.enqueue(p["id"],current["revision"],"draft")
        medias.decide(self.db,{"media_id":ref["id"]},False)
        integration.reconcile_source(self.cfg,store,self.db,aid,expected_version=4,confirmed=True)
        result=run_one(self.cfg,queue)
        self.assertEqual(result["status"],"failed")
        self.assertFalse((queue.root/second["id"]/"result.mp4").exists())
        with self.assertRaises(StudioError):
            queue.enqueue(p["id"],current["revision"],"draft")

    def test_terminal_exports_policy_real_render_and_residue_refusal(self):
        from ai_studio.studio.native_policy import inspect_exports
        store,service,p,q=project(self.cfg)
        service.approve(*decision(p,q))
        current=service.apply(*decision(p,q))["project"]
        queue=Queue(store)
        job=queue.enqueue(p["id"],current["revision"],"draft")
        self.db.conn.close()
        try:
            with self.assertRaisesRegex(StudioError,"non terminal"):
                inspect_exports(self.cfg)
            result=run_one(self.cfg,queue)
            self.assertEqual(result["status"],"succeeded")
            self.assertEqual(inspect_exports(self.cfg),{"version":1,"jobs":1,"results":1})
            extra=queue.root/job["id"]/"result.pending.mp4"
            extra.write_bytes(b"fictif")
            with self.assertRaisesRegex(StudioError,"Résidu E1"):
                inspect_exports(self.cfg)
            extra.unlink()  # uniquement le faux résidu créé par ce test
            output=queue.root/job["id"]/"result.mp4"
            data=output.read_bytes()
            output.write_bytes(data+b"fictif")
            with self.assertRaises(StudioError):
                inspect_exports(self.cfg)
        finally:
            self.db=DB(self.cfg.db_path)


    def test_order_scope_media_exact_and_no_reassignment(self):
        from ai_studio.studio.mission import bind_order_owner,bind_media_owner
        from ai_studio.tools import ToolContext
        from ai_studio import commerce
        from ai_studio.db import iso
        store,service,p,q=project(self.cfg)
        for key in ("fiction-order-a","fiction-order-b"):
            self.db.run("INSERT INTO sales(id,created_at,amount,currency,livemode,recorded_at,stage) VALUES (?,?,0,'EUR',0,?,'a_livrer')",
                        (key,iso(),iso()))
        first=commerce.order_number(self.db,"fiction-order-a")
        other=commerce.order_number(self.db,"fiction-order-b")
        def context(order):
            tid=self.db.add_task("Commande fictive","pdg",order_ref=order)
            return ToolContext(self.cfg,self.db,"pdg",self.db.claim_task(tid,0),["pdg"])
        ctx=context(first);wrong=context(other)
        registry=ModuleRegistry();integration.register_review(registry,self.cfg,store)
        with self.assertRaises(ModuleContractError):
            integration.request_review(registry,self.cfg,store,ctx,p["id"],q["id"])
        with self.assertRaises(StudioError):
            bind_order_owner(self.cfg,store,self.db,p["id"],first,confirmed=False)
        binding=bind_order_owner(self.cfg,store,self.db,p["id"],first,confirmed=True)
        self.assertEqual(binding,{"version":2,"order_ref":first,"sale_id":"fiction-order-a"})
        with self.assertRaises(ModuleContractError):
            integration.request_review(registry,self.cfg,store,ctx,p["id"],q["id"])
        aid=q["analysis"][0]["id"]
        self.assertEqual(bind_media_owner(self.cfg,store,self.db,p["id"],aid,confirmed=True),binding)
        other_project=store.create("Autre commande fictive")
        bind_order_owner(self.cfg,store,self.db,other_project["id"],other,confirmed=True)
        with self.assertRaises(Conflict):
            bind_media_owner(self.cfg,store,self.db,other_project["id"],aid,confirmed=True)
        with self.assertRaises(ModuleContractError):
            integration.request_review(registry,self.cfg,store,wrong,p["id"],q["id"])
        integration.request_review(registry,self.cfg,store,ctx,p["id"],q["id"])
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM approvals")[0],1)
        self.db.run("UPDATE sales SET stage='livree' WHERE rowid=?",(first,))
        with self.assertRaises(ModuleContractError):
            integration.request_review(registry,self.cfg,store,ctx,p["id"],q["id"])
        self.assertEqual(service.get(p["id"],q["id"])["status"],"pending")

    def test_source_revocation_at_h_use_persists_without_explicit_reconciliation(self):
        ref,_=image_fixture(self.cfg,self.db)
        store=Store(self.cfg)
        aid=integration.transfer_media(self.cfg,store,self.db,ref)["asset"]["id"]
        owned={**EMPTY_LICENSE,"status":"owned"}
        store.set_license(aid,owned,EMPTY_LICENSE,expected_version=1)
        p=store.create("Droits automatiques fictifs")
        service=Arrangement(store,FakeProvider(),cfg=self.cfg)
        q=service.propose(p["id"],1,"Image",TICKS,[aid])
        medias.decide(self.db,{"media_id":ref["id"]},False)
        with self.assertRaisesRegex(StudioError,"Source révoquée"):
            service.approve(*decision(p,q))
        self.assertEqual(service.get(p["id"],q["id"])["status"],"pending")
        with store.transaction() as conn:
            record=provenance.history(conn,aid)
        self.assertEqual(record["versions"][-1]["version"],3)
        self.assertEqual(record["versions"][-1]["license"]["reference"],provenance.REVOKED_REFERENCE)
        medias.decide(self.db,{"media_id":ref["id"]},True)
        with self.assertRaises(StudioError):
            Store(self.cfg).set_license(aid,owned,record["versions"][-1]["license"],expected_version=3)
        with self.assertRaises(StudioError):
            service.approve(*decision(p,q))

    def test_source_revocation_during_real_e1_render_blocks_publication(self):
        from ai_studio.studio.render import worker
        ref,_=image_fixture(self.cfg,self.db)
        store=Store(self.cfg)
        aid=integration.transfer_media(self.cfg,store,self.db,ref)["asset"]["id"]
        owned={**EMPTY_LICENSE,"status":"owned"}
        store.set_license(aid,owned,EMPTY_LICENSE,expected_version=1)
        p=store.create("Rendu révocation fictif")
        service=Arrangement(store,FakeProvider(),cfg=self.cfg)
        q=service.propose(p["id"],1,"Image",TICKS,[aid])
        service.approve(*decision(p,q))
        current=service.apply(*decision(p,q))["project"]
        queue=Queue(store)
        job=queue.enqueue(p["id"],current["revision"],"draft")
        original=worker.run_process
        def render_then_revoke(*args,**kwargs):
            original(*args,**kwargs)
            medias.decide(self.db,{"media_id":ref["id"]},False)
        # Exécuter FFmpeg réel ; injecter seulement la décision concurrente
        # après le rendu, avant la publication définitive.
        with patch.object(worker,"run_process",side_effect=render_then_revoke) as run:
            result=run_one(self.cfg,queue)
        self.assertEqual(run.call_count,1)
        self.assertEqual(result["status"],"failed")
        self.assertIn("Source révoquée",result["error"])
        self.assertFalse((queue.root/job["id"]/"result.mp4").exists())
        with store.transaction() as conn:
            record=provenance.history(conn,aid)
        self.assertEqual(record["versions"][-1]["license"]["status"],"restricted")
        with self.assertRaises(StudioError):
            queue.enqueue(p["id"],current["revision"],"draft")


    def test_existing_local_license_cannot_be_inherited_by_native_transfer(self):
        ref,path=image_fixture(self.cfg,self.db)
        store=Store(self.cfg)
        raw=path.read_bytes()
        asset=media.import_stream(self.cfg,store,io.BytesIO(raw),"local.png",len(raw))
        owned={**EMPTY_LICENSE,"status":"owned"}
        store.set_license(asset["id"],owned,EMPTY_LICENSE)
        with self.assertRaisesRegex(StudioError,"Licence locale préexistante"):
            integration.transfer_media(self.cfg,store,self.db,ref)
        with store.transaction() as conn:
            self.assertIsNone(provenance.history(conn,asset["id"]))
        self.assertEqual(store.media_list()[0]["license"],owned)
        self.assertEqual(len(store.media_list()),1)
        self.assertFalse(self.db.conn.in_transaction)

    def test_v4_rejects_reactivation_after_revocation_even_if_head_matches(self):
        import copy
        ref,_=image_fixture(self.cfg,self.db)
        store=Store(self.cfg)
        aid=integration.transfer_media(self.cfg,store,self.db,ref)["asset"]["id"]
        owned={**EMPTY_LICENSE,"status":"owned"}
        store.set_license(aid,owned,EMPTY_LICENSE,expected_version=1)
        medias.decide(self.db,{"media_id":ref["id"]},False)
        integration.reconcile_source(self.cfg,store,self.db,aid,expected_version=2,confirmed=True)
        manifest=archive.snapshot(store)
        archive.validate_manifest(manifest)
        forged=copy.deepcopy(manifest)
        versions=forged["media_provenance"][0]["versions"]
        versions.append({"version":4,"license":owned,"created":versions[-1]["created"]})
        forged["assets"][0]["license"]=owned
        with self.assertRaisesRegex(StudioError,"Historique de révocation réactivé"):
            archive.validate_manifest(forged)
        # Reproduire la même divergence dans la base fictive, pas un vrai profil.
        with store.transaction(True) as conn:
            conn.execute("INSERT INTO studio_license_versions VALUES(?,?,?,?)",
                         (aid,4,json.dumps(owned),versions[-1]["created"]))
            conn.execute("UPDATE studio_licenses SET document=? WHERE asset_id=?",(json.dumps(owned),aid))
        with store.transaction() as conn:
            with self.assertRaisesRegex(StudioError,"Historique de révocation réactivé"):
                provenance.history(conn,aid)


class NativeCandidateProbe(Base):
    def test_native_capture_refuses_nested_p0_in_current_candidate(self):
        from ai_studio import module_native_backup as native
        store,service,p,q=project(self.cfg)
        service.reject(*decision(p,q))
        self.db.conn.close()
        try:
            self.assertEqual(integration.inspect_offline(self.cfg)["studio"]["version"],2)
            with self.assertRaisesRegex(Conflict,"Maintenance P0"):
                native.capture(self.cfg,"studio-candidate")
            self.assertFalse((self.cfg.data_dir/native.ROOT/"studio-candidate").exists())
            self.assertEqual(store.get(p["id"]),p)
        finally:
            self.db=DB(self.cfg.db_path)

class NativeCandidateRoundtrip(Base):
    """Qualification du nouveau coordinateur réel, sans adoption du pin."""
    def test_native_studio_e1_v4_mission_and_restricted_history(self):
        from ai_studio import module_native_backup as native
        from ai_studio.studio.mission import bind_owner, PREFIX
        ref,_=image_fixture(self.cfg,self.db)
        store=Store(self.cfg)
        asset=integration.transfer_media(self.cfg,store,self.db,ref)["asset"]
        owned={**EMPTY_LICENSE,"status":"owned"}
        store.set_license(asset["id"],owned,EMPTY_LICENSE,expected_version=1)
        p=store.create("Montage natif fictif")
        objective=self.db.add_objective("Mission Studio fictive")
        binding=bind_owner(self.cfg,store,self.db,p["id"],objective,confirmed=True)
        service=Arrangement(store,FakeProvider(),cfg=self.cfg)
        q=service.propose(p["id"],1,"Image",TICKS,[asset["id"]])
        service.approve(*decision(p,q))
        current=service.apply(*decision(p,q))["project"]
        queue=Queue(store)
        job=queue.enqueue(p["id"],current["revision"],"draft")
        result=run_one(self.cfg,queue)
        self.assertEqual(result["status"],"succeeded")
        output=queue.root/result["result"]["filename"]
        original_hash=hashlib.sha256(output.read_bytes()).hexdigest()
        self.assertEqual(original_hash,result["result"]["sha256"])
        with self.assertRaises(MaintenanceBusy):
            native.capture(self.cfg,"live-refused")
        medias.decide(self.db,{"media_id":ref["id"]},False)
        self.db.conn.close()
        try:
            with self.assertRaisesRegex(mm.CoordinationError,"Provenance Studio"):
                native.capture(self.cfg,"unreconciled")
            self.assertFalse((self.cfg.data_dir/native.ROOT/"unreconciled").exists())
            self.db=DB(self.cfg.db_path)
            self.assertEqual(integration.reconcile_source(self.cfg,store,self.db,asset["id"],
                             expected_version=2,confirmed=True),{"status":"restricted","version":3})
            with store.transaction() as conn:
                history=provenance.history(conn,asset["id"])
            self.db.conn.close()
            common_hash=hashlib.sha256(Path(self.cfg.db_path).read_bytes()).hexdigest()
            bundle,digest=native.capture(self.cfg,"studio-native")
            self.assertEqual(hashlib.sha256((bundle/"manifest.json").read_bytes()).hexdigest(),digest)
            self.assertEqual(native.verify(self.cfg,"studio-native",digest)["stores"],["studio-arrangement"])
            with archive.read_archive(bundle/"studio-native.zip","backup") as (_,manifest,_):
                self.assertEqual(manifest["version"],4)
                self.assertEqual(manifest["media_provenance"],[history])
            with self.assertRaisesRegex(mm.CoordinationError,"existant"):
                native.restore_missing(self.cfg,"studio-native",digest,confirmed=True)
            self.assertEqual(hashlib.sha256(output.read_bytes()).hexdigest(),original_hash)
            preserved=self.dir/"preserved-studio"
            store.root.rename(preserved)
            with self.assertRaisesRegex(mm.CoordinationError,"Empreinte"):
                native.restore_missing(self.cfg,"studio-native","0"*64,confirmed=True)
            self.assertFalse(store.root.exists())
            self.assertEqual(native.restore_missing(self.cfg,"studio-native",digest,confirmed=True),
                             ["studio-arrangement"])
            self.assertEqual(hashlib.sha256(Path(self.cfg.db_path).read_bytes()).hexdigest(),common_hash)
            restored=Store(self.cfg)
            self.assertEqual(restored.get(p["id"]),current)
            with restored.transaction() as conn:
                self.assertEqual(provenance.history(conn,asset["id"]),history)
            restored_queue=Queue(restored)
            self.assertEqual(restored_queue.get(job["id"]),result)
            self.assertEqual(hashlib.sha256((restored_queue.root/result["result"]["filename"]).read_bytes()).hexdigest(),original_hash)
            self.assertIsNone(run_one(self.cfg,restored_queue))
            self.assertEqual(hashlib.sha256((preserved/"exports"/result["result"]["filename"]).read_bytes()).hexdigest(),original_hash)
            with self.assertRaises(StudioError):
                restored.set_license(asset["id"],owned,history["versions"][-1]["license"],expected_version=3)
            with self.assertRaises(StudioError):
                restored_queue.enqueue(p["id"],current["revision"],"draft")
            self.db=DB(self.cfg.db_path)
            self.assertEqual(json.loads(self.db.kv_get(PREFIX+p["id"])),binding)
        finally:
            self.db.conn.close()
            self.db=DB(self.cfg.db_path)

    def test_native_studio_real_crash_journal_recovery_and_common_divergence(self):
        from ai_studio import module_native_backup as native
        from ai_studio.process_lock import journal_path
        store,service,p,q=project(self.cfg)
        service.reject(*decision(p,q))
        self.db.conn.close()
        try:
            bundle,digest=native.capture(self.cfg,"studio-crash")
            common_hash=hashlib.sha256(Path(self.cfg.db_path).read_bytes()).hexdigest()
            store.root.rename(self.dir/"preserved-crash")
            # Injection uniquement dans le processus enfant de recette, après
            # le véritable rename. Le coordinateur, son journal et ses verrous
            # restent natifs : aucun remplacement de backup ni de garde.
            child="""
import os,sys
from pathlib import Path
from ai_studio.config import load_config
from ai_studio import module_native_backup as native
cfg=load_config(Path(sys.argv[1]))
rename=os.rename
def crash(source,destination):
    rename(source,destination)
    if Path(source).name=="studio-arrangement.restauration":
        os._exit(83)
native.os.rename=crash
native.restore_missing(cfg,"studio-crash",sys.argv[2],confirmed=True)
raise SystemExit(84)
"""
            process=subprocess.run([sys.executable,"-B","-c",child,str(self.dir),digest],
                                   capture_output=True,text=True,timeout=90)
            self.assertEqual(process.returncode,83,process.stderr)
            marker=journal_path(self.cfg.db_path)
            self.assertEqual(json.loads(marker.read_text(encoding="utf-8"))["version"],2)
            with self.assertRaises(MaintenanceBusy):
                DB(self.cfg.db_path)
            with self.assertRaises(Conflict):
                Store(self.cfg)
            keep=backup.recover_restore(self.cfg)
            self.assertFalse(marker.exists())
            self.assertFalse(store.root.exists())
            self.assertTrue((keep/"studio-arrangement.restauration-interrompue").is_dir())
            self.assertEqual(native.restore_missing(self.cfg,"studio-crash",digest,confirmed=True),
                             ["studio-arrangement"])
            self.assertEqual(hashlib.sha256(Path(self.cfg.db_path).read_bytes()).hexdigest(),common_hash)
            self.assertEqual(Store(self.cfg).get(p["id"]),p)
            store.root.rename(self.dir/"restored-crash")
            self.db=DB(self.cfg.db_path)
            self.db.add_objective("Historique commun divergent fictif")
            self.db.conn.close()
            with self.assertRaisesRegex(mm.CoordinationError,"Historique commun"):
                native.restore_missing(self.cfg,"studio-crash",digest,confirmed=True)
            self.assertFalse(store.root.exists())
        finally:
            # La récupération normale ci-dessus doit avoir effacé le journal.
            # En cas d'échec, ne pas masquer l'assertion par une réouverture.
            self.db.conn.close()

