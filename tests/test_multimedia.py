from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from ai_studio.multimedia.catalog import estimate, list_models, validate
from ai_studio.multimedia.contracts import Conflict, InvalidRequest, PaidDisabled, Request, State
from ai_studio.multimedia.repository import Repository
from ai_studio.multimedia.service import Service


class MultimediaTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "cloud.sqlite3"
        self.repo = Repository(self.path)
        self.service = Service(self.repo)
        self.request = Request("demo","demo-video","text_to_video","A fictional scene",5,"16:9")

    def ready(self, key="key", scenario="success"):
        row = self.service.create(key,replace(self.request,scenario=scenario))
        self.repo.request_approval(row["id"])
        return self.repo.approve_demo(row["id"],row["request_hash"],"approval-"+key)

    def test_catalog_and_quote(self):
        self.assertEqual(estimate(self.request).upper_microusd,0)
        self.assertTrue(all(not m.enabled for m in list_models() if m.provider != "demo"))
        for bad in (replace(self.request,duration=True),replace(self.request,duration=3),
                    replace(self.request,ratio="bad"),replace(self.request,prompt=" "),
                    replace(self.request,scenario="unsupported"),replace(self.request,provider=[]),
                    replace(self.request,mode="image_to_video",reference_id="https://example.test/x")):
            with self.subTest(bad=bad), self.assertRaises(InvalidRequest):
                validate(bad)
        self.assertEqual(estimate(replace(self.request,mode="image_to_video",reference_id="asset_1")).upper_microusd,0)

    def test_paid_disabled(self):
        with patch("ai_studio.multimedia.demo.DemoProvider.submit") as submit:
            with self.assertRaises(PaidDisabled):
                self.service.create("paid",replace(self.request,provider="runway",model="gen4.5"))
            self.assertIsNone(self.service.submit_next())
            submit.assert_not_called()

    def test_request_idempotency_and_conflict(self):
        a = self.service.create("same",self.request)
        b = self.service.create("same",self.request)
        self.assertEqual(a["id"],b["id"])
        with self.assertRaises(Conflict):
            self.service.create("same",replace(self.request,prompt="different"))

    def test_concurrent_create(self):
        def create(_):
            return Service(Repository(self.path)).create("same",self.request)["id"]
        with ThreadPoolExecutor(max_workers=8) as pool:
            self.assertEqual(len(set(pool.map(create,range(16)))),1)

    def test_approval_is_required_and_bound(self):
        a = self.service.create("a",self.request)
        self.assertIsNone(self.service.submit_next())
        self.repo.request_approval(a["id"])
        with self.assertRaises(Conflict):
            self.repo.approve_demo(a["id"],"wrong","approval")
        self.repo.approve_demo(a["id"],a["request_hash"],"approval")
        b = self.service.create("b",self.request)
        self.repo.request_approval(b["id"])
        with self.assertRaises(Conflict):
            self.repo.approve_demo(b["id"],b["request_hash"],"approval")

    def test_concurrent_claim_and_one_inflight(self):
        a = self.ready("a")
        self.ready("b")
        with ThreadPoolExecutor(max_workers=8) as pool:
            rows = list(pool.map(lambda _: Repository(self.path).claim(), range(16)))
        winners = [r for r in rows if r]
        self.assertEqual(len(winners),1)
        self.assertEqual(winners[0]["state"],"submitting")
        self.assertIsNone(self.repo.claim())

    def test_success_restart_and_history(self):
        a = self.ready()
        self.assertEqual(self.service.submit_next()["state"],"accepted")
        reopened = Service(Repository(self.path))
        self.assertEqual(reopened.poll(a["id"])["state"],"running")
        self.assertEqual(reopened.poll(a["id"])["state"],"succeeded")
        self.assertEqual(reopened.poll(a["id"])["state"],"succeeded")
        self.assertEqual([e["state"] for e in self.repo.history(a["id"])],
                         ["draft","awaiting_approval","ready","submitting","accepted","running","succeeded"])

    def test_lost_response_never_replayed(self):
        a = self.ready("a","lost_response")
        self.ready("b")
        self.assertEqual(self.service.submit_next()["state"],"uncertain")
        reopened = Service(Repository(self.path))
        self.assertIsNone(reopened.submit_next())
        with self.assertRaises(Conflict):
            self.repo.resolve_demo_uncertain(a["id"],confirmed=False)
        self.repo.resolve_demo_uncertain(a["id"],confirmed=True)
        self.assertEqual(reopened.submit_next()["state"],"accepted")
        self.assertEqual(self.repo.get(a["id"])["state"],"failed")

    def test_crash_recovery_and_stale_claim(self):
        a = self.ready()
        claim = self.repo.claim()
        reopened = Repository(self.path)
        self.assertIsNone(reopened.claim())
        with self.assertRaises(Conflict):
            reopened.recover_submission(a["id"],worker_stopped=False)
        reopened.recover_submission(a["id"],worker_stopped=True)
        with self.assertRaises(Conflict):
            self.repo.finish_submission(a["id"],claim["claim_token"],State.ACCEPTED,remote_id="demo-stale")
        self.assertEqual(reopened.get(a["id"])["state"],"uncertain")

    def test_definitive_refusals(self):
        for scenario in ("auth","balance","limit","rate_limit"):
            with self.subTest(scenario=scenario):
                self.ready(scenario,scenario)
                row = self.service.submit_next()
                self.assertEqual((row["state"],row["error_code"]),("failed",scenario))

    def test_unknown_poll_blocks(self):
        a = self.ready("a","unknown")
        self.service.submit_next()
        self.assertEqual(self.service.poll(a["id"])["state"],"uncertain")
        self.assertIsNone(self.service.submit_next())

    def test_stale_poll(self):
        a = self.ready()
        row = self.service.submit_next()
        self.repo.record_poll(a["id"],row["revision"],State.RUNNING)
        with self.assertRaises(Conflict):
            self.repo.record_poll(a["id"],row["revision"],State.SUCCEEDED)

    def test_slow_and_queued(self):
        for scenario in ("slow","queued"):
            a = self.ready(scenario,scenario)
            self.service.submit_next()
            self.assertIn(self.service.poll(a["id"])["state"],("accepted","running"))
            for _ in range(8):
                row = self.service.poll(a["id"])
            self.assertEqual(row["state"],"succeeded")

    def test_terminal_failure_and_cancellation(self):
        for scenario, expected in (("failed","failed"),("cancel","cancelled")):
            a = self.ready(scenario,scenario)
            self.service.submit_next()
            self.service.poll(a["id"])
            self.assertEqual(self.service.poll(a["id"])["state"],expected)
        a = self.ready("local")
        self.repo.cancel_local(a["id"])
        self.assertIsNone(self.service.submit_next())

    def test_unknown_schema_refused(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("PRAGMA user_version=99")
        with self.assertRaises(Conflict):
            Repository(self.path)


if __name__ == "__main__":
    unittest.main()
