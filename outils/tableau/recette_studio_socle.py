"""I1 : services P2 réels dans un assemblage de test éphémère, données fictives."""
from dataclasses import replace
import hashlib
import io
import json
from pathlib import Path
import struct
import tempfile
from types import SimpleNamespace
import wave
import zlib
from unittest.mock import patch

from ai_studio import backup, medias, module_authorization as ma, module_maintenance as mm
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
from test_module_services import acquired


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
