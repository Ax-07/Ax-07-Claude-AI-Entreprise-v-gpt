"""Composed host HTTP + local single-step CLI, exclusively temporary fixtures."""
import http.client
import json
import subprocess
import sqlite3
from contextlib import closing
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from pathlib import Path as _Path
# Le banc P2 historique monte des pins en lecture seule : ne pas l'importer ici.
sys.path.insert(0,str(_Path(__file__).resolve().parents[1]/"tests"))
def automation_document():
    def node(id,kind,config):
        return {"id":id,"type":kind,"type_version":1,"config":config,"position":{"x":0,"y":0}}
    return {"schema_version":1,"name":"Fixture","description":"","autonomy":3,"enabled":False,
            "nodes":[node("start","trigger.manual",{}),
                     node("research","agent.task",{"agent_id":"recherche","instruction":"Fictif"}),
                     node("review","control.approval",{"action":"accept_draft"})],
            "edges":[{"from":"start","output":"event","to":"research","input":"trigger"},
                     {"from":"research","output":"result","to":"review","input":"document"}],
            "budget":{"currency":"USD","max_run_microusd":0,"max_day_microusd":0,"max_month_microusd":0,"max_step_microusd":0},
            "limits":{"max_steps":10,"max_iterations":0,"max_parallel_steps":1,"max_duration_seconds":300,"max_retries":0}}


from ai_studio import auth, server, module_witness
from ai_studio.automation.design import candidate
from ai_studio.automation.workflows import Repository
from ai_studio.automation.engine import Engine
from ai_studio.automation.native_entry import status, step, work
from ai_studio.automation.native_contract import HostMaintenance
from ai_studio.automation.business_exchange import BusinessExchange
from ai_studio.automation.connectors import Connectors
from ai_studio.automation.workflows import NotFound
from ai_studio.process_lock import acquire, MaintenanceBusy
from ai_studio.db import DB
from test_core import Base
from test_server import login_test_cookie
from test_module_authorization import AuthMixin

