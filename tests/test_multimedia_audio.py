"""ElevenLabs capability simulation: no network, billing, voice synthesis or cloning."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from io import BytesIO
from pathlib import Path
import hashlib
import http.client
import json
import tempfile
import unittest
from unittest.mock import patch
import wave

from test_server import ServerBase
from ai_studio.multimedia.catalog import AUDIO_FORMAT,AUDIO_MODELS,AUDIO_REFERENCES,AUDIO_VERSION,TRANSCRIPT_MODEL,estimate,estimate_local
from ai_studio.multimedia.contracts import Conflict,InvalidRequest,PaidDisabled,Request
from ai_studio.multimedia.demo import ElevenLabsFixtureProvider
from ai_studio.multimedia.repository import Repository
from ai_studio.multimedia.service import Service
from ai_studio.multimedia.wav_fixture import inspect_wav,render_wav


def request(model="fixture-tts",**changes):
    mode=AUDIO_MODELS[model]
    refs=AUDIO_REFERENCES.get(mode,())
    return replace(Request("elevenlabs",model,mode,"Fictional audio",2,AUDIO_FORMAT,refs[0] if refs else None),**changes)


class AudioFixtures(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repo=Repository(Path(temp.name)/"jobs.sqlite3")
        self.service=Service(self.repo)

    def ready(self,key,r=None):
        row=self.service.create(key,r or request())
        self.repo.request_approval(row["id"])
        return self.repo.approve_demo(row["id"],row["request_hash"],"approval-"+key)

    def done(self,key,r=None):
        row=self.ready(key,r)
        self.assertEqual(self.service.submit_next(row["id"])["state"],"accepted")
        self.service.poll(row["id"])
        self.assertEqual(self.service.poll(row["id"])["state"],"succeeded")
        return row

    def test_catalog_closed_live_models_and_strict_references(self):
        self.assertEqual(set(ElevenLabsFixtureProvider().list_models()),set(AUDIO_MODELS)|{TRANSCRIPT_MODEL})
        for model in AUDIO_MODELS:
            r=request(model)
            self.assertEqual(estimate_local(r).catalog_version,AUDIO_VERSION)
            self.assertEqual(estimate_local(r).upper_microusd,0)
            with self.assertRaises(InvalidRequest):
                estimate(r)
        for bad in (request(duration=True),request(duration=11),request(ratio="mp3"),
                    request(reference_id="real-voice"),request(reference_id="https://localhost/a.wav"),
                    request(reference_id="../audio.wav"),request("fixture-sfx",reference_id="fixture-voice-a")):
            with self.assertRaises(InvalidRequest):
                estimate_local(bad)
        with self.assertRaises(PaidDisabled):
            self.service.create("live",replace(request(),model="eleven_multilingual_v2"))

    def test_real_pcm_for_each_mode_and_duration(self):
        distinct=set()
        for model in AUDIO_MODELS:
            for duration in (2,5,10):
                r=request(model,duration=duration)
                data=render_wav(r)
                self.assertEqual(data,render_wav(r))
                self.assertEqual(inspect_wav(data,duration)["duration_ms"],duration*1000)
                with wave.open(BytesIO(data),"rb") as audio:
                    self.assertEqual((audio.getnchannels(),audio.getsampwidth(),audio.getframerate(),audio.getnframes()),
                                     (1,2,16000,duration*16000))
                    self.assertNotEqual(audio.readframes(audio.getnframes()),b"\0"*(duration*32000))
                self.assertNotIn(r.prompt.encode(),data)
                if duration==2:
                    distinct.add(hashlib.sha256(data).hexdigest())
        self.assertEqual(len(distinct),len(AUDIO_MODELS))

    def test_wav_validation_rejects_malformed_headers_and_sizes(self):
        data=render_wav(request())
        for bad in (data[:-1],data+b"x",b"XXXX"+data[4:],data[:20]+b"\x03\x00"+data[22:],
                    data[:24]+b"\xff\xff\xff\xff"+data[28:],data[:36]+b"JUNK"+data[40:]):
            with self.assertRaises(ValueError):
                inspect_wav(bad,2)
        with self.assertRaises(ValueError):
            inspect_wav(data,5)

    def test_verified_audio_reopen_idempotence_and_tamper(self):
        row=self.done("wav")
        m=self.service.download(row["id"])
        self.assertEqual((m["state"],m["duration_ms"],m["width"],m["height"]),("verified",2000,0,0))
        final=self.repo.path.with_name(self.repo.path.name+".media")/m["token"]/"result.wav"
        data=final.read_bytes()
        self.assertEqual(hashlib.sha256(data).hexdigest(),m["sha256"])
        new=Service(Repository(self.repo.path))
        self.assertEqual(new.download(row["id"])["token"],m["token"])
        self.assertIsNone(new.submit_next(row["id"]))
        self.assertEqual(len(self.repo.media_history(row["id"])),1)
        final.write_bytes(b"tamper")
        with self.assertRaises(Conflict):
            new.download(row["id"])
        self.assertEqual(final.read_bytes(),b"tamper")

    def test_transfer_retry_and_uncertain_no_replay(self):
        row=self.done("retry",request(scenario="download_failure"))
        self.assertEqual(self.service.download(row["id"])["state"],"failed")
        self.assertEqual(Service(Repository(self.repo.path)).download(row["id"])["state"],"verified")
        self.assertEqual([x["state"] for x in self.repo.media_history(row["id"])],["failed","verified"])
        self.assertEqual([e["state"] for e in self.repo.history(row["id"])].count("submitting"),1)
        u=self.ready("unknown",request(scenario="lost_response"))
        self.assertEqual(self.service.submit_next(u["id"])["state"],"uncertain")
        self.assertIsNone(self.service.submit_next(u["id"]))
        self.repo.resolve_demo_uncertain(u["id"],confirmed=True)
        self.assertIsNone(self.service.submit_next(u["id"]))

    def test_shared_queue_concurrent_audio_image_video(self):
        audio=self.ready("audio")
        image=self.ready("image",Request("demo","demo-image","text_to_image","Fixture",1,"1:1"))
        video=self.ready("video",Request("demo","demo-video","text_to_video","Fixture",2,"16:9"))
        def submit(_):
            try:
                result=Service(Repository(self.repo.path)).submit_next(audio["id"])
            except Conflict as exc:
                self.assertEqual(str(exc),"operation_busy")
                return False
            if result is None:
                return False
            self.assertEqual((result["id"],result["state"]),(audio["id"],"accepted"))
            return True
        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(sum(pool.map(submit,range(8))),1)
        self.assertEqual([e["state"] for e in self.repo.history(audio["id"])].count("submitting"),1)
        for other in (image,video):
            self.assertIsNone(self.service.submit_next(other["id"]))
            self.assertEqual(self.repo.get(other["id"])["state"],"ready")
        self.repo.cancel_active_demo(audio["id"])
        self.assertEqual(self.service.submit_next(image["id"])["state"],"accepted")


class AudioHTTP(ServerBase):
    def setUp(self):
        super().setUp()
        self.body={"provider":"elevenlabs","model":"fixture-tts","mode":"text_to_speech","prompt":"Fictional WAV",
                   "duration":2,"ratio":AUDIO_FORMAT,"reference_id":"fixture-voice-a"}
        for path in ("ai_studio.tts._post","ai_studio.tts._get","ai_studio.tts._key","ai_studio.tts.speaker",
                     "ai_studio.multimedia.runway_https._exchange"):
            guard=patch(path,side_effect=AssertionError("real provider path forbidden"))
            guard.start()
            self.addCleanup(guard.stop)

    def post_job(self,key="wav",**changes):
        return self.post("/api/creative/jobs",{**self.body,**changes,"request_key":key})

    def action(self,job,action,body=None):
        return self.post("/api/creative/jobs/"+job["id"]+"/"+action,body or {})

    def test_catalog_consent_real_wav_range_and_no_charges(self):
        status,view,_=self.req("GET","/api/creative")
        self.assertEqual(status,200)
        models=[m for m in view["catalog"] if m["provider"]=="elevenlabs"]
        self.assertEqual({m["model"] for m in models},set(AUDIO_MODELS)|{TRANSCRIPT_MODEL})
        self.assertTrue(all(not m["live_enabled"] and m["commercial_price"] is None for m in models))
        self.assertTrue(next(x for x in view["settings"]["audio_capabilities"] if x["mode"]=="speech_to_text")["simulation_available"])
        self.assertEqual(self.post("/api/creative/settings",{"preferred_provider":"elevenlabs"})[0],200)
        self.assertEqual(self.req("GET","/api/creative")[1]["settings"]["preferred_provider"],"elevenlabs")
        q=self.post("/api/creative/estimate",self.body)[1]
        self.assertEqual((q["payable_microusd"],q["estimated_microusd"],q["commercial_price"]),(0,0,None))
        code,job,_=self.post_job()
        self.assertEqual(code,200,job)
        self.assertEqual(self.post_job()[1]["id"],job["id"])
        self.assertEqual(self.action(job,"submit")[0],409)
        self.assertEqual(self.action(job,"approve",{"confirmed":False,"request_hash":job["request_hash"]})[0],409)
        self.assertEqual(self.action(job,"approve",{"confirmed":True,"request_hash":"stale"})[0],409)
        self.assertEqual(self.action(job,"approve",{"confirmed":True,"request_hash":job["request_hash"]})[0],200)
        for action in ("submit","poll","poll","download"):
            code,result,_=self.action(job,action)
            self.assertEqual(code,200,result)
        self.assertEqual((result["media_kind"],result["media_content_type"]),("audio","audio/wav"))
        url=result["preview_url"]
        self.assertEqual(self.req("GET",url,session=False)[0],401)
        from ai_studio.auth import COOKIE,get_key
        headers={"Cookie":f"{COOKIE}={get_key(self.cfg)}"}
        def get(extra):
            con=http.client.HTTPConnection("127.0.0.1",self.port,timeout=10)
            try:
                con.request("GET",url,headers={**headers,**extra})
                reply=con.getresponse()
                return reply.status,dict(reply.getheaders()),reply.read()
            finally:
                con.close()
        code,h,data=get({})
        self.assertEqual(code,200)
        self.assertEqual(h["Content-Type"],"audio/wav")
        self.assertEqual(h["X-Content-Type-Options"],"nosniff")
        self.assertEqual(inspect_wav(data,2)["duration_ms"],2000)
        code,h,raw=get({"Range":"bytes=0-43"})
        self.assertEqual((code,raw),(206,data[:44]))
        self.assertEqual(get({"Range":"bytes=9999999-"})[0],416)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM costs")[0],0)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_reservations")[0],0)
        repo=Repository(self.cfg.data_dir/"multimedia"/"jobs.sqlite3")
        m=repo.media_history(job["id"])[-1]
        final=repo.path.with_name(repo.path.name+".media")/m["token"]/"result.wav"
        final.write_bytes(b"tamper")
        self.assertEqual(self.req("GET",url)[0],409)

    def test_rejects_live_cloning_transcription_and_external_sources(self):
        for changes in ({"model":"eleven_multilingual_v2"},{"live":True},{"api_key":"not-a-real-key"},
                        {"reference_id":"https://localhost/audio.wav"},{"reference_id":"../voice.wav"},
                        {"reference_id":"real-voice"},{"mode":"speech_to_text"},{"mode":"voice_cloning"},
                        {"duration":True}):
            self.assertIn(self.post_job("invalid",**changes)[0],(400,403))
        self.assertEqual(self.req("POST","/api/creative/jobs",{**self.body,"request_key":"csrf"})[0],403)
        self.assertEqual(self.req("GET","/api/creative",session=False)[0],401)
        self.assertEqual(self.post("/api/creative/settings",{"preferred_provider":"elevenlabs","live_enabled":True})[0],400)
