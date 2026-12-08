"""Offline simulation regression tests. No real provider or agent."""
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from ai_studio.automation.engine import Engine
from ai_studio.automation.workflows import Repository, Conflict
from ai_studio.automation.validation import InvalidWorkflow
from test_automation import document

def graph(operator="contains", value="Test"):
    d = document()
    def node(id, kind, config):
        return {"id":id,"type":kind,"type_version":1,"config":config,"position":{"x":0,"y":0}}
    def edge(a,out,b,inp):
        return {"from":a,"output":out,"to":b,"input":inp}
    d["nodes"] += [
        node("condition","logic.condition",{"operator":operator,"value":value}),
        node("yes","internal.notification",{"message":"yes"}),
        node("no","internal.notification",{"message":"no"}),
        node("budget","control.budget",{"max_microusd":0}),
        node("studio","studio.render",{"project_id":"fake"}),
        node("cloud","cloud.generate",{"model_id":"fake","prompt":"offline"}),
        node("deliverable","internal.deliverable",{"title":"Draft"}),
        node("approved","internal.notification",{"message":"approved"}),
    ]
    d["edges"] += [
        edge("research","result","condition","document"), edge("condition","yes","yes","trigger"),
        edge("condition","no","no","trigger"), edge("condition","yes","budget","trigger"),
        edge("budget","allowed","studio","trigger"), edge("budget","allowed","cloud","trigger"),
        edge("research","result","deliverable","document"), edge("review","approved","approved","trigger"),
    ]
    d["limits"]["max_steps"] = 20
    return d

class EngineTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "automation.db"
        self.repo = Repository(self.path)
        self.engine = Engine(self.path)
        self.wid = self.repo.create(graph(), author="owner")

    def start(self, key="key", **kwargs):
        return self.engine.start(self.wid, version=1, request_key=key, mode="simulation", **kwargs)

    def steps(self, rid):
        return {s["node_id"]:s for s in self.engine.get(rid)["steps"]}

    def test_explicit_simulation_only(self):
        for mode in ("real","live","unknown",None,True):
            with self.subTest(mode=mode), self.assertRaises(PermissionError):
                self.engine.start(self.wid, version=1, request_key="key", mode=mode)
        with self.assertRaises(PermissionError):
            self.engine.start(self.wid, version=1, request_key="key")
        for kwargs in ({"version":True,"request_key":"key"},
                       {"version":1,"request_key":"bad key"},
                       {"version":1,"request_key":"key","fixture_approval":1}):
            with self.assertRaises(InvalidWorkflow):
                self.engine.start(self.wid, mode="simulation", **kwargs)

    def test_all_blocks_and_default_denial(self):
        rid = self.start()
        with patch("socket.socket", side_effect=AssertionError("network forbidden")):
            self.assertEqual(self.engine.run_until_blocked(rid), "succeeded")
        steps = self.steps(rid)
        self.assertEqual(steps["research"]["output"], {"result":"SIMULATION: Test"})
        self.assertEqual(steps["condition"]["output"], {"yes":True})
        self.assertEqual(steps["no"]["state"], "skipped")
        self.assertEqual(steps["review"]["output"], {})
        self.assertEqual(steps["approved"]["state"], "skipped")
        self.assertEqual(steps["deliverable"]["output"], {"result":"Draft\nSIMULATION: Test"})
        for key in ("studio","cloud"):
            self.assertTrue(steps[key]["output"]["media"].startswith("simulated:"))
        self.assertEqual(self.engine.get(rid)["simulated_cost_microusd"], 0)

    def test_determinism_and_fixture_approval(self):
        snapshots = []
        for key in ("first","second"):
            rid = self.start(key, fixture_approval=True)
            self.assertEqual(self.engine.run_until_blocked(rid),"succeeded")
            snapshots.append([(s["node_id"],s["state"],s["output"],s["reason"]) for s in self.engine.get(rid)["steps"]])
            self.assertEqual(self.steps(rid)["approved"]["state"],"succeeded")
        self.assertEqual(*snapshots)

    def test_false_branch_and_skip_propagation(self):
        wid = self.repo.create(graph("equals","different"), author="owner")
        rid = self.engine.start(wid, version=1, request_key="false", mode="simulation")
        self.assertEqual(self.engine.run_until_blocked(rid),"succeeded")
        steps = self.steps(rid)
        self.assertEqual(steps["condition"]["output"],{"no":True})
        self.assertEqual(steps["no"]["state"],"succeeded")
        for key in ("yes","budget","studio","cloud"):
            self.assertEqual(steps[key]["state"],"skipped")

    def test_pinned_revision_idempotency_and_conflict(self):
        rid = self.start()
        d = graph()
        d["nodes"][1]["config"]["instruction"] = "Changed"
        self.repo.save(self.wid,d,expected_version=1,author="owner")
        self.assertEqual(self.start(),rid)
        with self.assertRaises(Conflict):
            self.start("different")
        with self.assertRaises(Conflict):
            self.engine.start(self.wid,version=2,request_key="key",mode="simulation")
        with self.assertRaises(Conflict):
            self.start(fixture_approval=True)
        self.assertEqual(self.engine.run_until_blocked(rid),"succeeded")
        self.assertEqual(self.steps(rid)["research"]["output"],{"result":"SIMULATION: Test"})
        self.assertEqual(self.start(),rid)
        rid2 = self.engine.start(self.wid,version=2,request_key="new",mode="simulation")
        self.assertEqual(self.engine.run_until_blocked(rid2),"succeeded")
        self.assertEqual(self.steps(rid2)["research"]["output"],{"result":"SIMULATION: Changed"})

    def test_pause_resume_restart_cancel(self):
        rid = self.start()
        self.assertEqual(self.engine.advance(rid),"running")
        first = self.engine.get(rid)["steps"][0]
        self.assertEqual(self.engine.pause(rid),"paused")
        self.engine = Engine(self.path)
        self.assertEqual(self.engine.advance(rid),"paused")
        with self.assertRaises(Conflict):
            self.start("different")
        self.assertEqual(self.engine.resume(rid),"queued")
        self.assertEqual(self.engine.advance(rid),"running")
        self.assertEqual(self.engine.get(rid)["steps"][0],first)
        self.assertEqual(self.engine.cancel(rid),"cancelled")
        self.assertEqual(self.engine.resume(rid),"cancelled")
        self.assertEqual(self.engine.run_until_blocked(rid),"cancelled")
        self.assertEqual(self.engine.cancel(rid),"cancelled")
        self.assertFalse(any(s["state"]=="pending" for s in self.engine.get(rid)["steps"]))

    def test_error_and_duration_limit(self):
        rid = self.start()
        with patch("ai_studio.automation.engine.simulate",side_effect=RuntimeError("secret not logged")):
            self.assertEqual(self.engine.advance(rid),"failed")
        self.assertEqual(self.steps(rid)["start"]["reason"],"simulation_error")
        self.assertNotIn("secret",str(self.engine.get(rid)))
        rid = self.start("timeout")
        with patch("ai_studio.automation.engine.time.monotonic",side_effect=[0,0,1000]):
            self.assertEqual(self.engine.advance(rid),"failed")
        self.assertEqual(self.steps(rid)["start"]["reason"],"duration_limit")
        self.assertEqual(self.steps(rid)["research"]["state"],"cancelled")

    def test_invalid_output_fails_closed(self):
        rid = self.start()
        with patch("ai_studio.automation.engine.simulate",return_value={"event":"not an event"}):
            self.assertEqual(self.engine.advance(rid),"failed")
        self.assertIsNone(self.steps(rid)["start"]["output"])

    def test_run_binding_and_committed_steps_immutable(self):
        rid = self.start()
        self.engine.advance(rid)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("PRAGMA recursive_triggers=OFF")
            for sql in (
                "UPDATE automation_runs SET version_digest='changed'",
                "DELETE FROM automation_runs",
                "INSERT OR REPLACE INTO automation_runs SELECT * FROM automation_runs",
                "UPDATE automation_steps SET output=X'7b7d' WHERE state='succeeded'",
                "DELETE FROM automation_steps",
                "INSERT OR REPLACE INTO automation_steps SELECT * FROM automation_steps"):
                with self.subTest(sql=sql), self.assertRaises(sqlite3.IntegrityError):
                    db.execute(sql)
        self.assertEqual(self.steps(rid)["start"]["output"],{"event":True})

    def test_v2_migration_preserves_versions(self):
        before = self.repo.get(self.wid)
        # Disposable fixture representing the previous schema; no real user data.
        with closing(sqlite3.connect(self.path)) as db, db:
            for trigger in ("automation_log_run_insert","automation_log_run_update","automation_log_step_update"):
                db.execute("DROP TRIGGER " + trigger)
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
            for table in ("automation_mock_events","automation_mock_operations","automation_mock_contexts","automation_mock_policy"):
                db.execute("DROP TABLE " + table)
            db.execute("DROP TABLE automation_steps")
            db.execute("DROP TABLE automation_runs")
            db.execute("PRAGMA user_version=2")
        engine = Engine(self.path)
        self.assertEqual(Repository(self.path).get(self.wid),before)
        rid = engine.start(self.wid,version=1,request_key="migrated",mode="simulation")
        self.assertEqual(engine.run_until_blocked(rid),"succeeded")

    def test_threads_acquire_same_request(self):
        with ThreadPoolExecutor(max_workers=8) as pool:
            ids = list(pool.map(lambda _: Engine(self.path).start(self.wid,version=1,request_key="same",mode="simulation"),range(8)))
        self.assertEqual(len(set(ids)),1)
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda _: Engine(self.path).run_until_blocked(ids[0]),range(8)))
        self.assertEqual(results,["succeeded"]*8)
        self.assertEqual(len(self.steps(ids[0])),len(graph()["nodes"]))

    def test_distinct_requests_compete(self):
        def start(i):
            try:
                return Engine(self.path).start(self.wid,version=1,request_key="distinct"+str(i),mode="simulation")
            except Conflict:
                return None
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(start,range(8)))
        self.assertEqual(sum(r is not None for r in results),1)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM automation_runs").fetchone()[0],1)

    def test_corrupted_binding_refuses_advance(self):
        rid = self.start()
        # Deliberate corruption in a temporary fixture; SQL admin is not a security boundary.
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("DROP TRIGGER automation_run_binding_immutable")
            db.execute("UPDATE automation_runs SET version_digest='corrupt' WHERE id=?",(rid,))
        with self.assertRaisesRegex(RuntimeError,"run version integrity"):
            self.engine.advance(rid)
        self.assertTrue(all(s["state"]=="pending" for s in self.engine.get(rid)["steps"]))

    def test_processes_acquire_and_execute(self):
        script = """
import sys
from ai_studio.automation.engine import Engine
e=Engine(sys.argv[1])
rid=e.start(sys.argv[2],version=1,request_key='process',mode='simulation')
print(rid,e.run_until_blocked(rid),flush=True)
"""
        processes = []
        try:
            for _ in range(4):
                processes.append(subprocess.Popen([sys.executable,"-c",script,str(self.path),self.wid],
                    stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True))
            results = []
            for p in processes:
                stdout,stderr = p.communicate(timeout=30)
                self.assertEqual(p.returncode,0,stderr)
                results.append(stdout.strip().split())
            self.assertEqual(len({x[0] for x in results}),1)
            self.assertEqual([x[1] for x in results],["succeeded"]*4)
            self.assertEqual(len(self.steps(results[0][0])),len(graph()["nodes"]))
            with closing(sqlite3.connect(self.path)) as db:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM automation_runs").fetchone()[0],1)
        finally:
            for p in processes:
                if p.poll() is None:
                    p.kill()
                    p.communicate()

    def test_abrupt_process_exit_before_and_after_commit(self):
        rid = self.start()
        script = """
import sys,time
from pathlib import Path
from unittest.mock import patch
from ai_studio.automation.engine import Engine
e=Engine(sys.argv[1])
marker=Path(sys.argv[3])
if sys.argv[4]=='before':
    original=e._finish_step
    def crash(*args,**kwargs):
        original(*args,**kwargs)
        marker.write_text('written',encoding='utf-8')
        time.sleep(120)
    with patch.object(e,'_finish_step',side_effect=crash):
        e.advance(sys.argv[2])
else:
    e.advance(sys.argv[2])
    marker.write_text('committed',encoding='utf-8')
    time.sleep(120)
"""
        for stage in ("before","after"):
            marker = self.path.with_name(stage+".marker")
            p = subprocess.Popen([sys.executable,"-c",script,str(self.path),rid,str(marker),stage],
                stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
            try:
                deadline = time.monotonic()+15
                while not marker.exists() and p.poll() is None and time.monotonic()<deadline:
                    time.sleep(.02)
                self.assertTrue(marker.exists(),"child did not reach transaction boundary")
            finally:
                if p.poll() is None:
                    p.kill()
                p.communicate(timeout=15)
            self.assertNotEqual(p.returncode,0)
            self.engine = Engine(self.path)
            self.assertEqual(self.steps(rid)["start"]["state"],"pending" if stage=="before" else "succeeded")
        first = self.steps(rid)["start"]
        self.assertEqual(self.engine.run_until_blocked(rid),"succeeded")
        self.assertEqual(self.steps(rid)["start"],first)