class ComposedTest(AuthMixin,Base):
    def setUp(self):
        super().setUp()
        self.init_case()
        req=self.propose()
        self.approve(req)
        with self.reserve(req) as reservation:
            reservation.settle(.01)
        self.aid=req["id"]
        self.path=self.cfg.data_dir/"automation.db"
        self.repo=Repository(self.path)
        self.wid=self.repo.create(candidate("research",None),author="owner")
        self.rid=Engine(self.path).start(self.wid,version=1,request_key="composed",mode="simulation")
        self.url="/api/automation/runs/"+self.rid
        self.srv=None
        self.addCleanup(self.stop_server)

    def tearDown(self):
        self.stop_server()
        super().tearDown()

    def start_server(self):
        self.srv=server.serve_in_thread(self.cfg,0)
        self.port=self.srv.server_address[1]
        self.browser_cookie=login_test_cookie(self.cfg,self.port)

    def stop_server(self):
        if self.srv is not None:
            self.srv.shutdown()
            self.srv.server_close()
            self.srv=None

    def request(self,method,path,body=None,*,session=True,origin=True,extra=None):
        headers={}
        if session:
            headers["Cookie"]=self.browser_cookie
        if method=="POST":
            headers.update({"Content-Type":"application/json","X-AI-Studio":"1"})
            if origin:
                headers["Origin"]="http://127.0.0.1:"+str(self.port)
        headers.update(extra or {})
        conn=http.client.HTTPConnection("127.0.0.1",self.port,timeout=10)
        try:
            conn.request(method,path,body=None if body is None else json.dumps(body),headers=headers)
            response=conn.getresponse()
            return response.status,json.loads(response.read())
        finally:
            conn.close()

    def cli(self,action,rid=None,event=None,max_steps=None,*,common=False):
        entry=["ai_studio","automation-native"] if common else ["ai_studio.automation.native_cli"]
        args=[sys.executable,"-B","-m",*entry,"--profile",str(self.dir),
              "--mode","simulation",action,rid or self.rid]
        if event is not None:
            args+=["--expected-event",event]
        if max_steps is not None:
            args+=["--max-steps",str(max_steps)]
        return subprocess.run(args,capture_output=True,text=True,timeout=30)

    def test_owner_http_cli_cas_and_no_real_dispatch(self):
        self.start_server()
        self.assertEqual(self.request("GET",self.url,session=False)[0],401)
        self.assertEqual(self.request("GET",self.url,extra={"Sec-Fetch-Site":"cross-site"})[0],403)
        self.assertEqual(self.request("GET",self.url,extra={"Host":"evil.example"})[0],403)
        code,run=self.request("GET",self.url)
        self.assertEqual(code,200,run)
        event=run["event_revision"]
        body={"expected_event":event}
        self.assertEqual(self.request("POST",self.url+"/advance",body,session=False)[0],401)
        self.assertEqual(self.request("POST",self.url+"/advance",body,origin=False)[0],403)
        self.assertEqual(self.request("POST",self.url+"/advance",dict(body,mode="real"))[0],400)
        self.assertEqual(self.request("POST","/api/automation/restore",{})[0],404)
        self.assertEqual(self.cli("status").returncode,0)
        # HTTP and a distinct CLI process contend for the same CAS revision.
        with ThreadPoolExecutor(max_workers=2) as pool:
            http=pool.submit(self.request,"POST",self.url+"/advance",body)
            cli=pool.submit(self.cli,"advance",event=event)
            h,c=http.result(),cli.result()
        self.assertIn((h[0],c.returncode),((200,3),(409,0)))
        final=Engine(self.path).get(self.rid)
        self.assertEqual(sum(s["state"]!="pending" for s in final["steps"]),1)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM costs")[0],1)

    def test_p2_witness_divergence_refuses_http_cli_worker(self):
        self.start_server()
        marker=module_witness.location(self.cfg.db_path)
        before=marker.read_bytes()
        run=Engine(self.path).get(self.rid)
        marker.write_text('{"version":1,"sha256":"'+"0"*64+'"}',encoding="utf-8")
        try:
            self.assertEqual(self.request("GET",self.url)[0],503)
            self.assertEqual(self.request("POST",self.url+"/advance",{"expected_event":run["event_revision"]})[0],503)
            self.assertEqual(self.cli("status").returncode,2)
            self.assertEqual(self.cli("advance",event=run["event_revision"]).returncode,2)
            with self.assertRaises(HostMaintenance):
                step(self.cfg,self.rid,run["event_revision"],mode="simulation")
            self.assertEqual(Engine(self.path).get(self.rid),run)
        finally:
            # Restore only the marker that this disposable test changed.
            marker.write_bytes(before)
        self.assertEqual(self.request("GET",self.url)[0],200)

    def test_exclusive_p0_refuses_server_start_and_cli(self):
        run=Engine(self.path).get(self.rid)
        self.db.conn.close()
        with acquire(self.cfg.db_path,exclusive=True):
            with self.assertRaises(MaintenanceBusy):
                server.make_server(self.cfg,0)
            self.assertEqual(self.cli("status").returncode,2)
            self.assertEqual(self.cli("advance",event=run["event_revision"]).returncode,2)
            with self.assertRaises(HostMaintenance):
                status(self.cfg,self.rid,mode="simulation")
        self.assertEqual(Engine(self.path).get(self.rid),run)

    def test_worker_crash_before_commit_and_after_commit(self):
        before=Engine(self.path).get(self.rid)
        # Separate process crashes inside the actual pure step, before commit.
        script="""
import os,sys
from pathlib import Path
from ai_studio.config import load_config
from ai_studio.automation import engine
from ai_studio.automation.native_entry import work
cfg=load_config(Path(sys.argv[1]))
if sys.argv[4]=='before':
    engine.simulate=lambda *args: os._exit(71)
    work(cfg,sys.argv[2],sys.argv[3],mode='simulation',max_steps=1)
    raise SystemExit(72)
work(cfg,sys.argv[2],sys.argv[3],mode='simulation',max_steps=1)
os._exit(73)
"""
        def crash(event,when):
            return subprocess.run([sys.executable,"-B","-c",script,str(self.dir),self.rid,event,when],
                                  capture_output=True,timeout=30)
        event=before["event_revision"]
        first=crash(event,"before")
        self.assertEqual(first.returncode,71,first.stderr)
        self.assertEqual(Engine(self.path).get(self.rid),before)
        second=crash(event,"after")
        self.assertEqual(second.returncode,73,second.stderr)
        committed=Engine(self.path).get(self.rid)
        self.assertNotEqual(committed["event_revision"],event)
        self.assertEqual(sum(s["state"]!="pending" for s in committed["steps"]),1)
        self.assertEqual(self.cli("work",event=event,max_steps=50).returncode,3)
        self.assertEqual(Engine(self.path).get(self.rid),committed)
        resumed=self.cli("work",event=committed["event_revision"],max_steps=50)
        self.assertEqual(resumed.returncode,0,resumed.stderr)
        final=json.loads(resumed.stdout)
        self.assertEqual(final["state"],"succeeded")
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM costs")[0],1)

    def test_worker_concurrent_cas_and_explicit_bound(self):
        event=Engine(self.path).get(self.rid)["event_revision"]
        with ThreadPoolExecutor(max_workers=2) as pool:
            calls=[pool.submit(self.cli,"work",event=event,max_steps=1) for _ in range(2)]
            results=[call.result() for call in calls]
        self.assertEqual(sorted(r.returncode for r in results),[0,3])
        current=Engine(self.path).get(self.rid)
        self.assertEqual(sum(s["state"]!="pending" for s in current["steps"]),1)
        self.assertEqual(self.cli("work",event=current["event_revision"],max_steps=51).returncode,2)
        self.assertEqual(Engine(self.path).get(self.rid),current)

    def test_worker_paused_and_guarded_runs_never_progress(self):
        engine=Engine(self.path)
        engine.pause(self.rid)
        paused=engine.get(self.rid)
        result=work(self.cfg,self.rid,paused["event_revision"],mode="simulation",max_steps=50)
        self.assertEqual(result,paused)
        engine.cancel(self.rid)
        rid=engine.start(self.wid,version=1,request_key="guarded",mode="simulation",fixture_approval=True)
        guarded=engine.get(rid)
        with self.assertRaises(NotFound):
            work(self.cfg,rid,guarded["event_revision"],mode="simulation",max_steps=1)
        self.assertEqual(engine.get(rid),guarded)

    def test_common_cli_explicit_worker_and_direct_replay(self):
        current=json.loads(self.cli("status",common=True).stdout)
        self.assertEqual(current,Engine(self.path).get(self.rid))
        event=current["event_revision"]
        result=self.cli("work",event=event,max_steps=1,common=True)
        self.assertEqual(result.returncode,0,result.stderr)
        committed=json.loads(result.stdout)
        self.assertEqual(committed,Engine(self.path).get(self.rid))
        self.assertEqual(self.cli("work",event=event,max_steps=50).returncode,3)
        self.assertEqual(self.cli("work",event=event,max_steps=50,common=True).returncode,3)
        final=self.cli("work",event=committed["event_revision"],max_steps=50,common=True)
        self.assertEqual(final.returncode,0,final.stderr)
        self.assertEqual(json.loads(final.stdout)["state"],"succeeded")
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM costs")[0],1)

    def test_common_cli_early_refusal_and_p0(self):
        missing=Path(self.dir)/"never-created-native-profile"
        refused=subprocess.run([sys.executable,"-B","-m","ai_studio","automation-native",
                               "--profile",str(missing),"--mode","simulation","status",self.rid],
                               capture_output=True,text=True,timeout=30)
        self.assertEqual(refused.returncode,2,refused.stderr)
        self.assertFalse(missing.exists())
        before=Engine(self.path).get(self.rid)
        self.db.conn.close()
        with acquire(self.cfg.db_path,exclusive=True):
            self.assertEqual(self.cli("work",event=before["event_revision"],max_steps=50,common=True).returncode,2)
        self.assertEqual(Engine(self.path).get(self.rid),before)

    def test_incompatible_versions_refused_without_migration(self):
        self.db.conn.close()
        for path,wrong in ((self.cfg.db_path,99),(self.path,9)):
            with closing(sqlite3.connect(path)) as db:
                original=db.execute("PRAGMA user_version").fetchone()[0]
                db.execute("PRAGMA user_version="+str(wrong))
            try:
                self.assertEqual(self.cli("status").returncode,2)
                with self.assertRaises(HostMaintenance):
                    status(self.cfg,self.rid,mode="simulation")
                with closing(sqlite3.connect(path)) as db:
                    self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0],wrong)
            finally:
                with closing(sqlite3.connect(path)) as db:
                    db.execute("PRAGMA user_version="+str(original))
        self.assertEqual(self.cli("status").returncode,0)

    def test_isolation_and_synthetic_reference_not_real_authority(self):
        engine=Engine(self.path)
        self.assertEqual(engine.run_until_blocked(self.rid),"succeeded")
        # Use a known agent step from a pure workflow, not a real mission ID.
        doc=automation_document()
        doc["nodes"]=doc["nodes"][:2]
        doc["edges"]=doc["edges"][:1]
        wid=self.repo.create(doc,author="owner")
        rid=engine.start(wid,version=1,request_key="reference",mode="simulation")
        self.assertEqual(engine.run_until_blocked(rid),"succeeded")
        receipt=BusinessExchange(self.path).submit({"schema_version":1,"mode":"simulation","run_id":rid,
                     "node_id":"research","action":"core.mission","source_id":None})
        req={"schema_version":1,"contract_version":1,"mode":"simulation","connector":"fixture.github",
             "action":"preview_issue","source_id":receipt["id"],"confirmed":True}
        result=Connectors(self.path).submit(req)
        self.assertFalse(result["authorization"])
        self.assertFalse(result["reference"]["exists_in_real_module"])
        from ai_studio.automation.offline_recovery import FixtureArchive
        with FixtureArchive() as other:
            with self.assertRaises(NotFound):
                Connectors(other.path).submit(req)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM costs")[0],1)

if __name__=="__main__":
    suite=unittest.defaultTestLoader.loadTestsFromTestCase(ComposedTest)
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    if result.testsRun!=10 or result.skipped or not result.wasSuccessful():
        raise SystemExit(1)
