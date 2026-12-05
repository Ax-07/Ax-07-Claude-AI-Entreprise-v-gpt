"""Scheduler rehearsal only: isolated data, fictitious events and real process races."""
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from ai_studio.automation.engine import Engine
from ai_studio.automation.scheduler import Scheduler, daily_after, validate_definition
from ai_studio.automation.validation import InvalidWorkflow
from ai_studio.automation.workflows import Repository, Conflict
from ai_studio.automation.http_api import storage
from test_automation import document
from test_server import ServerBase

ROOT="/api/automation"
def utc(text):
    return int(datetime.fromisoformat(text).replace(tzinfo=timezone.utc).timestamp())

class SchedulerTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/"automation.db"
        self.repo=Repository(self.path)
        self.s=Scheduler(self.path)
        self.engine=Engine(self.path)
        self.wid=self.repo.create(document(),author="owner")
        self.base=utc("2026-03-28T07:00:00")
        self.time=self.base
        mock=patch("ai_studio.automation.scheduler.clock",side_effect=lambda:self.time)
        mock.start()
        self.addCleanup(mock.stop)

    def create(self,definition=None,key="schedule"):
        if definition is None:
            definition={"kind":"event","topic":"demo"}
        return self.s.create(self.wid,version=1,request_key=key,definition=definition,mode="simulation")

    def arm(self,s):
        return self.s.control(s["id"],action="resume",expected_revision=s["revision"])

    def test_dst_gap_fold_and_calendar(self):
        d={"kind":"daily","timezone":"Europe/Paris","hour":2,"minute":30}
        self.assertEqual(daily_after(d,utc("2026-03-28T23:00:00")),utc("2026-03-30T00:30:00"))
        first=utc("2026-10-25T00:30:00")
        self.assertEqual(daily_after(d,utc("2026-10-24T23:00:00")),first)
        self.assertEqual(daily_after(d,first),utc("2026-10-26T01:30:00"))
        s=self.arm(self.create(d))
        dates=self.s.calendar(s["id"])["items"]
        self.assertEqual(len(dates),7)
        self.assertEqual(dates[0]["due_at"],utc("2026-03-30T00:30:00"))
        self.assertIn("+02:00",dates[0]["local"])

    def test_daily_missed_no_backlog_and_clock_reversal(self):
        d={"kind":"daily","timezone":"UTC","hour":8,"minute":0}
        s=self.arm(self.create(d)); sid=s["id"]
        self.assertEqual(s["next_due"],self.base+3600)
        self.time=self.base+20*86400+3600
        result=self.s.tick(sid)
        self.assertEqual(result["occurrence"]["state"],"missed")
        self.assertIsNone(result["occurrence"]["run_id"])
        self.assertEqual(len(self.s.occurrences(sid)["items"]),1)
        self.assertIsNone(self.s.tick(sid)["occurrence"])
        self.time=result["schedule"]["next_due"]
        r=self.s.tick(sid)
        self.assertEqual(r["occurrence"]["state"],"queued")
        rid=r["occurrence"]["run_id"]
        self.assertEqual(self.engine.get(rid)["state"],"queued")
        self.engine.cancel(rid)
        s=self.s.control(sid,action="pause",expected_revision=r["schedule"]["revision"])
        self.time=self.base
        s=self.arm(s)
        self.assertGreater(s["next_due"],r["occurrence"]["due_at"])

    def test_once_pinned_and_restart(self):
        s=self.arm(self.create({"kind":"once","due_at":self.base+10}))
        d=document();d["name"]="changed"
        self.repo.save(self.wid,d,expected_version=1,author="owner")
        self.time+=10
        result=Scheduler(self.path).tick(s["id"])
        self.assertEqual(result["schedule"]["state"],"disabled")
        rid=result["occurrence"]["run_id"]
        self.assertEqual(self.engine.get(rid)["version"],1)
        self.assertTrue(all(x["state"]=="pending" for x in self.engine.get(rid)["steps"]))
        self.assertIsNone(Scheduler(self.path).tick(s["id"])["occurrence"])
        with self.assertRaises(Conflict):
            self.arm(result["schedule"])

    def test_pause_resume_disable_and_event_dedup(self):
        s=self.create();sid=s["id"]
        inactive=self.s.event(sid,topic="demo",event_id="old")
        self.assertEqual(inactive["state"],"inactive")
        s=self.arm(s)
        self.assertEqual(self.s.event(sid,topic="demo",event_id="old"),inactive)
        a=self.s.event(sid,topic="demo",event_id="new")
        self.assertEqual(a["state"],"queued")
        self.assertEqual(Scheduler(self.path).event(sid,topic="demo",event_id="new"),a)
        b=self.s.event(sid,topic="demo",event_id="busy")
        self.assertEqual(b["state"],"busy")
        self.engine.cancel(a["run_id"])
        self.assertEqual(self.s.event(sid,topic="demo",event_id="busy"),b)
        with self.assertRaises(Conflict):
            self.s.control(sid,action="pause",expected_revision=1)
        s=self.s.control(sid,action="pause",expected_revision=s["revision"])
        s=self.arm(s)
        s=self.s.control(sid,action="disable",expected_revision=s["revision"])
        self.assertEqual(self.s.event(sid,topic="demo",event_id="later")["state"],"inactive")
        with self.assertRaises(Conflict):
            self.arm(s)
        with self.assertRaises(Conflict):
            self.s.event(sid,topic="wrong",event_id="new")

    def test_strict_definitions_and_reserved_namespace(self):
        for d in ({"kind":"shell"},{"kind":"event","topic":"x","command":"bad"},
                  {"kind":"daily","timezone":"../etc","hour":1,"minute":2},
                  {"kind":"daily","timezone":"UTC","hour":True,"minute":2},
                  {"kind":"once","due_at":1.0}):
            with self.subTest(d=d),self.assertRaises(InvalidWorkflow):
                validate_definition(d)
        with self.assertRaises(PermissionError):
            self.s.create(self.wid,version=1,request_key="real",definition={"kind":"event","topic":"demo"})
        with self.assertRaises(InvalidWorkflow):
            self.engine.start(self.wid,version=1,request_key="sched_fake",mode="simulation")
        a=self.create()
        self.assertEqual(self.create(),a)
        with self.assertRaises(Conflict):
            self.create({"kind":"event","topic":"different"})

    def test_threads_acquire_one_due(self):
        s=self.arm(self.create({"kind":"once","due_at":self.base+10}));self.time+=10
        with ThreadPoolExecutor(max_workers=8) as pool:
            result=list(pool.map(lambda _:Scheduler(self.path).tick(s["id"]),range(8)))
        self.assertEqual(sum(r["occurrence"] is not None for r in result),1)
        self.assertEqual(len(self.s.occurrences(s["id"])["items"]),1)

    def test_process_due_race(self):
        s=self.arm(self.create({"kind":"once","due_at":self.base+10}))
        script="""
import sys
from unittest.mock import patch
from ai_studio.automation.scheduler import Scheduler
with patch('ai_studio.automation.scheduler.clock',return_value=int(sys.argv[3])):
    r=Scheduler(sys.argv[1]).tick(sys.argv[2])
    print(r['occurrence']['state'] if r['occurrence'] else 'none',flush=True)
"""
        ps=[]
        try:
            for _ in range(4):
                ps.append(subprocess.Popen([sys.executable,"-c",script,str(self.path),s["id"],str(self.base+10)],
                    stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True))
            result=[]
            for p in ps:
                out,err=p.communicate(timeout=30)
                self.assertEqual(p.returncode,0,err)
                result.append(out.strip())
            self.assertEqual(sorted(result),["none","none","none","queued"])
            self.assertEqual(len(self.s.occurrences(s["id"])["items"]),1)
        finally:
            for p in ps:
                if p.poll() is None:
                    p.kill()
                    p.communicate()

    def test_process_event_race(self):
        s=self.arm(self.create())
        script="""
import sys
from ai_studio.automation.scheduler import Scheduler
r=Scheduler(sys.argv[1]).event(sys.argv[2],topic='demo',event_id='race')
print(r['run_id'],flush=True)
"""
        ps=[]
        try:
            for _ in range(4):
                ps.append(subprocess.Popen([sys.executable,"-c",script,str(self.path),s["id"]],
                    stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True))
            result=[]
            for p in ps:
                out,err=p.communicate(timeout=30)
                self.assertEqual(p.returncode,0,err)
                result.append(out.strip())
            self.assertEqual(len(set(result)),1)
            self.assertEqual(len(self.s.occurrences(s["id"])["items"]),1)
            self.assertEqual(self.engine.get(result[0])["state"],"queued")
        finally:
            for p in ps:
                if p.poll() is None:
                    p.kill()
                    p.communicate()

    def test_abrupt_exit_before_and_after_atomic_commit(self):
        s=self.arm(self.create());sid=s["id"]
        script="""
import sys,time
from pathlib import Path
from unittest.mock import patch
from ai_studio.automation.scheduler import Scheduler
s=Scheduler(sys.argv[1])
marker=Path(sys.argv[3])
if sys.argv[4]=='before':
    original=s._occurrence
    def crash(*args,**kwargs):
        result=original(*args,**kwargs)
        marker.write_text('written',encoding='utf-8')
        time.sleep(120)
        return result
    with patch.object(s,'_occurrence',side_effect=crash):
        s.event(sys.argv[2],topic='demo',event_id='crash')
else:
    s.event(sys.argv[2],topic='demo',event_id='crash')
    marker.write_text('committed',encoding='utf-8')
    time.sleep(120)
"""
        for stage in ("before","after"):
            marker=self.path.with_name(stage+".marker")
            p=subprocess.Popen([sys.executable,"-c",script,str(self.path),sid,str(marker),stage],
                stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
            try:
                deadline=time.monotonic()+15
                while not marker.exists() and p.poll() is None and time.monotonic()<deadline:
                    time.sleep(.02)
                self.assertTrue(marker.exists(),"child did not reach transaction boundary")
            finally:
                if p.poll() is None:
                    p.kill()
                p.communicate(timeout=15)
            self.assertNotEqual(p.returncode,0)
            rows=Scheduler(self.path).occurrences(sid)["items"]
            self.assertEqual(len(rows),0 if stage=="before" else 1)
            with closing(sqlite3.connect(self.path)) as db:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM automation_runs").fetchone()[0],
                                 0 if stage=="before" else 1)
        replay=Scheduler(self.path).event(sid,topic="demo",event_id="crash")
        self.assertEqual(replay,rows[0])
        self.assertEqual(self.engine.get(replay["run_id"])["state"],"queued")

    def test_migration_v5_and_immutable_history(self):
        rid=self.engine.start(self.wid,version=1,request_key="old",mode="simulation")
        self.engine.run_until_blocked(rid)
        before=self.engine.get(rid)
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute("DROP TABLE automation_connector_receipts")
            db.execute("DROP TABLE automation_template_instances")
            db.execute("DROP TABLE automation_template_versions")
            db.execute("DROP TABLE automation_design_decisions")
            db.execute("DROP TABLE automation_design_proposals")
            db.execute("DROP TABLE automation_business_exchanges")
            db.execute("DROP TABLE automation_directory_reviews")
            db.execute("DROP TABLE automation_directory_versions")
            db.execute("DROP TABLE automation_schedule_occurrences")
            db.execute("DROP TABLE automation_schedules")
            db.execute("PRAGMA user_version=5")
        self.s=Scheduler(self.path)
        self.assertEqual(self.engine.get(rid),before)
        s=self.arm(self.create())
        self.s.event(s["id"],topic="demo",event_id="one")
        with closing(sqlite3.connect(self.path)) as db,db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0],10)
            db.execute("PRAGMA recursive_triggers=OFF")
            for sql in ("UPDATE automation_schedules SET digest='changed'",
                        "DELETE FROM automation_schedules",
                        "INSERT OR REPLACE INTO automation_schedules SELECT * FROM automation_schedules",
                        "UPDATE automation_schedule_occurrences SET state='busy'",
                        "DELETE FROM automation_schedule_occurrences",
                        "INSERT OR REPLACE INTO automation_schedule_occurrences SELECT * FROM automation_schedule_occurrences"):
                with self.subTest(sql=sql),self.assertRaises(sqlite3.IntegrityError):
                    db.execute(sql)

