"""Recettes B1 sur les sources réellement adoptées, sans montage de branches."""
import hashlib
import io
from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tests"))
from test_core import Base
from ai_studio import auth, module_native_backup as native
from ai_studio.db import DB
from ai_studio.module_maintenance import CoordinationError
from ai_studio.process_lock import MaintenanceBusy
from ai_studio.studio.repository import Store, EMPTY_LICENSE
from ai_studio.studio.models import StudioError
from ai_studio.studio.mission import bind_owner
from ai_studio.studio.creative_transfer import transfer_creative,reconcile_creative
from ai_studio.studio.provenance import history, REVOKED_REFERENCE
from ai_studio.studio import archive,media
from ai_studio.studio.stream import verified_blob
from ai_studio.multimedia.repository import Repository
from ai_studio.multimedia.service import Service
from ai_studio.multimedia.catalog import AUDIO_FORMAT
from ai_studio.multimedia.contracts import Request,Conflict
from ai_studio.multimedia.studio_source import verified_media_reference
from ai_studio.multimedia.source_authorization import authorize_source,revoke_source

PNG=Request("demo","demo-image","text_to_image","Fixture",1,"1:1")
VIDEO=Request("demo","demo-video","text_to_video","Fixture",2,"16:9")
WAV=Request("elevenlabs","fixture-tts","text_to_speech","Fixture",2,AUDIO_FORMAT,"fixture-voice-a")


