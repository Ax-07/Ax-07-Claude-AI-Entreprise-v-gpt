"""Versioned transcription fixtures on the existing persistent queue."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
import hashlib
import json
import tempfile
import unittest
from unittest.mock import patch

from test_server import ServerBase
from ai_studio.multimedia.catalog import TRANSCRIPT_FORMAT,TRANSCRIPT_VERSION,estimate,estimate_local
from ai_studio.multimedia.contracts import Conflict,InvalidRequest,Request
from ai_studio.multimedia.repository import Repository
from ai_studio.multimedia.service import Service
from ai_studio.multimedia.transcript_fixture import inspect_transcript,render_transcript,source_wav


def request(**changes):
    return replace(Request("elevenlabs","fixture-stt","speech_to_text","Fictional transcription",2,
                           TRANSCRIPT_FORMAT,"fixture-audio"),**changes)


class TranscriptFixtures(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repo=Repository(Path(temp.name)/"jobs.sqlite3")
        self.service=Service(self.repo)

    def ready(self,key,r=None):
        row=self.service.create(key,r or request())
        self.repo.request_approval(row["id"])
        return self.repo.approve_demo(row["id"],row["request_hash"],"approval-"+key)

    def test_strict_reference_and_version(self):
        self.assertEqual(estimate_local(request()).catalog_version,TRANSCRIPT_VERSION)
        self.assertEqual(estimate_local(request()).upper_microusd,0)
        with self.assertRaises(InvalidRequest):
            estimate(request())
        for bad in (request(reference_id="../audio.wav"),request(reference_id="https://localhost/a.wav"),
                    request(reference_id=None),request(duration=True),request(duration=5),request(ratio="mp3")):
            with self.assertRaises(InvalidRequest):
                estimate_local(bad)

    def test_canonical_text_source_and_tamper(self):
        r=request()
        data=render_transcript(r)
        x=inspect_transcript(data,r)
        self.assertEqual(x["source"]["sha256"],hashlib.sha256(source_wav(r.reference_id)).hexdigest())
        self.assertEqual(x["language"],"fr")
        self.assertFalse(x["recognized_speech"])
        self.assertEqual(x["segments"][-1]["end_ms"],2000)
        b=request(reference_id="fixture-audio-b")
        self.assertNotEqual(data,render_transcript(b))
        self.assertEqual(inspect_transcript(render_transcript(b),b)["language"],"en")
        for bad in (data+b" ",data[:-1],data.replace(b'"simulated":true',b'"simulated":false'),
                    data.replace(b'"start_ms":0',b'"start_ms":-1'),data.replace(b'"language":"fr"',b'"language":"fr","language":"fr"'),
                    b'{}',render_transcript(b)):
            with self.assertRaises(ValueError):
                inspect_transcript(bad,r)

    def test_concurrent_submission_persistence_retry_and_corruption(self):
        row=self.ready("transcript",request(scenario="download_failure"))
        other=self.ready("other",Request("demo","demo-image","text_to_image","Fixture",1,"1:1"))
        def submit(_):
            try:
                result=Service(Repository(self.repo.path)).submit_next(row["id"])
            except Conflict as exc:
                self.assertEqual(str(exc),"operation_busy")
                return False
            return result is not None
        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(sum(pool.map(submit,range(8))),1)
        self.assertIsNone(self.service.submit_next(other["id"]))
        self.service.poll(row["id"])
        self.service.poll(row["id"])
        self.assertEqual(self.service.download(row["id"])["state"],"failed")
        m=Service(Repository(self.repo.path)).download(row["id"])
        self.assertEqual(m["state"],"verified")
        path=self.repo.path.with_name(self.repo.path.name+".media")/m["token"]/"result.json"
        self.assertEqual(inspect_transcript(path.read_bytes(),request())["language"],"fr")
        self.assertEqual(self.service.download(row["id"])["token"],m["token"])
        self.assertEqual([e["state"] for e in self.repo.history(row["id"])].count("submitting"),1)
        path.write_bytes(b"{}")
        with self.assertRaises(Conflict):
            self.service.download(row["id"])
        self.assertEqual(path.read_bytes(),b"{}")


class TranscriptHTTP(ServerBase):
    def test_owner_consent_persisted_json_and_no_cost(self):
        from dataclasses import asdict
        r=request(reference_id="fixture-audio-b",prompt="<script>not a transcript</script>")
        body=asdict(r)
        body.pop("scenario")
        # No provider transport or real speech synthesis.
        with patch("ai_studio.tts._post",side_effect=AssertionError("network forbidden")),patch("ai_studio.tts.speaker",side_effect=AssertionError("real speech forbidden")):
            status,job,_=self.post("/api/creative/jobs",{**body,"request_key":"transcript-http"})
            self.assertEqual(status,200,job)
            route="/api/creative/jobs/"+job["id"]+"/"
            self.assertEqual(self.post(route+"submit",{})[0],409)
            self.assertEqual(self.post(route+"approve",{"confirmed":False,"request_hash":job["request_hash"]})[0],409)
            self.assertEqual(self.post(route+"approve",{"confirmed":True,"request_hash":job["request_hash"]})[0],200)
            for action in ("submit","poll","poll","download"):
                status,result,_=self.post(route+action,{})
                self.assertEqual(status,200,result)
            self.assertEqual(result["media_kind"],"text")
            self.assertEqual(result["media_content_type"],"application/json")
            self.assertEqual(self.req("GET",result["preview_url"],session=False)[0],401)
            status,x,_=self.req("GET",result["preview_url"])
            self.assertEqual(status,200)
            self.assertEqual(x["text"],"Fictional segment A. Fictional segment B.")
            self.assertNotIn("<script>",json.dumps(x))
            self.assertEqual(self.db.one("SELECT COUNT(*) FROM costs")[0],0)
            self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_reservations")[0],0)
            self.assertEqual(self.post("/api/creative/jobs",{**body,"reference_id":"https://localhost/a.wav","request_key":"bad"})[0],400)
            self.assertEqual(self.post("/api/creative/jobs",{**body,"live":True,"request_key":"bad"})[0],400)
            repo=Repository(self.cfg.data_dir/"multimedia"/"jobs.sqlite3")
            m=repo.media_history(job["id"])[-1]
            final=repo.path.with_name(repo.path.name+".media")/m["token"]/"result.json"
            final.write_bytes(b"{}")
            self.assertEqual(self.req("GET",result["preview_url"])[0],409)