class SchedulerHttpTest(ServerBase):
    def post_auto(self,path,body,headers=None,session=True):
        h={"X-AI-Studio":"1","Origin":f"http://127.0.0.1:{self.port}"}
        h.update(headers or {})
        return self.req("POST",ROOT+path,body,h,session=session)

    def test_owner_only_scheduler_api_and_no_real_mode(self):
        st,w,_=self.post_auto("/workflows",{"document":document()})
        self.assertEqual(st,200,w)
        body={"workflow_id":w["workflow_id"],"version":1,"request_key":"schedule",
              "definition":{"kind":"event","topic":"demo"},"mode":"simulation"}
        self.assertEqual(self.req("GET",ROOT+"/schedules",session=False)[0],401)
        self.assertEqual(self.req("GET",ROOT+"/schedules",headers={"Sec-Fetch-Site":"cross-site"})[0],403)
        self.assertEqual(self.post_auto("/schedules",body,session=False)[0],401)
        self.assertEqual(self.post_auto("/schedules",body,{"Origin":"http://evil.example"})[0],403)
        self.assertEqual(self.post_auto("/schedules",dict(body,mode="real"))[0],403)
        self.assertEqual(self.post_auto("/schedules",dict(body,enabled=True))[0],400)
        st,s,_=self.post_auto("/schedules",body)
        self.assertEqual(st,200,s)
        self.assertEqual(s["state"],"paused")
        path="/schedules/"+s["id"]
        self.assertEqual(self.post_auto(path+"/resume",{"expected_revision":1},{"X-AI-Studio":"0"})[0],403)
        self.assertEqual(self.post_auto(path+"/resume",{"expected_revision":1})[1]["state"],"ready")
        self.assertEqual(self.post_auto(path+"/pause",{"expected_revision":1})[0],409)
        self.assertEqual(self.post_auto(path+"/event",{"topic":"demo","event_id":"e","payload":{}})[0],400)
        b={"topic":"demo","event_id":"e"}
        def event(_):
            return self.post_auto(path+"/event",b)
        with ThreadPoolExecutor(max_workers=4) as pool:
            results=list(pool.map(event,range(4)))
        self.assertEqual([x[0] for x in results],[200]*4)
        ids={x[1]["run_id"] for x in results}
        self.assertEqual(len(ids),1)
        rid=ids.pop()
        self.assertEqual(self.req("GET",ROOT+"/runs/"+rid)[1]["state"],"queued")
        self.assertEqual(len(self.req("GET",ROOT+path+"/occurrences")[1]["items"]),1)
        self.assertEqual(self.req("GET",ROOT+path+"/calendar")[1]["items"],[])
        self.assertEqual(self.req("GET",ROOT+"/schedules?offset=-1")[0],400)
        self.assertEqual(self.post_auto(path+"/activate",{})[0],404)
        self.assertEqual(self.post_auto(path+"/tick",{"now":123})[0],400)
        self.assertEqual(self.req("GET",ROOT+path+"/occurrences",session=False)[0],401)
        self.assertEqual(self.post_auto(path+"/disable",{"expected_revision":2})[1]["state"],"disabled")
        self.assertEqual(self.post_auto(path+"/resume",{"expected_revision":3})[0],409)