class NativeB(Base):
    def setUp(self):
        super().setUp()
        self.store=Store(self.cfg)
        self.project=self.store.create("Mission fictive B1")
        self.pid=self.project["id"]
        self.objective=self.db.add_objective("Fictif B1")
        bind_owner(self.cfg,self.store,self.db,self.pid,self.objective,confirmed=True)
        self.repo=Repository(self.cfg.data_dir/"multimedia"/"jobs.sqlite3")
        self.service=Service(self.repo)
        self.session=auth.get_key(self.cfg)

    def done(self,key,request=PNG):
        job=self.service.create(key,request)
        jid=job["id"]
        self.repo.request_approval(jid)
        self.repo.approve_demo(jid,job["request_hash"],"approval-"+key)
        self.service.submit_next(jid)
        self.service.poll(jid)
        self.assertEqual(self.service.poll(jid)["state"],"succeeded")
        self.assertEqual(self.service.download(jid)["state"],"verified")
        return verified_media_reference(self.repo,jid)

    def consent(self,ref):
        return authorize_source(self.cfg,self.store,self.db,self.repo,self.pid,ref,
                                expected_version=0,session=self.session,confirmed=True)

    def transfer(self,ref,**overrides):
        args={"expected_version":1,"session":self.session}
        args.update(overrides)
        return transfer_creative(self.cfg,self.store,self.db,self.repo,self.pid,ref,**args)

    def source_file(self,ref,ext):
        return self.repo.path.with_name(self.repo.path.name+".media")/ref["token"]/("result."+ext)

    def test_real_three_formats_and_idempotence(self):
        for i,(req,ext,kind) in enumerate(((VIDEO,"mp4","video"),(PNG,"png","image"),(WAV,"wav","audio"))):
            ref=self.done("format-"+str(i),req)
            receipt=self.consent(ref)
            before=self.db.conn.total_changes
            result=self.transfer(ref)
            self.assertEqual(self.transfer(ref),result)
            self.assertEqual(self.db.conn.total_changes,before)
            asset=result["asset"]
            self.assertEqual(asset["kind"],kind)
            data=self.source_file(ref,ext).read_bytes()
            self.assertEqual((self.store.blobs/(ref["sha256"]+"."+ext)).read_bytes(),data)
            self.assertEqual(hashlib.sha256(data).hexdigest(),asset["sha256"])
            self.assertEqual(asset["license"],EMPTY_LICENSE)
            self.assertEqual(result["provenance"]["source"]["authorization"],receipt)
            self.assertFalse(result["rights_granted"])
        self.assertEqual(len(self.store.media_list()),3)

    def test_missing_stale_session_and_nested_transaction(self):
        ref=self.done("refus")
        with self.assertRaises(Conflict):
            self.transfer(ref)
        self.consent(ref)
        with self.assertRaises(Conflict):
            self.transfer(ref,session="fixture-invalid-session")
        with self.assertRaises(Conflict):
            self.transfer(ref,expected_version=2)
        with self.assertRaises(Conflict):
            self.transfer(dict(ref,sha256="0"*64))
        self.db.conn.execute("BEGIN IMMEDIATE")
        try:
            with self.assertRaises(Conflict):
                self.transfer(ref)
        finally:
            self.db.conn.rollback()
        self.assertEqual(self.store.media_list(),[])

    def test_collision_and_modified_source(self):
        ref=self.done("collision")
        self.consent(ref)
        data=self.source_file(ref,"png").read_bytes()
        asset=media.import_stream(self.cfg,self.store,io.BytesIO(data),"ordinary.png",len(data))
        with self.assertRaises(StudioError):
            self.transfer(ref)
        with self.store.transaction() as conn:
            self.assertIsNone(history(conn,asset["id"]))
        self.source_file(ref,"png").write_bytes(b"fixture corruption")
        with self.assertRaises(Conflict):
            self.transfer(ref)
        self.assertEqual(len(self.store.media_list()),1)

    def test_revocation_and_no_positive_or_editorial_rights(self):
        ref=self.done("revocation")
        self.consent(ref)
        asset=self.transfer(ref)["asset"]
        with self.assertRaises(StudioError):
            self.store.set_license(asset["id"],dict(EMPTY_LICENSE,status="owned"),EMPTY_LICENSE,expected_version=1)
        doc=self.project["document"]
        doc["asset_ids"]=[asset["id"]]
        with self.assertRaises(StudioError):
            self.store.change(self.pid,self.project["revision"],"save",doc)
        with self.assertRaises(StudioError):
            with verified_blob(self.store,asset["id"]):
                self.fail("reserved media served")
        revoke_source(self.cfg,self.db,ref,expected_version=1,session=self.session,confirmed=True)
        with self.assertRaises(Conflict):
            self.transfer(ref)
        result=reconcile_creative(self.cfg,self.store,self.db,asset["id"],expected_version=1,
                                  session=self.session,confirmed=True)
        self.assertEqual(result["version"],2)
        with self.store.transaction() as conn:
            self.assertEqual(history(conn,asset["id"])["versions"][-1]["license"]["reference"],REVOKED_REFERENCE)
        with self.assertRaises(StudioError):
            reconcile_creative(self.cfg,self.store,self.db,asset["id"],expected_version=1,
                               session=self.session,confirmed=True)

    def test_common_bundle_exact_and_missing_cloud_refused(self):
        ref=self.done("bundle")
        self.consent(ref)
        aid=self.transfer(ref)["asset"]["id"]
        self.db.conn.close()
        root,digest=native.capture(self.cfg,"b1-fixture")
        try:
            manifest=native.verify(self.cfg,"b1-fixture",digest)
            self.assertIn("studio-arrangement",manifest["stores"])
            self.assertIn("multimedia",manifest["stores"])
            from contextlib import closing
            from ai_studio.module_coordination import _open
            with closing(_open(root/"common"/"studio.db")) as common:
                studio_manifest=native._studio_archive_check(root/"studio-arrangement",root/"studio-native.zip")
                self.assertEqual(studio_manifest["media_provenance"][0]["asset_id"],aid)
                with self.assertRaises(CoordinationError):
                    native._studio_sources(self.cfg,studio_manifest,common,root/"common"/"medias.zip")
                # Refus d'un consentement inventé, sans toucher à l'archive.
                import copy
                bad=copy.deepcopy(studio_manifest)
                bad["media_provenance"][0]["source"]["authorization"]["project_id"]="a"*32
                with self.assertRaises(CoordinationError):
                    native._studio_sources(self.cfg,bad,common,root/"common"/"medias.zip",root/"multimedia")
        finally:
            self.db=DB(self.cfg.db_path)

    def test_archived_project_and_cross_project_refusal(self):
        ref=self.done("scope")
        self.consent(ref)
        other=self.store.create("Autre projet fictif")
        bind_owner(self.cfg,self.store,self.db,other["id"],self.objective,confirmed=True)
        with self.assertRaises(Conflict):
            transfer_creative(self.cfg,self.store,self.db,self.repo,other["id"],ref,
                              expected_version=1,session=self.session)
        doc=self.project["document"]
        doc["archived"]=True
        self.store.change(self.pid,self.project["revision"],"save",doc)
        with self.assertRaises(Conflict):
            self.transfer(ref)
        self.assertEqual(self.store.media_list(),[])


if __name__=="__main__":
    suite=unittest.defaultTestLoader.loadTestsFromTestCase(NativeB)
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(0 if result.wasSuccessful() and result.testsRun==6 and not result.skipped else 1)
