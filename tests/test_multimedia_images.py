"""Offline image fixtures share the existing job queue and verified media store."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
import hashlib
import http.client
import tempfile
import unittest
from unittest.mock import patch

from test_server import ServerBase
from ai_studio.multimedia.catalog import IMAGE_VERSION, IMAGE_SIZES, estimate
from ai_studio.multimedia.contracts import Conflict, InvalidRequest, Request
from ai_studio.multimedia.png_fixture import SIGNATURE, inspect_png, render
from ai_studio.multimedia.repository import Repository
from ai_studio.multimedia.service import Service


class ImageFixtures(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repo=Repository(Path(temp.name)/"jobs.sqlite3")
        self.service=Service(self.repo)
        self.request=Request("demo","demo-image","text_to_image","Fictional image",1,"1:1")

    def ready(self,key,request=None):
        row=self.service.create(key,request or self.request)
        self.repo.request_approval(row["id"])
        return self.repo.approve_demo(row["id"],row["request_hash"],"approval-"+key)

    def done(self,key,request=None):
        row=self.ready(key,request)
        self.service.submit_next(row["id"])
        self.service.poll(row["id"])
        self.assertEqual(self.service.poll(row["id"])["state"],"succeeded")
        return row

    def test_strict_catalog_and_png_dimensions(self):
        self.assertEqual(estimate(self.request).catalog_version,IMAGE_VERSION)
        self.assertEqual(estimate(self.request).upper_microusd,0)
        for ratio,dimensions in IMAGE_SIZES.items():
            r=replace(self.request,ratio=ratio)
            png=render(r)
            self.assertEqual(inspect_png(png,dimensions),dimensions)
            self.assertEqual(png,render(r))
            self.assertNotIn(r.prompt.encode(),png)
        ref=replace(self.request,mode="image_to_image",reference_id="fixture-image")
        self.assertNotEqual(render(ref),render(self.request))
        for bad in (replace(self.request,duration=True),replace(self.request,duration=2),
                    replace(self.request,ratio="bad"),replace(ref,reference_id="../file"),
                    replace(ref,reference_id="https://localhost/a"),replace(self.request,reference_id="fixture-image"),
                    replace(self.request,model="demo-video")):
            with self.assertRaises(InvalidRequest):
                estimate(bad)

    def test_verified_png_idempotent_and_reopened(self):
        row=self.done("verified")
        m=self.service.download(row["id"])
        self.assertEqual((m["state"],m["width"],m["height"],m["duration_ms"]),("verified",512,512,0))
        path=self.repo.path.with_name(self.repo.path.name+".media")/m["token"]/"result.png"
        data=path.read_bytes()
        self.assertEqual(hashlib.sha256(data).hexdigest(),m["sha256"])
        self.assertEqual(inspect_png(data,(512,512)),(512,512))
        restarted=Service(Repository(self.repo.path))
        self.assertEqual(restarted.download(row["id"])["token"],m["token"])
        self.assertIsNone(restarted.submit_next(row["id"]))
        self.assertEqual(len(self.repo.media_history(row["id"])),1)
        path.write_bytes(b"tamper")
        with self.assertRaises(Conflict):
            restarted.download(row["id"])
        self.assertEqual(path.read_bytes(),b"tamper")

    def test_transfer_failure_and_explicit_retry(self):
        row=self.done("retry",replace(self.request,scenario="download_failure"))
        self.assertEqual(self.service.download(row["id"])["state"],"failed")
        m=Service(Repository(self.repo.path)).download(row["id"])
        self.assertEqual((m["attempt"],m["state"]),(2,"verified"))
        self.assertEqual([x["state"] for x in self.repo.media_history(row["id"])],["failed","verified"])
        self.assertEqual([e["state"] for e in self.repo.history(row["id"])].count("submitting"),1)

    def test_shared_queue_and_concurrent_claim(self):
        row=self.ready("image")
        video=self.ready("video",Request("demo","demo-video","text_to_video","Fixture",2,"16:9"))
        def submit(_):
            try:
                result=Service(Repository(self.repo.path)).submit_next(row["id"])
            except Conflict as exc:
                # The nonblocking process mutex refuses concurrent callers by contract.
                # Any other conflict must still fail the test.
                self.assertEqual(str(exc),"operation_busy")
                return "busy"
            if result is None:
                return "already_active"
            self.assertEqual((result["id"],result["state"]),(row["id"],"accepted"))
            return "accepted"
        with ThreadPoolExecutor(max_workers=4) as pool:
            outcomes=list(pool.map(submit,range(8)))
        self.assertEqual(outcomes.count("accepted"),1)
        self.assertEqual(outcomes.count("busy")+outcomes.count("already_active"),7)
        self.assertEqual([e["state"] for e in self.repo.history(row["id"])].count("submitting"),1)
        self.assertEqual(self.repo.get(row["id"])["state"],"accepted")
        self.assertEqual(self.repo.get(video["id"])["state"],"ready")
        self.assertIsNone(self.service.submit_next(video["id"]))
        self.repo.cancel_active_demo(row["id"])
        self.assertEqual(self.service.submit_next(video["id"])["state"],"accepted")

    def test_png_parser_rejects_bad_crc_truncation_and_trailing(self):
        data=render(self.request)
        for bad in (data[:-1],data+b"x",data[:30]+bytes([data[30]^1])+data[31:]):
            with self.assertRaises(ValueError):
                inspect_png(bad,(512,512))
        with self.assertRaises(ValueError):
            inspect_png(data,(640,360))

    def test_image_to_image_verified_fixture(self):
        r=replace(self.request,mode="image_to_image",reference_id="fixture-image",ratio="9:16")
        row=self.done("ref",r)
        m=self.service.download(row["id"])
        self.assertEqual((m["state"],m["width"],m["height"]),("verified",360,640))
        path=self.repo.path.with_name(self.repo.path.name+".media")/m["token"]/"result.png"
        self.assertEqual(path.read_bytes(),render(r))


class ImageHTTP(ServerBase):
    def setUp(self):
        super().setUp()
        self.body={"provider":"demo","model":"demo-image","mode":"text_to_image","prompt":"Fictional PNG",
                   "duration":1,"ratio":"1:1","reference_id":None}
        guard=patch("ai_studio.multimedia.runway_https._exchange",side_effect=AssertionError("network forbidden"))
        guard.start()
        self.addCleanup(guard.stop)

    def create(self,key="image",**changes):
        status,job,_=self.post("/api/creative/jobs",{**self.body,**changes,"request_key":key})
        self.assertEqual(status,200,job)
        return job

    def action(self,job,action,body=None):
        return self.post("/api/creative/jobs/"+job["id"]+"/"+action,body or {})

    def test_catalog_quote_confirmation_preview_and_no_finance(self):
        data=self.req("GET","/api/creative")[1]
        images=[m for m in data["catalog"] if m["model"]=="demo-image"]
        self.assertEqual({m["mode"] for m in images},{"text_to_image","image_to_image"})
        self.assertTrue(all(m["unit"]=="image" and m["microusd_per_image"]==0 and not m["live_enabled"] for m in images))
        q=self.post("/api/creative/estimate",self.body)[1]
        self.assertEqual((q["estimated_microusd"],q["payable_microusd"],q["unit"]),(0,0,"image"))
        job=self.create()
        self.assertEqual(self.create()["id"],job["id"])
        self.assertEqual(self.action(job,"submit")[0],409)
        self.assertEqual(self.action(job,"approve",{"confirmed":False,"request_hash":job["request_hash"]})[0],409)
        self.assertEqual(self.action(job,"approve",{"confirmed":True,"request_hash":"stale"})[0],409)
        self.assertEqual(self.action(job,"approve",{"confirmed":True,"request_hash":job["request_hash"]})[0],200)
        for action in ("submit","poll","poll","download"):
            code,result,_=self.action(job,action)
            self.assertEqual(code,200,result)
        self.assertEqual(result["media_kind"],"image")
        self.assertEqual(result["media_content_type"],"image/png")
        url=result["preview_url"]
        self.assertEqual(self.req("GET",url,session=False)[0],401)
        from ai_studio.auth import COOKIE,get_key
        con=http.client.HTTPConnection("127.0.0.1",self.port,timeout=10)
        try:
            con.request("GET",url,headers={"Cookie":f"{COOKIE}={get_key(self.cfg)}"})
            response=con.getresponse()
            raw=response.read()
            self.assertEqual(response.status,200)
            self.assertEqual(response.getheader("Content-Type"),"image/png")
            self.assertEqual(response.getheader("X-Content-Type-Options"),"nosniff")
            self.assertEqual(inspect_png(raw,(512,512)),(512,512))
        finally:
            con.close()
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM costs")[0],0)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_reservations")[0],0)
        repo=Repository(self.cfg.data_dir/"multimedia"/"jobs.sqlite3")
        m=repo.media_history(job["id"])[-1]
        final=repo.path.with_name(repo.path.name+".media")/m["token"]/"result.png"
        final.write_bytes(b"tamper")
        self.assertEqual(self.req("GET",url)[0],409)

    def test_api_rejects_live_invalid_reference_and_wrong_model(self):
        for changes in ({"provider":"openai"},{"provider":"runway"},{"duration":True},
                        {"mode":"image_to_image","reference_id":"https://localhost/image.png"},
                        {"mode":"image_to_image","reference_id":"../image.png"},
                        {"live":True},{"model":"demo-video"}):
            self.assertIn(self.post("/api/creative/jobs",{**self.body,**changes,"request_key":"bad"})[0],(400,403))
        self.assertEqual(self.req("POST","/api/creative/jobs",{**self.body,"request_key":"csrf"})[0],403)
        row=self.create("ref",mode="image_to_image",reference_id="fixture-image")
        self.assertEqual(row["request"]["reference_id"],"fixture-image")
