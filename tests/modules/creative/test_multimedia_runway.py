from dataclasses import replace
from pathlib import Path
import hashlib
import shutil
import subprocess
import tempfile
import unittest

from ai_studio.multimedia.contracts import Conflict, InvalidRequest, PaidDisabled, Request, State, UncertainSubmission
from ai_studio.multimedia.repository import Repository
from ai_studio.multimedia.service import Service
from ai_studio.multimedia.runway import (DownloadReply, FixtureTransport, Reply, RunwayAdapter,
                                         build_request, estimate_runway)
from ai_studio.multimedia.runway_download import validate_url, public_ip

ID = "17f20503-6c24-4c16-946b-35dbbce2af2f"
TASK = "/v1/tasks/"+ID
URL = "https://dnznrvs05pmza.cloudfront.net/output.mp4?fixture=example"
IP = "93.184.216.34"


def status(value,**kwargs):
    return Reply(200,{"id":ID,"status":value,**kwargs})


class RunwayTests(unittest.TestCase):
    def setUp(self):
        self.request = Request("runway","gen4.5","text_to_video","Fictional scene",2,"16:9")
        self.now = 0

    def adapter(self,replies=None,downloads=None):
        t = FixtureTransport(replies,downloads)
        return RunwayAdapter(t,clock=lambda:self.now),t

    def test_paid_disabled(self):
        with self.assertRaises(PaidDisabled):
            RunwayAdapter()
        with self.assertRaises(PaidDisabled):
            RunwayAdapter(object())
        with tempfile.TemporaryDirectory() as d:
            service = Service(Repository(Path(d)/"jobs.sqlite"))
            with self.assertRaises(PaidDisabled):
                service.create("key",self.request)

    def test_catalog_prices_and_payloads(self):
        self.assertEqual(estimate_runway(self.request).microusd,240000)
        self.assertEqual(estimate_runway(self.request).credits,24)
        path,body = build_request(self.request)
        self.assertEqual(path,"/v1/text_to_video")
        self.assertEqual(body,{"model":"gen4.5","promptText":"Fictional scene","duration":2,"ratio":"1280:720"})
        req = replace(self.request,model="gen4_turbo",mode="image_to_video",duration=5,ratio="1:1",reference_id="fixture-image")
        self.assertEqual(estimate_runway(req).microusd,250000)
        self.assertEqual(build_request(req)[0],"/v1/image_to_video")
        self.assertEqual(build_request(req)[1]["promptImage"],"https://fixture.invalid/reference.png")

    def test_invalid_parameters(self):
        for req in (replace(self.request,duration=True),replace(self.request,duration=11),
                    replace(self.request,ratio="1:1"),replace(self.request,model="gen4_turbo"),
                    replace(self.request,prompt="😀"*501),replace(self.request,prompt="\ud800"),
                    replace(self.request,mode="image_to_video",reference_id="https://127.0.0.1/x"),
                    replace(self.request,reference_id="fixture-image")):
            with self.subTest(req=repr(req)),self.assertRaises(InvalidRequest):
                build_request(req)

    def test_connection_read_only(self):
        a,t = self.adapter({("GET","/v1/organization"):[Reply(200,{"creditBalance":123})]})
        self.assertTrue(a.check_connection())
        self.assertEqual(t.calls,[("GET","/v1/organization",None)])
        self.assertEqual(t.headers,[{"X-Runway-Version":"2024-11-06",
                                    "Content-Type":"application/json",
                                    "Authorization":"Bearer fixture-only"}])

    def test_submit_poll_and_rate(self):
        a,t = self.adapter({("POST","/v1/text_to_video"):[Reply(200,{"id":ID})],
                            ("GET",TASK):[status("THROTTLED"),status("RUNNING",progress=.4),
                                          status("SUCCEEDED",output=[URL])]})
        self.assertEqual(a.submit("job",self.request),ID)
        self.assertEqual(a.poll(ID).state,State.ACCEPTED)
        with self.assertRaisesRegex(Conflict,"poll_too_soon"):
            a.poll(ID)
        self.now=5
        self.assertEqual(a.poll(ID).progress,.4)
        self.now=10
        result=a.poll(ID)
        self.assertEqual(result.state,State.SUCCEEDED)
        self.assertIsNone(result.actual_microusd)
        self.assertNotIn(URL,repr(result))

    def test_no_post_retry(self):
        for reply in (OSError("secret"),Reply(503),Reply(200,{"id":"bad"}),Reply(429)):
            a,t = self.adapter({("POST","/v1/text_to_video"):[reply]})
            with self.assertRaisesRegex(UncertainSubmission,"submission_unconfirmed"):
                a.submit("job",self.request)
            self.assertEqual(len(t.calls),1)

    def test_explicit_duplicate_submission_never_replays(self):
        a,t = self.adapter({("POST","/v1/text_to_video"):[Reply(200,{"id":ID})]})
        self.assertEqual(a.submit("job",self.request),ID)
        self.assertEqual(a.submit("job",self.request),ID)
        self.assertEqual(len(t.calls),1)
        with self.assertRaises(Conflict):
            a.submit("job",replace(self.request,prompt="Changed"))
        a,t = self.adapter({("POST","/v1/text_to_video"):[OSError("lost")]})
        for _ in range(2):
            with self.assertRaises(UncertainSubmission):
                a.submit("job",self.request)
        self.assertEqual(len(t.calls),1)

    def test_poll_retry_and_invalid_id(self):
        a,t = self.adapter({("GET",TASK):[Reply(429),status("RUNNING",progress=True)]})
        with self.assertRaisesRegex(Conflict,"poll_unavailable"):
            a.poll(ID)
        with self.assertRaises(Conflict):
            a.poll(ID)
        self.now=5
        self.assertIsNone(a.poll(ID).progress)
        with self.assertRaises(InvalidRequest):
            a.poll("../organization")

    def test_cancel_does_not_infer_refund_or_repeat(self):
        a,t = self.adapter({("GET",TASK):[status("PENDING"),status("RUNNING")],
                            ("DELETE",TASK):[Reply(204)]})
        a.poll(ID)
        self.now=5
        result=a.cancel(ID)
        self.assertTrue(result.acknowledged)
        self.assertEqual(result.state,State.UNCERTAIN)
        self.assertIsNone(result.actual_microusd)
        with self.assertRaises(Conflict):
            a.cancel(ID)
        self.assertEqual([x[0] for x in t.calls].count("DELETE"),1)

    def test_cancel_terminal_race_refuses_delete(self):
        a,t = self.adapter({("GET",TASK):[status("PENDING"),status("SUCCEEDED",output=[URL])]})
        a.poll(ID)
        self.now=5
        self.assertFalse(a.cancel(ID).acknowledged)
        self.assertNotIn("DELETE",[x[0] for x in t.calls])

    def test_unknown_and_malicious_outputs(self):
        for value in (status("UNKNOWN"),status("SUCCEEDED",output=["http://localhost/a.mp4"]),
                      Reply(200,{"id":"different","status":"SUCCEEDED","output":[URL]})):
            a,_ = self.adapter({("GET",TASK):[value]})
            self.assertEqual(a.poll(ID).state,State.UNCERTAIN)

    def test_url_and_ip_policy(self):
        self.assertEqual(validate_url(URL),"dnznrvs05pmza.cloudfront.net")
        for u in ("http://dnznrvs05pmza.cloudfront.net/a.mp4",
                  "https://dnznrvs05pmza.cloudfront.net.evil.test/a.mp4",
                  "https://evil@dnznrvs05pmza.cloudfront.net/a.mp4",
                  "https://dnznrvs05pmza.cloudfront.net:444/a.mp4",
                  "https://127.0.0.1/a.mp4",URL+"#secret",
                  URL+"\n"):
            with self.subTest(url=u),self.assertRaises(InvalidRequest):
                validate_url(u)
        for ip in ("127.0.0.1","169.254.169.254","10.0.0.1","::1","::ffff:8.8.8.8","224.0.0.1"):
            self.assertFalse(public_ip(ip))
        self.assertTrue(public_ip(IP))

    def test_download_rejects_redirect_dns_mime_size_and_invalid_file(self):
        good=DownloadReply(200,(IP,),IP,"video/mp4",4,(b"junk",))
        with tempfile.TemporaryDirectory() as d:
            for reply in (replace(good,status=302),replace(good,addresses=(IP,"127.0.0.1")),
                          replace(good,peer="8.8.8.8"),replace(good,content_type="text/html"),
                          replace(good,content_length=99999999),replace(good,content_length=5),good):
                a,_=self.adapter({("GET",TASK):[status("SUCCEEDED",output=[URL])]}, {URL:reply})
                a.poll(ID)
                with self.assertRaises((InvalidRequest,Conflict)):
                    a.download(ID,self.request,Path(d)/"media")
            self.assertEqual(list((Path(d)/"media").glob("*/result.mp4")),[])

    def test_real_fixture_mp4_download(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            source=root/"source.mp4"
            subprocess.run([shutil.which("ffmpeg") or "ffmpeg","-nostdin","-v","error",
                "-f","lavfi","-i","color=c=blue:s=1280x720:r=12","-t","2","-an",
                "-c:v","libx264","-threads","1","-pix_fmt","yuv420p",str(source)],
                check=True,timeout=30,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            data=source.read_bytes()
            r=DownloadReply(200,(IP,),IP,"video/mp4",len(data),
                            tuple(data[i:i+65536] for i in range(0,len(data),65536)))
            a,t=self.adapter({("GET",TASK):[status("SUCCEEDED",output=[URL])]}, {URL:r})
            a.poll(ID)
            result=a.download(ID,self.request,root/"media")
            self.assertEqual(result["sha256"],hashlib.sha256(data).hexdigest())
            self.assertEqual((result["width"],result["height"],result["duration_ms"]),(1280,720,2000))
            self.assertEqual((root/"media"/result["token"]/"result.mp4").read_bytes(),data)
            self.assertNotIn(URL,repr(result))
            self.assertEqual(t.calls[-1],("DOWNLOAD","fixture",None))


if __name__ == "__main__":
    unittest.main()
