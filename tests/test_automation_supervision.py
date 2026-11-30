"""Persistent journals and guarded pure-run control, no effects or real identities."""
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from ai_studio.automation.engine import Engine
from ai_studio.automation.http_api import storage
from ai_studio.automation.supervision import overview, timeline, compare
from ai_studio.automation.supervision_schema import TRIGGERS
from ai_studio.automation.workflows import Repository, Conflict, NotFound
from test_automation import document
from test_server import ServerBase

ROOT="/api/automation"

class JournalTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/"automation.db"
        self.repo=Repository(self.path)
        self.engine=Engine(self.path)
        self.wid=self.repo.create(document(),author="owner")

    def start(self,key="test",**kwargs):
        return self.engine.start(self.wid,version=1,request_key=key,mode="simulation",**kwargs)

    def test_journal_persistent_and_immutable(self):
        rid=self.start()
        self.engine.advance(rid)
        self.engine.pause(rid)
        self.engine.resume(rid)
        self.engine.run_until_blocked(rid)
        result=timeline(Repository(self.path),rid)
        events=result["items"]
        self.assertEqual(events[0]["kind"],"created")
        self.assertEqual([x["state"] for x in events if x["kind"]=="run_state"],
                         ["running","paused","queued","running","succeeded"])
        self.assertEqual([x["node_id"] for x in events if x["kind"]=="step_state"],
                         ["start","research","review"])
        self.assertEqual(Engine(self.path).get(rid)["event_revision"],events[-1]["seq"])
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute("PRAGMA recursive_triggers=OFF")
            for sql in ("UPDATE automation_run_events SET state='fake'",
                        "DELETE FROM automation_run_events",
                        "INSERT OR REPLACE INTO automation_run_events SELECT * FROM automation_run_events"):
                with self.subTest(sql=sql),self.assertRaises(sqlite3.IntegrityError):
                    db.execute(sql)

    def test_rollback_of_step_and_event(self):
        rid=self.start()
        before=timeline(self.repo,rid)
        revision=self.engine.get(rid)["event_revision"]
        with patch.object(self.engine,"_state",side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.engine.advance(rid,expected_event=revision)
        self.assertEqual(timeline(self.repo,rid),before)
        self.assertEqual(self.engine.get(rid)["steps"][0]["state"],"pending")
        self.assertEqual(self.engine.advance(rid,expected_event=revision),"running")
        with self.assertRaises(Conflict):
            self.engine.advance(rid,expected_event=revision)

    def test_legacy_migration_preserves_known_facts(self):
        rid=self.start()
        self.engine.advance(rid)
        self.engine.pause(rid)
        before=self.engine.get(rid)
        # Reconstruct a disposable v4 database with no event history.
        with closing(sqlite3.connect(self.path)) as db,db:
            for trigger in TRIGGERS:
                db.execute("DROP TRIGGER "+trigger)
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
            db.execute("DROP TABLE automation_run_events")
            db.execute("PRAGMA user_version=4")
        e=Engine(self.path)
        result=e.get(rid)
        self.assertEqual(result["steps"],before["steps"])
        self.assertEqual(result["state"],"paused")
        events=timeline(Repository(self.path),rid)["items"]
        self.assertEqual([(x["kind"],x["state"]) for x in events],
                         [("legacy_run","paused"),("legacy_step","succeeded")])
        self.assertEqual(events[1]["at"],before["steps"][0]["finished_at"])
        e.resume(rid,expected_event=result["event_revision"])
        self.assertEqual(e.run_until_blocked(rid),"succeeded")
        self.assertEqual(timeline(self.repo,rid)["items"][-1]["state"],"succeeded")

    def test_process_cas_only_one_command(self):
        rid=self.start()
        rev=self.engine.get(rid)["event_revision"]
        script="""
import sys
from ai_studio.automation.engine import Engine
from ai_studio.automation.workflows import Conflict
try:
    print(Engine(sys.argv[1]).advance(sys.argv[2],expected_event=sys.argv[3]),flush=True)
except Conflict:
    print('conflict',flush=True)
"""
        ps=[]
        try:
            for _ in range(4):
                ps.append(subprocess.Popen([sys.executable,"-c",script,str(self.path),rid,rev],
                    stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True))
            result=[]
            for p in ps:
                out,err=p.communicate(timeout=30)
                self.assertEqual(p.returncode,0,err)
                result.append(out.strip())
            self.assertEqual(result.count("running"),1)
            self.assertEqual(result.count("conflict"),3)
            self.assertEqual([x["state"] for x in self.engine.get(rid)["steps"]],
                             ["succeeded","pending","pending"])
        finally:
            for p in ps:
                if p.poll() is None:
                    p.kill()
                    p.communicate()

    def test_pagination_and_diagnostics(self):
        rid=self.start()
        for _ in range(26):
            self.engine.pause(rid)
            self.engine.resume(rid)
        self.engine.cancel(rid)
        a=timeline(self.repo,rid)
        self.assertEqual(len(a["items"]),50)
        self.assertIsNotNone(a["next_after"])
        b=timeline(self.repo,rid,int(a["next_after"]))
        self.assertIsNone(b["next_after"])
        events=a["items"]+b["items"]
        self.assertEqual(len({x["seq"] for x in events}),len(events))
        self.assertEqual(events[-1]["state"],"cancelled")
        self.assertTrue(any(x["diagnostic"] and x["reason"]=="run_cancelled" for x in events))

    def test_filter_compare_and_exclusion(self):
        a=self.start("a")
        self.engine.run_until_blocked(a)
        b=self.start("b")
        self.engine.run_until_blocked(b)
        self.assertEqual(compare(self.repo,a,b)["changed"],0)
        c=self.start("c")
        self.engine.cancel(c)
        self.assertEqual(compare(self.repo,a,c)["changed"],3)
        hidden=self.start("hidden",fixture_approval=True)
        self.engine.cancel(hidden)
        protected=self.start("protected",mock_scope={"actor":"operator","activity":"a","team":"t","agent":"recherche"})
        for rid in (hidden,protected):
            with self.assertRaises(NotFound):
                timeline(self.repo,rid)
            with self.assertRaises(NotFound):
                compare(self.repo,a,rid)
        self.assertEqual(overview(self.repo)["total"],3)
        self.assertEqual(overview(self.repo,"succeeded",self.wid)["total"],2)
        self.assertEqual(overview(self.repo,"cancelled")["steps"]["cancelled"],3)

    def test_failure_diagnostic_is_sanitized(self):
        rid=self.start()
        with patch("ai_studio.automation.engine.simulate",side_effect=RuntimeError("secret fixture")):
            self.assertEqual(self.engine.advance(rid),"failed")
        events=timeline(self.repo,rid)["items"]
        self.assertNotIn("secret fixture",str(events))
        self.assertTrue(any(x["reason"]=="simulation_error" and x["diagnostic"] for x in events))

class SupervisionHttpTest(ServerBase):
    def post_auto(self,path,body):
        return self.req("POST",ROOT+path,body,
            {"X-AI-Studio":"1","Origin":f"http://127.0.0.1:{self.port}"})

    def create(self):
        st,data,_=self.post_auto("/workflows",{"document":document()})
        self.assertEqual(st,200,data)
        return data["workflow_id"]

    def start(self,wid,key):
        st,data,_=self.post_auto("/workflows/"+wid+"/simulate",{"mode":"simulation","version":1,"request_key":key})
        self.assertEqual(st,200,data)
        return data

    def test_control_cas_http_concurrency(self):
        wid=self.create()
        run=self.start(wid,"run")
        path="/runs/"+run["id"]+"/advance"
        self.assertEqual(self.post_auto(path,{})[0],400)
        self.assertEqual(self.post_auto(path,{"expected_event":True})[0],400)
        def advance(_):
            return self.post_auto(path,{"expected_event":run["event_revision"]})[0]
        with ThreadPoolExecutor(max_workers=4) as pool:
            result=list(pool.map(advance,range(4)))
        self.assertEqual(result.count(200),1)
        self.assertEqual(result.count(409),3)
        current=self.req("GET",ROOT+"/runs/"+run["id"])[1]
        self.assertEqual([x["state"] for x in current["steps"]],["succeeded","pending","pending"])

    def test_supervision_api_security_and_compare(self):
        wid=self.create()
        engine=Engine(storage(self.cfg))
        a=self.start(wid,"first")
        engine.run_until_blocked(a["id"])
        b=self.start(wid,"second")
        engine.cancel(b["id"])
        path=ROOT+"/supervision?state=succeeded&workflow="+wid
        self.assertEqual(self.req("GET",path,session=False)[0],401)
        self.assertEqual(self.req("GET",path,headers={"Sec-Fetch-Site":"cross-site"})[0],403)
        self.assertEqual(self.req("GET",path)[1]["total"],1)
        self.assertEqual(self.req("GET",ROOT+"/supervision?state=unknown")[0],400)
        self.assertEqual(self.req("GET",ROOT+"/supervision?state=queued&state=running")[0],400)
        self.assertEqual(self.req("GET",ROOT+"/supervision?unknown=1")[0],400)
        rp=ROOT+"/runs/"+a["id"]+"/events"
        self.assertEqual(self.req("GET",rp,session=False)[0],401)
        self.assertEqual(self.req("GET",rp+"?after=-1")[0],400)
        self.assertTrue(self.req("GET",rp)[1]["items"])
        cmp=ROOT+"/compare?left="+a["id"]+"&right="+b["id"]
        self.assertEqual(self.req("GET",cmp,session=False)[0],401)
        self.assertEqual(self.req("GET",cmp)[1]["changed"],3)
        hidden=engine.start(wid,version=1,request_key="fixture",mode="simulation",fixture_approval=True)
        self.assertEqual(self.req("GET",ROOT+"/runs/"+hidden)[0],404)
        self.assertEqual(self.req("GET",ROOT+"/runs/"+hidden+"/events")[0],404)
        self.assertEqual(self.req("GET",ROOT+"/compare?left="+a["id"]+"&right="+hidden)[0],404)
        self.assertEqual(self.req("GET",ROOT+"/supervision")[1]["total"],2)
        self.assertEqual(self.req("GET",ROOT+"/workflows/"+wid+"/runs")[1]["items"][0]["id"],b["id"])
