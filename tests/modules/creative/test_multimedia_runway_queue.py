from contextlib import closing
from dataclasses import replace
from pathlib import Path
import sqlite3
import hashlib
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from ai_studio.multimedia.contracts import Conflict, PaidDisabled, Request
from ai_studio.multimedia.repository import Repository
from ai_studio.multimedia.runway import DownloadReply, FixtureTransport, Reply, RunwayAdapter
from ai_studio.multimedia.runway_service import RunwaySimulationService
from ai_studio.multimedia.service import Service

ID = "17f20503-6c24-4c16-946b-35dbbce2af2f"
TASK = "/v1/tasks/"+ID
URL = "https://dnznrvs05pmza.cloudfront.net/output.mp4?fixture=secret-not-real"


def status(value,**fields):
    return Reply(200,{"id":ID,"status":value,**fields})


class RunwayQueueTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)/"jobs.sqlite"
        self.repo = Repository(self.path)
        self.now = 100000
        clock = patch("ai_studio.multimedia.repository._now",side_effect=lambda:self.now)
        clock.start()
        self.addCleanup(clock.stop)
        self.request = Request("runway","gen4.5","text_to_video","Fixture",5,"16:9")

    def service(self,replies=None,reopen=False,downloads=None):
        transport = FixtureTransport(replies,downloads)
        repo = Repository(self.path) if reopen else self.repo
        return RunwaySimulationService(repo,RunwayAdapter(transport,clock=lambda:self.now/1000)),transport

    def ready(self,service,key="job"):
        row = service.create(key,self.request)
        self.repo.request_approval(row["id"])
        return self.repo.approve_demo(row["id"],row["request_hash"],"approval-"+key)

    def test_explicit_simulation_and_quote_separation(self):
        s,t = self.service()
        row = s.create("job",self.request)
        self.assertEqual(row["upper_microusd"],0)
        self.assertEqual(self.repo.runway_simulation(row["id"])["estimated_microusd"],600000)
        self.assertEqual(s.create("job",self.request)["id"],row["id"])
        with self.assertRaises(Conflict):
            s.create("job",replace(self.request,prompt="Changed"))
        with self.assertRaises(PaidDisabled):
            Service(self.repo).create("real",self.request)
        self.assertIsNone(s.submit_next())
        self.repo.request_approval(row["id"])
        self.repo.approve_demo(row["id"],row["request_hash"],"approval")
        self.assertIsNone(Service(self.repo).submit_next())
        self.assertEqual(t.calls,[])

    def test_restart_poll_and_persistent_cooldown(self):
        s,t=self.service({("POST","/v1/text_to_video"):[Reply(200,{"id":ID})],
                          ("GET",TASK):[status("RUNNING",progress=.4)]})
        row=self.ready(s)
        self.assertEqual(s.submit_next()["remote_id"],ID)
        self.assertEqual(s.poll(row["id"])["state"],"running")
        self.assertEqual(self.repo.runway_simulation(row["id"])["progress"],.4)
        restarted,t2=self.service({("GET",TASK):[status("SUCCEEDED",output=[URL])]},reopen=True)
        with self.assertRaisesRegex(Conflict,"poll_too_soon"):
            restarted.poll(row["id"])
        self.assertEqual(t2.calls,[])
        self.now+=5000
        self.assertEqual(restarted.poll(row["id"])["state"],"succeeded")
        self.assertIsNone(restarted.submit_next())
        self.assertEqual([x[0] for x in t2.calls],["GET"])
        self.assertNotIn(URL,repr(self.repo.get(row["id"])))

    def test_uncertain_submission_blocks_both_workers(self):
        s,t=self.service({("POST","/v1/text_to_video"):[OSError("lost")]})
        row=self.ready(s)
        self.assertEqual(s.submit_next()["state"],"uncertain")
        restarted,t2=self.service(reopen=True)
        self.ready(restarted,"next")
        self.assertIsNone(restarted.submit_next())
        self.assertIsNone(Service(self.repo).submit_next())
        self.assertEqual(t2.calls,[])
        self.repo.resolve_demo_uncertain(row["id"],confirmed=True)
        self.assertEqual(self.repo.get(row["id"])["state"],"failed")

    def test_cancel_persisted_before_delete_and_no_replay(self):
        s,t=self.service({("POST","/v1/text_to_video"):[Reply(200,{"id":ID})]})
        row=self.ready(s)
        s.submit_next()
        restarted,t2=self.service({("GET",TASK):[status("RUNNING")],("DELETE",TASK):[Reply(204)]},reopen=True)
        self.assertEqual(restarted.cancel(row["id"])["state"],"uncertain")
        sim=self.repo.runway_simulation(row["id"])
        self.assertEqual((sim["cancel_started"],sim["cancel_acknowledged"]),(1,1))
        again,t3=self.service(reopen=True)
        with self.assertRaises(Conflict):
            again.cancel(row["id"])
        self.assertEqual(t3.calls,[])

    def test_crash_during_cancel_stays_uncertain(self):
        s,_=self.service({("POST","/v1/text_to_video"):[Reply(200,{"id":ID})]})
        row=self.ready(s)
        s.submit_next()
        with self.repo.operation_lock():
            self.repo.begin_runway_cancel(row["id"])
        restarted,t=self.service(reopen=True)
        with self.assertRaises(Conflict):
            restarted.cancel(row["id"])
        self.assertEqual(t.calls,[])
        self.assertEqual(self.repo.get(row["id"])["state"],"uncertain")
        self.assertIsNone(self.repo.runway_simulation(row["id"])["cancel_acknowledged"])

    def test_download_retry_only_get_no_new_generation(self):
        s,_=self.service({("POST","/v1/text_to_video"):[Reply(200,{"id":ID})],
                          ("GET",TASK):[status("SUCCEEDED",output=[URL])]})
        row=self.ready(s)
        s.submit_next()
        s.poll(row["id"])
        self.now+=5000
        restarted,t=self.service({("GET",TASK):[status("SUCCEEDED",output=[URL])]},reopen=True)
        self.assertEqual(restarted.download(row["id"])["state"],"failed")
        self.now+=5000
        again,t2=self.service({("GET",TASK):[status("SUCCEEDED",output=[URL])]},reopen=True)
        self.assertEqual(again.download(row["id"])["state"],"failed")
        self.assertEqual([x[0] for x in t.calls],["GET","DOWNLOAD"])
        self.assertEqual([x[0] for x in t2.calls],["GET","DOWNLOAD"])
        self.assertEqual(self.repo.get(row["id"])["state"],"succeeded")
        self.assertEqual(len(self.repo.media_history(row["id"])),2)

    def test_verified_download_persists_and_never_redownloads(self):
        self.request=replace(self.request,duration=2)
        s,_=self.service({("POST","/v1/text_to_video"):[Reply(200,{"id":ID})],
                          ("GET",TASK):[status("SUCCEEDED",output=[URL])]})
        row=self.ready(s)
        s.submit_next()
        s.poll(row["id"])
        source=Path(self.temp.name)/"fixture.mp4"
        subprocess.run([shutil.which("ffmpeg") or "ffmpeg","-nostdin","-v","error",
            "-f","lavfi","-i","color=c=blue:s=1280x720:r=12","-t","2","-an",
            "-c:v","libx264","-threads","1","-pix_fmt","yuv420p",str(source)],
            check=True,timeout=30,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        data=source.read_bytes()
        ip="93.184.216.34"
        reply=DownloadReply(200,(ip,),ip,"video/mp4",len(data),
                            tuple(data[i:i+65536] for i in range(0,len(data),65536)))
        self.now+=5000
        restarted,t=self.service({("GET",TASK):[status("SUCCEEDED",output=[URL])]},
                                 reopen=True,downloads={URL:reply})
        result=restarted.download(row["id"])
        self.assertEqual(result["state"],"verified",result)
        self.assertEqual(result["sha256"],hashlib.sha256(data).hexdigest())
        self.assertEqual((result["width"],result["height"],result["duration_ms"]),(1280,720,2000))
        again,t2=self.service(reopen=True)
        self.assertEqual(again.download(row["id"]),result)
        self.assertEqual(t2.calls,[])
        self.assertEqual([x[0] for x in t.calls],["GET","DOWNLOAD"])
        self.assertEqual(len(self.repo.media_history(row["id"])),1)

    def test_resolution_refused_during_active_cancellation(self):
        s,_=self.service({("POST","/v1/text_to_video"):[Reply(200,{"id":ID})]})
        row=self.ready(s)
        s.submit_next()
        with self.repo.operation_lock():
            self.repo.begin_runway_cancel(row["id"])
            with self.assertRaisesRegex(Conflict,"operation_busy"):
                Repository(self.path).resolve_demo_uncertain(row["id"],confirmed=True)
        self.assertEqual(self.repo.get(row["id"])["state"],"uncertain")

    def test_v2_migration_preserves_demo_job(self):
        demo=Service(self.repo).create("demo",Request("demo","demo-video","text_to_video","Fixture",2,"16:9"))
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute("DROP TABLE runway_simulations")
            db.execute("PRAGMA user_version=2")
        reopened=Repository(self.path)
        self.assertEqual(reopened.get(demo["id"])["state"],"draft")
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0],3)


if __name__ == "__main__":
    unittest.main()
