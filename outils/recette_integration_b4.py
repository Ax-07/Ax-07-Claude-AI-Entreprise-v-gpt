"""B4 : lecture par plages vérifiées et refus, sur les véritables fixtures."""
import hashlib
import http.client
import json
import unittest

from .recette_integration_b import NativeB
from .recette_integration_b3 import NativeB3,preview_body
from test_server import ServerBase
from ai_studio import auth
from ai_studio.studio.repository import Store
from ai_studio.studio.mission import bind_owner
from ai_studio.studio.creative_draft import save_creative_draft
from ai_studio.studio.creative_preview import preview_creative_range,MAX_RANGE,RangeRefused
from ai_studio.studio.models import StudioError
from ai_studio.studio.render.jobs import Queue
from ai_studio.multimedia.repository import Repository
from ai_studio.multimedia.service import Service
from ai_studio.multimedia.catalog import AUDIO_FORMAT
from ai_studio.multimedia.contracts import Request,Conflict
from ai_studio.multimedia.source_authorization import revoke_source
from .recette_integration_b2 import draft_body

LONG_WAV=Request("elevenlabs","fixture-tts","text_to_speech","Fixture",10,AUDIO_FORMAT,"fixture-voice-a")


class NativeB4(NativeB3):
    def slice(self,body,range_value):
        return preview_creative_range(self.cfg,self.store,self.db,self.repo,
                session=self.session,range_value=range_value,**body)

    def test_b4_whole_source_verified_for_each_range(self):
        ref=self.done("b4-range",LONG_WAV)
        self.consent(ref)
        asset=self.transfer(ref)["asset"]
        project=self.audio_draft(asset)
        body=preview_body(project,asset)
        original=self.source_file(ref,"wav").read_bytes()
        self.assertGreater(len(original),MAX_RANGE)
        result=bytearray()
        for start in range(0,len(original),MAX_RANGE):
            end=min(start+MAX_RANGE,len(original))-1
            with self.slice(body,f"bytes={start}-{end}") as (data,mime,bounds):
                self.assertEqual(bounds,(start,end,len(original)))
                self.assertEqual(mime,"audio/wav")
                self.assertEqual(data,original[start:end+1])
                result.extend(data)
        self.assertEqual(hashlib.sha256(result).hexdigest(),ref["sha256"])
        self.assertEqual(self.store.get(self.pid),project)
        with self.assertRaises(StudioError):
            Queue(self.store).enqueue(self.pid,project["revision"],"draft")

    def test_b4_range_refusals_and_tampering_outside_range(self):
        ref=self.done("b4-refuse",LONG_WAV)
        self.consent(ref)
        asset=self.transfer(ref)["asset"]
        project=self.audio_draft(asset)
        body=preview_body(project,asset)
        for value in (None,"bytes=0-","bytes=-3","bytes=0-1,4-5",
                      f"bytes=0-{MAX_RANGE}",f"bytes={ref['size_bytes']}-{ref['size_bytes']}"):
            with self.assertRaises(RangeRefused):
                with self.slice(body,value):
                    self.fail("invalid range served")
        path=self.store.blobs/(ref["sha256"]+".wav")
        original=path.read_bytes()
        path.write_bytes(original[:-1]+bytes([original[-1]^1]))
        with self.assertRaises(StudioError):
            with self.slice(body,"bytes=0-15"):
                self.fail("corruption outside range accepted")
        path.write_bytes(original)
        revoke_source(self.cfg,self.db,ref,expected_version=1,session=self.session,confirmed=True)
        with self.assertRaises((Conflict,StudioError)):
            with self.slice(body,"bytes=0-15"):
                self.fail("revoked range served")


class OwnerB4(ServerBase):
    def test_b4_http_range(self):
        self.store=Store(self.cfg)
        self.project=self.store.create("B4 fixture")
        self.pid=self.project["id"]
        self.objective=self.db.add_objective("B4 fixture")
        bind_owner(self.cfg,self.store,self.db,self.pid,self.objective,confirmed=True)
        self.repo=Repository(self.cfg.data_dir/"multimedia"/"jobs.sqlite3")
        self.service=Service(self.repo)
        self.session=auth.get_key(self.cfg)
        ref=NativeB.done(self,"b4-http",LONG_WAV)
        NativeB.consent(self,ref)
        asset=NativeB.transfer(self,ref)["asset"]
        draft=draft_body(self.project,asset)
        draft["document"]["tracks"][0]["type"]="audio"
        project=save_creative_draft(self.cfg,self.store,self.db,self.repo,session=self.session,**draft)
        body=preview_body(project,asset)
        source=(self.repo.path.with_name(self.repo.path.name+".media")/ref["token"]/"result.wav").read_bytes()
        def request(range_value,session=True):
            c=http.client.HTTPConnection("127.0.0.1",self.port,timeout=30)
            try:
                headers={"Content-Type":"application/json","X-AI-Studio":"1",
                         "Origin":f"http://127.0.0.1:{self.port}"}
                if session:
                    headers["Cookie"]=f"{auth.COOKIE}={self.session}"
                if range_value is not None:
                    headers["Range"]=range_value
                c.request("POST","/api/studio-creative/preview-range",json.dumps(body),headers=headers)
                r=c.getresponse()
                return r.status,dict((k.lower(),v) for k,v in r.getheaders()),r.read()
            finally:
                c.close()
        self.assertEqual(request("bytes=1-31",False)[0],401)
        self.assertEqual(request(None)[0],416)
        self.assertEqual(request("bytes=0-999999")[0],416)
        status,headers,data=request("bytes=1-31")
        self.assertEqual(status,206)
        self.assertEqual(headers["content-range"],f"bytes 1-31/{len(source)}")
        self.assertEqual(headers["content-length"],"31")
        self.assertEqual(headers["cache-control"],"private, no-store")
        self.assertEqual(data,source[1:32])
        revoke_source(self.cfg,self.db,ref,expected_version=1,session=self.session,confirmed=True)
        self.assertIn(request("bytes=1-31")[0],(400,409))


if __name__=="__main__":
    suite=unittest.TestSuite([NativeB4(n) for n in unittest.defaultTestLoader.getTestCaseNames(NativeB4)
                               if n.startswith("test_b4_")]+[OwnerB4("test_b4_http_range")])
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(0 if result.wasSuccessful() and result.testsRun==3 and not result.skipped else 1)
