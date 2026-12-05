"""Local authenticated API, real fictitious media, no provider connection."""
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
import http.client
import json
import os
import subprocess
import threading
from pathlib import Path
import unittest
from unittest.mock import patch

from test_server import ServerBase
from ai_studio.multimedia.repository import Repository


class CreativeTests(ServerBase):
    def setUp(self):
        super().setUp()
        self.body={"provider":"demo","model":"demo-video","mode":"text_to_video",
                   "prompt":"Fixture API","duration":2,"ratio":"16:9","reference_id":None}
        self.guard=patch("ai_studio.multimedia.runway_https._exchange",side_effect=AssertionError("live exchange"))
        self.guard.start()
        self.addCleanup(self.guard.stop)

    def create(self,key="test",**changes):
        status,job,_=self.post("/api/creative/jobs",{**self.body,**changes,"request_key":key})
        self.assertEqual(status,200,job)
        return job

    def action(self,job,action,body=None):
        return self.post("/api/creative/jobs/"+job["id"]+"/"+action,body or {})

    def approve(self,job):
        status,result,_=self.action(job,"approve",{"confirmed":True,"request_hash":job["request_hash"]})
        self.assertEqual(status,200,result)
        return result

    def test_auth_csrf_and_live_refusal(self):
        self.assertEqual(self.req("GET","/api/creative",session=False)[0],401)
        self.assertEqual(self.req("POST","/api/creative/jobs",self.body)[0],403)
        self.assertEqual(self.req("POST","/api/creative/settings",{"preferred_provider":"demo"},
                                  {"X-AI-Studio":"1","Origin":"https://evil.invalid"})[0],403)
        self.assertEqual(self.post("/api/creative/settings",{"preferred_provider":"runway","live_enabled":True})[0],400)
        self.assertEqual(self.post("/api/creative/jobs",{**self.body,"request_key":"paid","live":True})[0],400)

    def test_concurrent_requests_and_targeted_submit(self):
        def create(_):
            return self.create("concurrent")
        with ThreadPoolExecutor(max_workers=4) as pool:
            jobs=list(pool.map(create,range(8)))
        self.assertEqual(len({j["id"] for j in jobs}),1)
        job=jobs[0]
        self.approve(job)
        with ThreadPoolExecutor(max_workers=4) as pool:
            responses=list(pool.map(lambda _:self.action(job,"submit"),range(4)))
        self.assertEqual([x[0] for x in responses].count(200),1)
        self.assertTrue(all(x[0] in (200,409) for x in responses))
        history=self.req("GET","/api/creative/jobs/"+job["id"]+"/history")[1]
        self.assertEqual([e["state"] for e in history["events"]].count("submitting"),1)
        self.assertEqual(history["job"]["state"],"accepted")

    def test_server_restart_preserves_validation_preference_and_media(self):
        job=self.create("restart")
        self.approve(job)
        self.action(job,"submit")
        self.action(job,"poll")
        self.action(job,"poll")
        self.assertEqual(self.action(job,"download")[1]["media_state"],"verified")
        self.assertEqual(self.post("/api/creative/settings",{"preferred_provider":"runway"})[0],200)
        # Reopen the real local HTTP service against the same data directory.
        self.srv.shutdown()
        self.srv.server_close()
        from ai_studio.config import load_config
        from ai_studio.server import make_server
        restarted=make_server(load_config(self.dir),0)
        self.addCleanup(restarted.server_close)
        self.addCleanup(restarted.shutdown)
        threading.Thread(target=restarted.serve_forever,daemon=True).start()
        self.port=restarted.server_address[1]
        status,data,_=self.req("GET","/api/creative")
        self.assertEqual(status,200)
        self.assertEqual(data["settings"]["preferred_provider"],"runway")
        self.assertEqual(data["jobs"][0]["id"],job["id"])
        self.assertEqual(data["jobs"][0]["state"],"succeeded")
        self.assertEqual(data["jobs"][0]["media_state"],"verified")
        self.assertEqual(self.create("restart")["id"],job["id"])
        self.assertEqual(self.action(job,"submit")[0],409)
        history=self.req("GET","/api/creative/jobs/"+job["id"]+"/history")[1]
        self.assertEqual(len(history["media"]),1)
        self.assertEqual([e["state"] for e in history["events"]].count("ready"),1)

    def test_strict_json_and_size_limits(self):
        from ai_studio.auth import COOKIE,get_key
        headers={"Cookie":f"{COOKIE}={get_key(self.cfg)}","X-AI-Studio":"1","Content-Type":"application/json"}
        for raw,expected in ((b'{"preferred_provider":"demo","preferred_provider":"runway"}',400),
                             (b'{"preferred_provider":NaN}',400),(b'[]',400),
                             (b'\xff',400),(b" "*16385,413)):
            with self.subTest(expected=expected,raw=raw[:50]):
                conn=http.client.HTTPConnection("127.0.0.1",self.port,timeout=10)
                try:
                    conn.request("POST","/api/creative/settings",body=raw,headers=headers)
                    reply=conn.getresponse();reply.read()
                    self.assertEqual(reply.status,expected)
                finally:
                    conn.close()
        self.assertEqual(self.req("GET","/api/creative")[1]["settings"]["preferred_provider"],"demo")

    def test_runway_cancel_remains_uncertain_no_replay(self):
        job=self.create(provider="runway",model="gen4.5")
        self.approve(job)
        self.action(job,"submit")
        self.assertEqual(self.action(job,"cancel",{"confirmed":False})[0],409)
        self.assertEqual(self.action(job,"cancel",{"confirmed":True})[1]["state"],"uncertain")
        self.assertEqual(self.action(job,"cancel",{"confirmed":True})[0],409)
        self.assertEqual(self.action(job,"resolve",{"confirmed":True})[1]["state"],"failed")

    def test_catalog_preferences_and_no_secret_leak(self):
        with patch.dict(os.environ,{"RUNWAYML_API_SECRET":"fixture-secret-not-real"}):
            code,data,_=self.req("GET","/api/creative")
            self.assertEqual(code,200)
            self.assertTrue(all(not m["live_enabled"] for m in data["catalog"]))
            self.assertNotIn("fixture-secret-not-real",json.dumps(data))
            self.assertEqual(self.post("/api/creative/settings",{"preferred_provider":"runway"})[0],200)
            self.assertEqual(self.req("GET","/api/creative")[1]["settings"]["preferred_provider"],"runway")
        self.assertEqual(self.post("/api/creative/settings",{"preferred_provider":"runway","api_key":"secret"})[0],400)

    def test_estimate_and_reference_validation(self):
        body={**self.body,"provider":"runway","model":"gen4_turbo","mode":"image_to_video","duration":5,"reference_id":"fixture-image"}
        status,data,_=self.post("/api/creative/estimate",body)
        self.assertEqual(status,200)
        self.assertEqual((data["estimated_microusd"],data["payable_microusd"]),(250000,0))
        for bad in ({"reference_id":"https://localhost/a.png"},{"duration":True},{"prompt":"\ud800"},{"model":"other"}):
            self.assertEqual(self.post("/api/creative/estimate",{**body,**bad})[0],400)

    def test_human_approval_and_targeted_submission(self):
        a,b=self.create("a"),self.create("b")
        self.assertEqual(self.action(a,"submit")[0],409)
        self.assertEqual(self.action(a,"approve",{"confirmed":False,"request_hash":a["request_hash"]})[0],409)
        self.assertEqual(self.action(a,"approve",{"confirmed":True,"request_hash":"stale"})[0],409)
        self.approve(a);self.approve(b)
        self.assertEqual(self.action(b,"submit")[1]["state"],"accepted")
        history=self.req("GET","/api/creative/jobs/"+a["id"]+"/history")[1]
        self.assertEqual(history["job"]["state"],"ready")
        self.assertEqual(self.action(a,"submit")[0],409)
        self.assertEqual(self.action(b,"cancel",{"confirmed":True})[1]["state"],"cancelled")
        self.assertEqual(self.action(a,"submit")[1]["state"],"accepted")

    def test_idempotent_creation_and_no_paths(self):
        a=self.create()
        self.assertEqual(self.create()["id"],a["id"])
        self.assertEqual(self.post("/api/creative/jobs",{**self.body,"request_key":"test","prompt":"Changed"})[0],409)
        self.assertNotIn("claim_token",json.dumps(a))
        self.assertNotIn("request_json",json.dumps(a))
        self.assertEqual(self.req("GET","/api/creative/jobs/..%2fconfig.json/history")[0],400)

    def test_preview_bytes_integrity_and_auth(self):
        a=self.create()
        url="/api/creative/jobs/"+a["id"]+"/preview"
        self.assertEqual(self.req("GET",url)[0],409)
        self.approve(a)
        self.action(a,"submit");self.action(a,"poll")
        self.assertEqual(self.action(a,"poll")[1]["state"],"succeeded")
        status,data,_=self.action(a,"download")
        self.assertEqual(status,200,data)
        self.assertEqual(data["preview_url"],url)
        self.assertEqual(self.req("GET",url,session=False)[0],401)
        from ai_studio.auth import COOKIE,get_key
        conn=http.client.HTTPConnection("127.0.0.1",self.port,timeout=10)
        try:
            conn.request("GET",url,headers={"Cookie":f"{COOKIE}={get_key(self.cfg)}"})
            r=conn.getresponse();raw=r.read()
            self.assertEqual(r.status,200);self.assertEqual(r.getheader("Content-Type"),"video/mp4")
            self.assertEqual(raw[4:8],b"ftyp")
        finally:
            conn.close()
        repo=Repository(self.cfg.data_dir/"multimedia"/"jobs.sqlite3")
        media=repo.media_history(a["id"])[-1]
        final=repo.path.with_name(repo.path.name+".media")/media["token"]/"result.mp4"
        # Decode the actual served media, not just its MP4 header.
        from ai_studio.multimedia.media import _tool
        subprocess.run([_tool("ffmpeg"),"-nostdin","-v","error","-xerror","-i",str(final),"-f","null","-"],
                       check=True,timeout=20,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        for range_value,expected,content in (("bytes=4-7",206,b"ftyp"),("bytes=-4",206,raw[-4:]),
                ("bytes=4-",206,raw[4:]),("bytes=9999999999-",416,b""),("bytes=0-1,4-7",416,b"")):
            with self.subTest(range=range_value):
                conn=http.client.HTTPConnection("127.0.0.1",self.port,timeout=10)
                try:
                    conn.request("GET",url,headers={"Cookie":f"{COOKIE}={get_key(self.cfg)}","Range":range_value})
                    response=conn.getresponse();data=response.read()
                    self.assertEqual((response.status,data),(expected,content))
                    self.assertEqual(response.getheader("Accept-Ranges"),"bytes")
                finally:
                    conn.close()
        final.write_bytes(b"corrupt")
        self.assertEqual(self.req("GET",url)[0],409)
        self.assertEqual(self.req("GET",url,headers={"Range":"bytes=0-7"})[0],409)
        self.assertEqual(self.req("GET",url,headers={"Range":"bytes=0-7"},session=False)[0],401)

    def test_runway_persistent_fixture_and_media(self):
        a=self.create(provider="runway",model="gen4.5")
        self.assertEqual(a["estimated_microusd"],240000)
        self.approve(a)
        self.assertEqual(self.action(a,"submit")[1]["state"],"accepted")
        now=100000
        with patch("ai_studio.multimedia.repository._now",side_effect=lambda:now):
            self.assertEqual(self.action(a,"poll")[1]["state"],"running")
            self.assertEqual(self.action(a,"poll")[0],409)
            now+=5000
            self.assertEqual(self.action(a,"poll")[1]["state"],"succeeded")
            now+=5000
            status,data,_=self.action(a,"download")
            self.assertEqual(status,200,data)
            self.assertEqual(data["media_state"],"verified")
            self.assertEqual(self.action(a,"download")[1]["preview_url"],data["preview_url"])
        history=self.req("GET","/api/creative/jobs/"+a["id"]+"/history")[1]
        self.assertEqual(len(history["media"]),1)
        self.assertNotIn("cloudfront",json.dumps(history))
        self.assertEqual(history["job"]["payable_microusd"],0)


    def test_concurrent_preview_waits_for_real_mutex_without_replay(self):
        from ai_studio.auth import COOKIE, get_key
        from ai_studio.multimedia.creative import sleep as real_sleep
        import hashlib
        jobs = [
            self.create("preview-mp4"),
            self.create("preview-png", model="demo-image", mode="text_to_image", duration=1, ratio="1:1"),
            self.create("preview-wav", provider="elevenlabs", model="fixture-tts",
                        mode="text_to_speech", duration=2, ratio="pcm16_mono_16000",
                        reference_id="fixture-voice-a"),
        ]
        for job in jobs:
            self.approve(job)
            self.assertEqual(self.action(job,"submit")[0],200)
            self.assertEqual(self.action(job,"poll")[0],200)
            self.assertEqual(self.action(job,"poll")[1]["state"],"succeeded")
            self.assertEqual(self.action(job,"download")[1]["media_state"],"verified")
        repo=Repository(self.cfg.data_dir/"multimedia"/"jobs.sqlite3")
        before=[(repo.get(j["id"]),repo.history(j["id"]),repo.media_history(j["id"])) for j in jobs]
        entered=threading.Event()
        def observed_sleep(seconds):
            # Observe a real acquisition refusal; do not mock the native mutex.
            entered.set()
            real_sleep(seconds)
        def preview(job):
            with closing(http.client.HTTPConnection("127.0.0.1",self.port,timeout=10)) as conn:
                conn.request("GET","/api/creative/jobs/"+job["id"]+"/preview",
                             headers={"Cookie":f"{COOKIE}={get_key(self.cfg)}"})
                response=conn.getresponse()
                return response.status,response.getheader("Content-Type"),response.read()
        with patch("ai_studio.multimedia.creative.sleep",side_effect=observed_sleep):
            with ThreadPoolExecutor(max_workers=3) as pool:
                with repo.operation_lock():
                    futures=[pool.submit(preview,job) for job in jobs]
                    self.assertTrue(entered.wait(5),"No actual mutex contention observed")
                outputs=[f.result(timeout=10) for f in futures]
        for (status,mime,data),expected,history in zip(outputs,("video/mp4","image/png","audio/wav"),before):
            self.assertEqual((status,mime),(200,expected))
            self.assertEqual(hashlib.sha256(data).hexdigest(),history[2][-1]["sha256"])
        self.assertEqual([(repo.get(j["id"]),repo.history(j["id"]),repo.media_history(j["id"])) for j in jobs],before)

    def test_preview_persistent_mutex_refusal_is_not_bypassed(self):
        job=self.create("preview-busy",model="demo-image",mode="text_to_image",duration=1,ratio="1:1")
        self.approve(job)
        self.action(job,"submit");self.action(job,"poll");self.action(job,"poll")
        self.assertEqual(self.action(job,"download")[1]["media_state"],"verified")
        repo=Repository(self.cfg.data_dir/"multimedia"/"jobs.sqlite3")
        before=repo.get(job["id"]),repo.history(job["id"]),repo.media_history(job["id"])
        with repo.operation_lock():
            status,body,_=self.req("GET","/api/creative/jobs/"+job["id"]+"/preview")
            self.assertEqual((status,body),(409,{"error":"operation_busy"}))
        self.assertEqual((repo.get(job["id"]),repo.history(job["id"]),repo.media_history(job["id"])),before)
