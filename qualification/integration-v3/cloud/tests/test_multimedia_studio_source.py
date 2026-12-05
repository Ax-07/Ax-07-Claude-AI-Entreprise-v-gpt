"""Real H source references, no mock media or provider transport."""
from contextlib import closing
import hashlib
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

from ai_studio.multimedia.catalog import AUDIO_FORMAT, TRANSCRIPT_FORMAT
from ai_studio.multimedia.contracts import Conflict, InvalidRequest, Request
from ai_studio.multimedia.repository import Repository
from ai_studio.multimedia.service import Service
from ai_studio.multimedia.studio_source import verified_media_reference, revalidate_reference, validate_reference


VIDEO = Request("demo", "demo-video", "text_to_video", "Fixture", 2, "16:9")
PNG = Request("demo", "demo-image", "text_to_image", "Fixture", 1, "1:1")
WAV = Request("elevenlabs", "fixture-tts", "text_to_speech", "Fixture", 2, AUDIO_FORMAT, "fixture-voice-a")
TEXT = Request("elevenlabs", "fixture-stt", "speech_to_text", "Fixture", 2, TRANSCRIPT_FORMAT, "fixture-audio")


class CreativeStudioSource(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repo = Repository(Path(temp.name) / "jobs.sqlite3")
        self.service = Service(self.repo)

    def done(self, key, request=PNG, download=True):
        job = self.service.create(key, request)
        self.repo.request_approval(job["id"])
        self.repo.approve_demo(job["id"], job["request_hash"], "approval-" + key)
        self.service.submit_next(job["id"])
        self.service.poll(job["id"])
        self.assertEqual(self.service.poll(job["id"])["state"], "succeeded")
        if download:
            self.assertEqual(self.service.download(job["id"])["state"], "verified")
        return job["id"]

    def file(self, ref, ext):
        return self.repo.path.with_name(self.repo.path.name + ".media") / ref["token"] / ("result." + ext)

    def test_real_three_formats_exact_idempotent_read(self):
        for i, (request, mime, ext) in enumerate(((VIDEO, "video/mp4", "mp4"), (PNG, "image/png", "png"), (WAV, "audio/wav", "wav"))):
            jid = self.done("fixture-" + str(i), request)
            before = self.repo.get(jid), self.repo.history(jid), self.repo.media_history(jid)
            ref = verified_media_reference(self.repo, jid)
            data = self.file(ref, ext).read_bytes()
            self.assertEqual(ref["mime"], mime)
            self.assertEqual(ref["sha256"], hashlib.sha256(data).hexdigest())
            self.assertEqual(ref["size_bytes"], len(data))
            self.assertEqual(ref["request_sha256"], before[0]["request_hash"])
            self.assertTrue(ref["simulated"])
            self.assertFalse(ref["rights_granted"])
            self.assertNotIn("path", ref)
            self.assertNotIn("prompt", ref)
            self.assertEqual(revalidate_reference(Repository(self.repo.path), ref), ref)
            self.assertEqual((self.repo.get(jid), self.repo.history(jid), self.repo.media_history(jid)), before)
            self.assertEqual(self.file(ref, ext).read_bytes(), data)

    def test_closed_contract_and_stale_reference(self):
        jid = self.done("strict")
        ref = verified_media_reference(self.repo, jid)
        for changes in ({"version": True}, {"attempt": False}, {"path": "../bad"},
                        {"rights_granted": True}, {"simulated": False}, {"mime": []},
                        {"token": "../bad"}, {"width": 1}, {"sha256": "bad"}):
            with self.subTest(changes=changes), self.assertRaises(InvalidRequest):
                validate_reference(dict(ref, **changes))
        for changes in ({"sha256": "a" * 64}, {"request_sha256": "b" * 64},
                        {"revision": ref["revision"] + 1}, {"token": "c" * 32}):
            with self.subTest(changes=changes), self.assertRaisesRegex(Conflict, "stale_creative_reference"):
                revalidate_reference(self.repo, dict(ref, **changes))
        self.assertEqual(revalidate_reference(self.repo, ref), ref)

    def test_not_verified_transcript_and_runway_refused(self):
        jid = self.service.create("draft", PNG)["id"]
        with self.assertRaisesRegex(Conflict, "creative_source_not_verified"):
            verified_media_reference(self.repo, jid)
        jid = self.done("no-download", download=False)
        with self.assertRaisesRegex(Conflict, "creative_source_not_verified"):
            verified_media_reference(self.repo, jid)
        self.assertEqual(self.repo.media_history(jid), [])
        text = self.done("transcript", TEXT)
        with self.assertRaisesRegex(Conflict, "creative_source_not_transferable"):
            verified_media_reference(self.repo, text)
        paid = self.repo.create_runway_simulation("paid", Request("runway", "gen4.5", "text_to_video", "Fixture", 2, "16:9"))
        with self.assertRaises(Conflict):
            verified_media_reference(self.repo, paid["id"])

    def test_modified_bytes_never_repaired(self):
        jid = self.done("corrupt")
        ref = verified_media_reference(self.repo, jid)
        final = self.file(ref, "png")
        final.write_bytes(b"corrupted")
        before = self.repo.media_history(jid)
        with self.assertRaises(Conflict):
            revalidate_reference(self.repo, ref)
        self.assertEqual(final.read_bytes(), b"corrupted")
        self.assertEqual(self.repo.media_history(jid), before)

    def test_metadata_and_missing_db_refused_without_creation(self):
        jid = self.done("metadata")
        ref = verified_media_reference(self.repo, jid)
        with closing(sqlite3.connect(self.repo.path)) as db, db:
            db.execute("UPDATE media_attempts SET width=42 WHERE job_id=?", (jid,))
        with self.assertRaisesRegex(Conflict, "creative_source_integrity"):
            revalidate_reference(self.repo, ref)
        original = self.repo.path.with_suffix(".preserved")
        self.repo.path.rename(original)
        with self.assertRaises(Conflict):
            verified_media_reference(self.repo, jid)
        self.assertFalse(self.repo.path.exists())
        self.assertTrue(original.is_file())

    def test_native_interprocess_mutex_and_abrupt_exit(self):
        jid = self.done("lock")
        ref = verified_media_reference(self.repo, jid)
        script = """
import sys
from pathlib import Path
from ai_studio.multimedia.repository import Repository
from ai_studio.multimedia.studio_source import verified_media_reference
from ai_studio.multimedia.contracts import Conflict
repo = Repository(Path(sys.argv[1]))
try:
    verified_media_reference(repo, sys.argv[2])
except Conflict as exc:
    sys.exit(7 if str(exc) == "operation_busy" else 8)
sys.exit(0)
"""
        with self.repo.operation_lock():
            result = subprocess.run([sys.executable, "-c", script, str(self.repo.path), jid], capture_output=True, timeout=30)
            self.assertEqual(result.returncode, 7, result.stderr)
        crash = """
import os, sys
from pathlib import Path
from ai_studio.multimedia.repository import Repository
from ai_studio.multimedia.studio_source import _read_locked
repo = Repository(Path(sys.argv[1]))
with repo.operation_lock():
    assert _read_locked(repo, sys.argv[2])["id"] == sys.argv[2]
    os._exit(79)
"""
        result = subprocess.run([sys.executable, "-c", crash, str(self.repo.path), jid], capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 79, result.stderr)
        self.assertEqual(revalidate_reference(self.repo, ref), ref)
        self.assertEqual(len(self.repo.media_history(jid)), 1)


    def test_missing_database_preserves_all_orphan_sidecars(self):
        for suffix in ("-journal", "-wal", "-shm"):
            with self.subTest(suffix=suffix), tempfile.TemporaryDirectory() as temp:
                path = Path(temp) / "jobs.sqlite3"
                evidence = path.with_name(path.name + suffix)
                evidence.write_bytes(b"fixture orphan sidecar")
                with self.assertRaisesRegex(Conflict, "cloud_storage_recovery_required"):
                    Repository(path)
                self.assertFalse(path.exists())
                self.assertEqual(evidence.read_bytes(), b"fixture orphan sidecar")

    def test_existing_repository_never_recreates_missing_database(self):
        jid = self.done("lost-db")
        ref = verified_media_reference(self.repo, jid)
        saved = self.repo.path.with_suffix(".preserved")
        self.repo.path.rename(saved)
        before = saved.read_bytes()
        for operation in (lambda: self.repo.get(jid), lambda: self.repo.list_jobs(),
                          lambda: self.service.download(jid), lambda: Repository(self.repo.path)):
            with self.assertRaisesRegex(Conflict, "cloud_storage_recovery_required"):
                operation()
        self.assertFalse(self.repo.path.exists())
        self.assertEqual(saved.read_bytes(), before)
        self.assertEqual(hashlib.sha256(self.file(ref, "png").read_bytes()).hexdigest(), ref["sha256"])

    def test_canonical_missing_store_with_historical_evidence(self):
        for evidence in ("creative-finance.bound", "creative-snapshots",
                         "coordination-snapshots/bundle/multimedia"):
            with self.subTest(evidence=evidence), tempfile.TemporaryDirectory() as temp:
                profile = Path(temp)
                path = profile / "multimedia" / "jobs.sqlite3"
                old = profile / evidence
                old.parent.mkdir(parents=True, exist_ok=True)
                if old.name == "creative-finance.bound":
                    old.write_bytes(b"fixture historical binding")
                else:
                    old.mkdir()
                with self.assertRaisesRegex(Conflict, "cloud_storage_recovery_required"):
                    Repository(path)
                self.assertFalse(path.parent.exists())
                self.assertTrue(old.exists())

    def test_first_cloud_use_with_studio_only_bundle(self):
        with tempfile.TemporaryDirectory() as temp:
            profile = Path(temp)
            (profile / "coordination-snapshots" / "studio-only" / "studio-arrangement").mkdir(parents=True)
            path = profile / "multimedia" / "jobs.sqlite3"
            repo = Repository(path)
            row = Service(repo).create("first-cloud", PNG)
            self.assertEqual(Repository(path).get(row["id"]), row)


    def test_missing_canonical_store_with_common_history_only(self):
        for key in ("creative:profile-id", "creative:r05:" + "a"*32,
                    "creative:source:v1:" + "b"*32):
            with self.subTest(key=key), tempfile.TemporaryDirectory() as temp:
                profile = Path(temp)
                common = profile / "studio.db"
                with closing(sqlite3.connect(common)) as conn, conn:
                    conn.execute("CREATE TABLE kv(k TEXT PRIMARY KEY,v TEXT)")
                    conn.execute("INSERT INTO kv VALUES (?,?)", (key, "fixture historical evidence"))
                before = common.read_bytes()
                path = profile / "multimedia" / "jobs.sqlite3"
                with self.assertRaisesRegex(Conflict, "cloud_storage_recovery_required"):
                    Repository(path)
                self.assertFalse(path.parent.exists())
                self.assertEqual(common.read_bytes(), before)

    def test_first_cloud_use_with_unrelated_common_kv(self):
        with tempfile.TemporaryDirectory() as temp:
            profile = Path(temp)
            common = profile / "studio.db"
            with closing(sqlite3.connect(common)) as conn, conn:
                conn.execute("CREATE TABLE kv(k TEXT PRIMARY KEY,v TEXT)")
                conn.execute("INSERT INTO kv VALUES ('unrelated','fixture')")
            before = common.read_bytes()
            repo = Repository(profile / "multimedia" / "jobs.sqlite3")
            row = Service(repo).create("first-cloud-common", PNG)
            self.assertEqual(repo.get(row["id"]), row)
            self.assertEqual(common.read_bytes(), before)
