from contextlib import closing
from dataclasses import replace
from pathlib import Path
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from ai_studio.multimedia.contracts import Conflict, Request
from ai_studio.multimedia.repository import Repository
from ai_studio.multimedia.service import Service


class MediaTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "cloud.sqlite3"
        self.repo = Repository(self.path)
        self.service = Service(self.repo)

    def ready(self, scenario="success", ratio="16:9"):
        req = Request("demo","demo-video","text_to_video","fixture",2,ratio,scenario=scenario)
        row = self.service.create("key",req)
        self.repo.request_approval(row["id"])
        self.repo.approve_demo(row["id"],row["request_hash"],"approval")
        return row["id"]

    def success(self, scenario="success", ratio="16:9"):
        job = self.ready(scenario,ratio)
        self.service.submit_next()
        self.service.poll(job)
        self.service.poll(job)
        return job

    def child(self, code, job):
        return subprocess.run([sys.executable,"-c",code,str(self.path),job],
                              capture_output=True,text=True,timeout=20)

    def test_interprocess_recovery_refused_while_submission_locked(self):
        job = self.ready()
        code = """import sys
from ai_studio.multimedia.repository import Repository
from ai_studio.multimedia.contracts import Conflict
r = Repository(sys.argv[1])
try:
    r.recover_submission(sys.argv[2], worker_stopped=True)
except Conflict as e:
    assert str(e) == 'operation_busy', str(e)
else:
    raise AssertionError('recovery bypassed live lock')
"""
        with self.repo.operation_lock():
            self.repo.claim()
            result = self.child(code,job)
            self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(self.repo.recover_submission(job,worker_stopped=True)["state"],"uncertain")

    def test_process_crash_releases_lock_but_never_replays(self):
        job = self.ready()
        code = """import os,sys
from ai_studio.multimedia.repository import Repository
r = Repository(sys.argv[1])
with r.operation_lock():
    assert r.claim()['id'] == sys.argv[2]
    os._exit(23)
"""
        result = self.child(code,job)
        self.assertEqual(result.returncode,23,result.stderr)
        self.assertIsNone(self.service.submit_next())
        self.assertEqual(self.repo.recover_submission(job,worker_stopped=True)["state"],"uncertain")
        self.assertIsNone(self.service.submit_next())

    def test_real_mp4_and_idempotent_download(self):
        job = self.success(ratio="9:16")
        result = self.service.download(job)
        self.assertEqual(result["state"],"verified",result)
        self.assertEqual((result["width"],result["height"],result["duration_ms"]),(90,160,2000))
        self.assertGreater(result["size_bytes"],0)
        final = self.path.with_name(self.path.name+".media") / result["token"] / "result.mp4"
        self.assertEqual(final.read_bytes()[4:8],b"ftyp")
        self.assertEqual(Service(Repository(self.path)).download(job),result)
        self.assertEqual(len(self.repo.media_history(job)),1)
        self.assertEqual(self.repo.get(job)["state"],"succeeded")

    def test_transfer_failure_explicit_retry_no_resubmit(self):
        job = self.success("download_failure")
        fail = self.service.download(job)
        self.assertEqual((fail["state"],fail["error_code"]),("failed","simulated_download_failure"))
        with patch("ai_studio.multimedia.demo.DemoProvider.submit",side_effect=AssertionError("resubmit")):
            result = Service(Repository(self.path)).download(job)
        self.assertEqual(result["state"],"verified",result)
        self.assertEqual([x["state"] for x in self.repo.media_history(job)],["failed","verified"])
        self.assertEqual(self.repo.get(job)["state"],"succeeded")

    def test_interrupted_download_records_failure_and_retries(self):
        job = self.success()
        with self.repo.operation_lock():
            old = self.repo.begin_media(job)
        result = self.service.download(job)
        self.assertEqual(result["state"],"verified",result)
        history = self.repo.media_history(job)
        self.assertEqual(history[0]["token"],old["token"])
        self.assertEqual(history[0]["error_code"],"interrupted_download")

    def test_corrupted_verified_result_not_replaced(self):
        job = self.success()
        result = self.service.download(job)
        self.assertEqual(result["state"],"verified",result)
        final = self.path.with_name(self.path.name+".media") / result["token"] / "result.mp4"
        final.write_bytes(b"damaged")
        with self.assertRaisesRegex(Conflict,"media_integrity"):
            self.service.download(job)
        self.assertEqual(final.read_bytes(),b"damaged")
        self.assertEqual(len(self.repo.media_history(job)),1)

    def test_failed_attempt_limit_and_no_download_before_success(self):
        job = self.ready()
        with self.assertRaisesRegex(Conflict,"media_not_available"):
            self.service.download(job)
        self.service.submit_next()
        self.service.poll(job)
        self.service.poll(job)
        with patch("ai_studio.multimedia.media._generate",side_effect=OSError("mock")):
            for _ in range(3):
                self.assertEqual(self.service.download(job)["state"],"failed")
        with self.assertRaisesRegex(Conflict,"download_attempt_limit"):
            self.service.download(job)
        self.assertEqual(len(self.repo.media_history(job)),3)

    def test_migration_v1_preserves_jobs(self):
        job = self.ready()
        # Construct the exact pre-v2 schema by removing only the empty test table.
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("DROP TABLE runway_simulations")
            db.execute("DROP TABLE media_attempts")
            db.execute("PRAGMA user_version=1")
        reopened = Repository(self.path)
        self.assertEqual(reopened.get(job)["state"],"ready")
        self.assertEqual(reopened.media_history(job),[])
        with closing(sqlite3.connect(self.path)) as db, db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0],3)


if __name__ == "__main__":
    unittest.main()
