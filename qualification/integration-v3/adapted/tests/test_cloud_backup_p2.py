"""Adaptation de contracts_finance_backup.py au coordinateur natif P2.

L'original reste conservé, blob exact. Même 11 cas, sans montage de branches.
Ne pas autoriser la capture autonome legacy à contourner la couverture P0.
"""
from pathlib import Path
import tempfile
import unittest
import subprocess
import sys
import hashlib
from unittest.mock import patch

from ai_studio import auth
from ai_studio.config import load_config
from ai_studio.db import DB
from ai_studio import module_native_backup as native
from ai_studio.module_maintenance import CoordinationError
from ai_studio.process_lock import MaintenanceBusy
from ai_studio.multimedia import backup_bridge as bridge
from ai_studio.multimedia.contracts import Conflict,Request
from ai_studio.multimedia.finance import FinanceAdapter
from ai_studio.multimedia.repository import Repository


class RealCloudBackup(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.cfg=load_config(Path(temp.name))
        self.cfg.data["budget"].update(daily_usd=5,monthly_usd=5,per_task_usd=5)
        self.cfg.data["missions"]["max_usd_per_mission"]=5
        self.db=DB(self.cfg.db_path)
        self.addCleanup(self.db.conn.close)
        self.repo=Repository(self.cfg.data_dir/"multimedia"/"jobs.sqlite3")
        self.adapter=FinanceAdapter(self.cfg,self.db,self.repo)
        self.session=auth.get_key(self.cfg)
        self.task=self.db.add_task("Fixture","creative",objective_id=self.db.add_objective("Fixture"))
        row=self.repo.create_runway_simulation("backup",Request("runway","gen4.5","text_to_video","Fixture",2,"16:9"))
        self.q=self.adapter.prepare(row["id"],self.task)
        self.adapter.authorize(self.q.job_id,self.q.fingerprint,confirmed=True,session=self.session)
        self.digests={}

    def capture(self,name):
        root,digest=native.capture(self.cfg,name)
        self.digests[name]=digest
        return root

    def verify(self,name):
        return native.verify(self.cfg,name,self.digests[name])

    def restore(self,name):
        result=native.restore_missing(self.cfg,name,self.digests[name],confirmed=True)
        self.assertEqual(result,["multimedia"])
        return self.repo.path.parent.resolve()

    def settle(self):
        self.adapter.reserve(self.q.job_id,self.q.fingerprint)
        self.adapter.settle(self.q.job_id,self.q.fingerprint,120000)
        # Terminalité native de la simulation, aucun appel fournisseur.
        self.repo.cancel_local(self.q.job_id)

    def test_coordinated_capture_restore_preserves_terminal_receipt(self):
        self.settle()
        from ai_studio.multimedia.service import Service
        service=Service(self.repo)
        job=service.create("real-media",Request("demo","demo-video","text_to_video","Fixture",2,"16:9"))
        self.repo.request_approval(job["id"])
        self.repo.approve_demo(job["id"],job["request_hash"],"demo-approval")
        service.submit_next(job["id"])
        service.poll(job["id"])
        service.poll(job["id"])
        media=service.download(job["id"])
        self.assertEqual(media["state"],"verified")
        path=self.repo.path.with_name(self.repo.path.name+".media")/media["token"]/"result.mp4"
        before=path.read_bytes()
        self.assertEqual(hashlib.sha256(before).hexdigest(),media["sha256"])
        with self.assertRaises(MaintenanceBusy):
            self.capture("live-refused")
        self.db.conn.close()
        dest=self.capture("snapshot")
        self.assertEqual(self.verify("snapshot")["version"],1)
        self.assertTrue((dest/"common"/"studio.db").is_file())
        with self.assertRaisesRegex(CoordinationError,"Store existant"):
            self.restore("snapshot")
        # Simulate lost media directory without deleting original data.
        original=self.repo.path.parent
        saved=original.with_name("media-preserved")
        original.rename(saved)
        restored=self.restore("snapshot")
        self.assertEqual(restored,original)
        self.assertEqual(path.read_bytes(),before)
        self.assertEqual(Service(Repository(restored/"jobs.sqlite3")).download(job["id"])["sha256"],media["sha256"])
        reopened=DB(self.cfg.db_path)
        try:
            adapter=FinanceAdapter(self.cfg,reopened,Repository(restored/"jobs.sqlite3"))
            self.assertEqual(adapter.status(self.q.job_id,self.q.fingerprint)["financial_state"],"settled")
            self.assertEqual(reopened.one("SELECT COUNT(*) FROM costs")[0],1)
            with self.assertRaises(Conflict):
                adapter.reserve(self.q.job_id,self.q.fingerprint)
        finally:
            reopened.conn.close()
        self.assertTrue((saved/"jobs.sqlite3").exists())
        with self.assertRaisesRegex(CoordinationError,"Bundle déjà présent"):
            self.capture("snapshot")

    def test_restore_refuses_rewind_of_consent_or_receipts(self):
        self.settle()
        self.db.conn.close()
        self.capture("before")
        db=DB(self.cfg.db_path)
        try:
            adapter=FinanceAdapter(self.cfg,db,self.repo)
            row=self.repo.create_runway_simulation("after-backup",Request("runway","gen4.5","text_to_video","Fixture",2,"16:9"))
            q=adapter.prepare(row["id"],self.task)
            adapter.authorize(q.job_id,q.fingerprint,confirmed=True,session=self.session)
            adapter.reserve(q.job_id,q.fingerprint)
            adapter.release(q.job_id,q.fingerprint,confirmed_refusal=True)
            self.repo.cancel_local(q.job_id)
        finally:
            db.conn.close()
        live=self.repo.path.parent
        live.rename(live.with_name("preserved"))
        with self.assertRaisesRegex(CoordinationError,"Historique commun divergent"):
            self.restore("before")
        self.assertFalse(live.exists())

    def test_refuse_unresolved_and_corrupted_bundle(self):
        self.adapter.reserve(self.q.job_id,self.q.fingerprint)
        self.adapter.mark_uncertain(self.q.job_id,self.q.fingerprint)
        self.db.conn.close()
        with self.assertRaisesRegex(CoordinationError,"Réservation R05 non terminale"):
            self.capture("unresolved")
        db=DB(self.cfg.db_path)
        try:
            FinanceAdapter(self.cfg,db,self.repo).reconcile(self.q.job_id,self.q.fingerprint,0,invoice_checked=True,session=self.session)
        finally:
            db.conn.close()
        self.repo.cancel_local(self.q.job_id)
        dest=self.capture("valid")
        (dest/"multimedia"/"jobs.sqlite3").write_bytes(b"corrupt")
        with self.assertRaises(CoordinationError):
            self.verify("valid")
        self.assertTrue(self.repo.path.is_file())


    def test_other_process_maintenance_blocks_canonical_repository(self):
        self.db.conn.close()
        from ai_studio.process_lock import acquire
        script = """
import sys
from pathlib import Path
from ai_studio.multimedia.repository import Repository
from ai_studio.multimedia.contracts import Conflict
try:
    Repository(Path(sys.argv[1])).get(sys.argv[2])
except Conflict as exc:
    sys.exit(7 if str(exc)=="common_maintenance_busy" else 8)
sys.exit(0)
"""
        with acquire(self.cfg.db_path,exclusive=True):
            result=subprocess.run([sys.executable,"-c",script,str(self.repo.path),self.q.job_id],
                                  capture_output=True,timeout=30)
            self.assertEqual(result.returncode,7)
        self.assertEqual(self.repo.get(self.q.job_id)["id"],self.q.job_id)

    def test_interrupted_publication_preserves_previous_bundle(self):
        self.settle()
        self.db.conn.close()
        first=self.capture("first")
        script = """
import os,sys
from pathlib import Path
from ai_studio.config import load_config
from ai_studio import module_native_backup
cfg=load_config(Path(sys.argv[1]))
original=os.rename
def crash(src,dst):
    if Path(dst).name=="interrupted":
        os._exit(79)
    return original(src,dst)
module_native_backup.os.rename=crash
module_native_backup.capture(cfg,"interrupted")
"""
        result=subprocess.run([sys.executable,"-c",script,str(self.cfg.root)],
                              capture_output=True,timeout=60)
        self.assertEqual(result.returncode,79)
        self.assertFalse((first.parent/"interrupted").exists())
        self.assertTrue(any(first.parent.glob(".capture-*")))
        self.assertEqual(self.verify("first")["version"],1)
        self.assertTrue(self.capture("after-crash").exists())

    def test_cloud_active_and_verified_media_tampering_refused(self):
        self.settle()
        from ai_studio.multimedia.service import Service
        service=Service(self.repo)
        job=service.create("active",Request("demo","demo-video","text_to_video","Fixture",2,"16:9"))
        self.repo.request_approval(job["id"])
        self.repo.approve_demo(job["id"],job["request_hash"],"demo-approval")
        service.submit_next(job["id"])
        self.db.conn.close()
        with self.assertRaisesRegex(Conflict,"unresolved_cloud_backup"):
            self.capture("active")
        service.poll(job["id"])
        service.poll(job["id"])
        media=service.download(job["id"])
        self.assertEqual(media["state"],"verified")
        final=self.repo.path.with_name(self.repo.path.name+".media")/media["token"]/"result.mp4"
        final.write_bytes(b"corrupted-fixture")
        with self.assertRaisesRegex(Conflict,"cloud_backup_media_integrity"):
            self.capture("corrupt-media")


    def test_old_manifest_remains_verifiable_but_cannot_restore(self):
        import json
        import sqlite3
        import shutil
        from contextlib import closing
        self.settle()
        self.db.conn.close()
        dest=self.capture("legacy-source")
        # Construire une enveloppe legacy v1 uniquement à partir d'une capture
        # P2 validée ; jamais demander une capture partielle au moteur.
        legacy=bridge._base(self.cfg)/"legacy-format"
        legacy.mkdir()
        shutil.copytree(dest/"common",legacy/"common")
        shutil.copytree(dest/"multimedia",legacy/"multimedia")
        with closing(sqlite3.connect(legacy/"common"/"studio.db")) as db:
            finance=bridge._finance_state(db,include_profile=False)
        manifest={"version":1,"finance":finance,"files":bridge._inventory(legacy)}
        (legacy/bridge.MANIFEST).write_text(json.dumps(manifest),encoding="utf-8")
        self.assertEqual(bridge.verify(self.cfg,"legacy-format")["version"],1)
        self.repo.path.parent.rename(self.cfg.data_dir/"preserved")
        with self.assertRaisesRegex(Conflict,"creative_legacy_archive_inspection_only"):
            bridge.restore_missing_media(self.cfg,"legacy-format")
        self.assertFalse(self.repo.path.parent.exists())


    def test_png_backup_restore_and_integrity(self):
        from ai_studio.multimedia.service import Service
        from ai_studio.multimedia.png_fixture import inspect_png
        self.settle()
        service=Service(self.repo)
        row=service.create("png-backup",Request("demo","demo-image","text_to_image","Fixture",1,"1:1"))
        self.repo.request_approval(row["id"])
        self.repo.approve_demo(row["id"],row["request_hash"],"png-approval")
        service.submit_next(row["id"])
        service.poll(row["id"])
        service.poll(row["id"])
        media=service.download(row["id"])
        self.assertEqual(media["state"],"verified")
        final=self.repo.path.with_name(self.repo.path.name+".media")/media["token"]/"result.png"
        before=final.read_bytes()
        self.db.conn.close()
        self.capture("with-png")
        self.repo.path.parent.rename(self.cfg.data_dir/"preserved-png")
        self.restore("with-png")
        self.assertEqual(final.read_bytes(),before)
        self.assertEqual(inspect_png(before,(512,512)),(512,512))
        self.assertEqual(Service(Repository(self.repo.path)).download(row["id"])["sha256"],media["sha256"])
        final.write_bytes(b"tamper")
        with self.assertRaisesRegex(Conflict,"cloud_backup_media_integrity"):
            self.capture("tampered-png")


    def test_wav_backup_restore_and_integrity(self):
        from ai_studio.multimedia.service import Service
        from ai_studio.multimedia.catalog import AUDIO_FORMAT
        from ai_studio.multimedia.wav_fixture import inspect_wav
        self.settle()
        service=Service(self.repo)
        row=service.create("wav-backup",Request("elevenlabs","fixture-tts","text_to_speech","Fixture",2,AUDIO_FORMAT,"fixture-voice-a"))
        self.repo.request_approval(row["id"])
        self.repo.approve_demo(row["id"],row["request_hash"],"wav-approval")
        service.submit_next(row["id"])
        service.poll(row["id"])
        service.poll(row["id"])
        media=service.download(row["id"])
        self.assertEqual(media["state"],"verified")
        final=self.repo.path.with_name(self.repo.path.name+".media")/media["token"]/"result.wav"
        before=final.read_bytes()
        self.db.conn.close()
        self.capture("with-wav")
        self.repo.path.parent.rename(self.cfg.data_dir/"preserved-wav")
        self.restore("with-wav")
        self.assertEqual(final.read_bytes(),before)
        self.assertEqual(inspect_wav(before,2)["duration_ms"],2000)
        self.assertEqual(Service(Repository(self.repo.path)).download(row["id"])["sha256"],media["sha256"])
        final.write_bytes(b"tamper")
        with self.assertRaisesRegex(Conflict,"cloud_backup_media_integrity"):
            self.capture("tampered-wav")


    def test_transcript_backup_restore_and_integrity(self):
        from ai_studio.multimedia.service import Service
        from ai_studio.multimedia.catalog import TRANSCRIPT_FORMAT
        from ai_studio.multimedia.transcript_fixture import inspect_transcript
        self.settle()
        r=Request("elevenlabs","fixture-stt","speech_to_text","Fixture",2,TRANSCRIPT_FORMAT,"fixture-audio")
        service=Service(self.repo)
        row=service.create("stt-backup",r)
        self.repo.request_approval(row["id"])
        self.repo.approve_demo(row["id"],row["request_hash"],"stt-approval")
        service.submit_next(row["id"])
        service.poll(row["id"])
        service.poll(row["id"])
        media=service.download(row["id"])
        self.assertEqual(media["state"],"verified")
        final=self.repo.path.with_name(self.repo.path.name+".media")/media["token"]/"result.json"
        before=final.read_bytes()
        self.db.conn.close()
        self.capture("with-transcript")
        self.repo.path.parent.rename(self.cfg.data_dir/"preserved-transcript")
        self.restore("with-transcript")
        self.assertEqual(final.read_bytes(),before)
        self.assertEqual(inspect_transcript(before,r)["language"],"fr")
        self.assertEqual(Service(Repository(self.repo.path)).download(row["id"])["sha256"],media["sha256"])
        final.write_bytes(b"{}")
        with self.assertRaisesRegex(Conflict,"cloud_backup_media_integrity"):
            self.capture("tampered-transcript")

    def test_h_reference_survives_native_cloud_restore_and_p0_refusal(self):
        from ai_studio.multimedia.service import Service
        from ai_studio.multimedia.studio_source import verified_media_reference, revalidate_reference
        from ai_studio.process_lock import acquire
        self.settle()
        service = Service(self.repo)
        job = service.create("h-reference", Request("demo", "demo-image", "text_to_image", "Fixture", 1, "1:1"))
        jid = job["id"]
        self.repo.request_approval(jid)
        self.repo.approve_demo(jid, job["request_hash"], "h-approval")
        service.submit_next(jid)
        service.poll(jid)
        service.poll(jid)
        self.assertEqual(service.download(jid)["state"], "verified")
        ref = verified_media_reference(self.repo, jid)
        self.db.conn.close()
        script = """
import sys
from pathlib import Path
from ai_studio.multimedia.repository import Repository
from ai_studio.multimedia.studio_source import verified_media_reference
from ai_studio.multimedia.contracts import Conflict
try:
    verified_media_reference(Repository(Path(sys.argv[1])), sys.argv[2])
except Conflict as exc:
    sys.exit(7 if str(exc) == "common_maintenance_busy" else 8)
sys.exit(0)
"""
        with acquire(self.cfg.db_path, exclusive=True):
            result = subprocess.run([sys.executable, "-c", script, str(self.repo.path), jid],
                                    capture_output=True, timeout=30)
            self.assertEqual(result.returncode, 7, result.stderr)
        self.capture( "h-reference")
        with self.assertRaisesRegex(CoordinationError,"Store existant"):
            self.restore( "h-reference")
        self.repo.path.parent.rename(self.cfg.data_dir / "h-preserved")
        self.restore( "h-reference")
        reopened = Repository(self.repo.path)
        self.assertEqual(revalidate_reference(reopened, ref), ref)
        db = DB(self.cfg.db_path)
        try:
            adapter = FinanceAdapter(self.cfg, db, reopened)
            self.assertEqual(adapter.status(self.q.job_id, self.q.fingerprint)["financial_state"], "settled")
            self.assertEqual(db.one("SELECT COUNT(*) FROM costs")[0], 1)
            with self.assertRaises(Conflict):
                adapter.reserve(self.q.job_id, self.q.fingerprint)
        finally:
            db.conn.close()
