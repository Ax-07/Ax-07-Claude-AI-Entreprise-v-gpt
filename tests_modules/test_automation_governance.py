"""Mock-only authorization and budget lifecycle, including process death."""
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
from ai_studio.automation.governance import MockGovernance
from ai_studio.automation.governance_contracts import DisabledSharedGovernance
from ai_studio.automation.governance_rules import LIMITS
from ai_studio.automation.validation import InvalidWorkflow
from ai_studio.automation.workflows import Repository, Conflict
from test_automation import document

def limits(amount):
    return {k:amount for k in LIMITS}

def graph(amount=100):
    d=document()
    d["nodes"]=d["nodes"][:2]
    d["edges"]=d["edges"][:1]
    d["budget"].update(limits(amount))
    return d

def grants(*wids):
    common=[["global","local","agent.request"],["activity","activity","agent.request"],
            ["team","team","agent.request"],["agent","agent","agent.request"],
            ["action","agent.task","agent.request"]]
    return common+[["workflow",wid,"agent.request"] for wid in wids]+[["agent","recherche","agent.request"]]

class GovernanceTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/"automation.db"
        self.repo=Repository(self.path)
        self.engine=Engine(self.path)
        self.owner=MockGovernance(self.path,actor="owner",role="owner")
        self.operator=MockGovernance(self.path,actor="operator")
        self.other=MockGovernance(self.path,actor="other")
        self.wid=self.repo.create(graph(),author="owner")
        self.wid2=self.repo.create(graph(),author="owner")
        self.grants=grants(self.wid,self.wid2)

    def configure(self, amount=100):
        return self.owner.configure(self.grants,limits(amount),expected_revision=0)

    def start(self,wid=None,key="run"):
        rid=self.operator.start(wid or self.wid,version=1,request_key=key,
            activity="activity",team="team",agent="agent",mode="simulation")
        self.assertEqual(self.engine.advance(rid),"running")
        self.assertEqual(self.engine.advance(rid),"awaiting_governance")
        return rid

    def prepare(self,rid,amount=60):
        op=self.operator.prepare(rid,maximum_microusd=amount)
        return op["id"],op["digest"]

    def approve(self,rid,amount=60):
        oid,h=self.prepare(rid,amount)
        self.assertEqual(self.owner.decide(oid,h,approve=True),"approved")
        return oid,h

    def test_default_deny_and_real_port_disabled(self):
        with self.assertRaises(PermissionError):
            self.start()
        self.configure()
        for mode in ("real","live",None,True):
            with self.assertRaises(PermissionError):
                self.operator.start(self.wid,version=1,request_key="run",
                    activity="activity",team="team",agent="agent",mode=mode)
        with self.assertRaises(PermissionError):
            self.owner.start(self.wid,version=1,request_key="run",
                activity="activity",team="team",agent="agent",mode="simulation")
        disabled=DisabledSharedGovernance()
        for name,args in (("reserve_authorized",(None,)),("claim",(None,"r")),
                          ("settle",(None,"r",0)),("mark_uncertain",(None,"r")),("reconcile",(None,"r",0))):
            with self.assertRaises(PermissionError):
                getattr(disabled,name)(*args)

    def test_scope_intersection_and_closed_policy(self):
        self.configure()
        rid=self.start()
        revision=1
        for missing in (0,1,2,3,4,5,7):
            with self.subTest(missing=missing):
                # Six scope grants and the additional target-agent grant.
                subset=[g for i,g in enumerate(self.grants) if i!=missing]
                revision=self.owner.configure(subset,limits(100),expected_revision=revision)
                with self.assertRaises(PermissionError):
                    self.prepare(rid)
        with self.assertRaises(InvalidWorkflow):
            self.owner.configure([["global","*","agent.request"]],limits(100),expected_revision=revision)
        with self.assertRaises(InvalidWorkflow):
            self.owner.configure([["global","local","shell.exec"]],limits(100),expected_revision=revision)
        with self.assertRaises(PermissionError):
            self.operator.configure(self.grants,limits(100),expected_revision=revision)
        with self.assertRaises(Conflict):
            self.owner.configure(self.grants,limits(100),expected_revision=1)
        self.owner.configure(self.grants,limits(100),expected_revision=revision)

    def test_full_guarded_lifecycle_and_exact_review(self):
        self.configure()
        rid=self.start()
        oid,h=self.prepare(rid)
        self.assertEqual(self.prepare(rid),(oid,h))
        record=self.owner.inspect(oid,h)
        self.assertEqual(record["payload"]["binding"]["node"]["config"]["instruction"],"Test")
        self.assertEqual(record["payload"]["binding"]["inputs"],{"trigger":True})
        self.assertEqual(record["payload"]["binding"]["version"],1)
        self.assertTrue(record["mock_only"])
        with self.assertRaises(Conflict):
            self.prepare(rid,61)
        with self.assertRaises(Conflict):
            self.owner.decide(oid,"wrong",approve=True)
        with self.assertRaises(PermissionError):
            self.operator.decide(oid,h,approve=True)
        with self.assertRaises(PermissionError):
            self.other.reserve(oid,h)
        with self.assertRaises(PermissionError):
            MockGovernance(self.path,actor="fakeowner",role="owner").decide(oid,h,approve=True)
        with self.assertRaises(Conflict):
            self.operator.reserve(oid,h)
        self.owner.decide(oid,h,approve=True)
        with self.assertRaises(Conflict):
            self.owner.decide(oid,h,approve=True)
        self.assertEqual(self.operator.reserve(oid,h),"reserved")
        with self.assertRaises(Conflict):
            self.operator.reserve(oid,h)
        self.assertEqual(self.engine.advance(rid),"awaiting_governance")
        self.assertEqual(self.operator.claim(oid,h),"submitting")
        with self.assertRaises(Conflict):
            self.operator.claim(oid,h)
        with self.assertRaises(InvalidWorkflow):
            self.operator.settle(oid,h,actual_microusd=61)
        self.assertEqual(self.operator.settle(oid,h,actual_microusd=30),"settled")
        self.assertEqual(self.operator.settle(oid,h,actual_microusd=30),"settled")
        with self.assertRaises(Conflict):
            self.operator.settle(oid,h,actual_microusd=29)
        with patch("socket.socket",side_effect=AssertionError("network forbidden")):
            self.assertEqual(self.engine.run_until_blocked(rid),"succeeded")
        self.assertEqual(self.engine.get(rid)["simulated_cost_microusd"],0)
        self.assertTrue(self.engine.get(rid)["mock_guarded"])
        self.assertEqual([x["state"] for x in self.owner.inspect(oid,h)["events"]],
                         ["awaiting","approved","reserved","submitting","settled"])

    def test_approval_denial_and_expiry(self):
        self.configure()
        rid=self.start()
        oid,h=self.prepare(rid)
        self.owner.decide(oid,h,approve=False)
        self.assertEqual(self.engine.advance(rid),"governance_denied")
        with self.assertRaises(Conflict):
            self.operator.reserve(oid,h)
        self.engine.cancel(rid)
        rid=self.start(key="expiry")
        oid,h=self.approve(rid)
        expires=self.owner.inspect(oid,h)["expires_at"]
        with patch("ai_studio.automation.governance.stamp",return_value=expires):
            with self.assertRaisesRegex(Conflict,"expired"):
                self.operator.reserve(oid,h)

    def test_revocation_and_cancel_release(self):
        self.configure()
        rid=self.start()
        oid,h=self.approve(rid)
        self.operator.reserve(oid,h)
        self.owner.configure([],limits(100),expected_revision=1)
        with self.assertRaisesRegex(Conflict,"stale"):
            self.operator.claim(oid,h)
        self.assertEqual(self.engine.cancel(rid),"cancelled")
        self.assertEqual(self.owner.inspect(oid,h)["state"],"released")
        self.assertEqual(self.owner.inspect(oid,h)["actual"],0)

    def test_version_pinned_and_scope_cannot_change(self):
        self.configure()
        rid=self.start()
        d=graph()
        d["nodes"][1]["config"]["instruction"]="new"
        self.repo.save(self.wid,d,expected_version=1,author="owner")
        oid,h=self.prepare(rid)
        self.assertEqual(self.owner.inspect(oid,h)["payload"]["binding"]["node"]["config"]["instruction"],"Test")
        with self.assertRaises(Conflict):
            self.operator.start(self.wid,version=1,request_key="run",
                activity="activity",team="different",agent="agent",mode="simulation")
        with self.assertRaises(Conflict):
            self.engine.start(self.wid,version=1,request_key="run",mode="simulation")
        with self.assertRaises(InvalidWorkflow):
            self.engine.start(self.wid,version=1,request_key="other",mode="simulation",
                mock_scope={"actor":"operator","activity":"activity","team":"team","agent":"agent"},fixture_approval=True)

    def test_atomic_global_budget_threads_and_uncertainty(self):
        self.configure()
        r1,r2=self.start(),self.start(self.wid2)
        ops=[self.approve(r1,60),self.approve(r2,60)]
        def reserve(op):
            try:
                return MockGovernance(self.path,actor="operator").reserve(*op)
            except PermissionError:
                return "denied"
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(reserve,ops))
        self.assertEqual(sorted(results),["denied","reserved"])
        winner=ops[results.index("reserved")]
        loser=ops[results.index("denied")]
        self.operator.claim(*winner)
        self.operator.uncertain(*winner)
        self.assertEqual(reserve(loser),"denied")
        with self.assertRaises(PermissionError):
            self.operator.reconcile(*winner,outcome="released",actual_microusd=0)
        with self.assertRaises(Conflict):
            self.operator.claim(*winner)
        self.assertEqual(self.owner.reconcile(*winner,outcome="settled",actual_microusd=30),"settled")
        self.assertEqual(self.owner.reconcile(*winner,outcome="settled",actual_microusd=30),"settled")
        self.assertEqual(reserve(loser),"reserved")

    def test_workflow_budget_and_integer_strictness(self):
        self.configure(1000)
        rid=self.start()
        for amount in (True,-1,1.0,1000000001):
            with self.assertRaises(InvalidWorkflow):
                self.prepare(rid,amount)
        oid,h=self.approve(rid,101)
        with self.assertRaises(PermissionError):
            self.operator.reserve(oid,h)

    def test_uncertain_holds_across_utc_day_and_month(self):
        self.configure()
        # 2025-01-31 23:59 UTC and 2025-02-01 00:01 UTC.
        with patch("ai_studio.automation.governance.stamp",return_value=1738367940), patch("ai_studio.automation.governance_rules.stamp",return_value=1738367940):
            r1=self.start()
            a=self.approve(r1,60)
            self.operator.reserve(*a)
            self.operator.claim(*a)
            self.operator.uncertain(*a)
        with patch("ai_studio.automation.governance.stamp",return_value=1738368060),              patch("ai_studio.automation.governance_rules.stamp",return_value=1738368060):
            r2=self.start(self.wid2)
            b=self.approve(r2,60)
            with self.assertRaises(PermissionError):
                self.operator.reserve(*b)
            self.owner.reconcile(*a,outcome="released",actual_microusd=0)
            self.assertEqual(self.operator.reserve(*b),"reserved")

    def test_cancel_after_claim_keeps_reservation(self):
        self.configure()
        rid=self.start()
        a=self.approve(rid)
        self.operator.reserve(*a)
        self.operator.claim(*a)
        self.assertEqual(self.engine.cancel(rid),"cancelled")
        self.assertEqual(self.owner.inspect(*a)["state"],"uncertain")
        self.assertEqual(self.operator.cancel(*a),"uncertain")
        b=self.approve(self.start(self.wid2))
        with self.assertRaises(PermissionError):
            self.operator.reserve(*b)
        self.owner.reconcile(*a,outcome="released",actual_microusd=0)
        self.assertEqual(self.operator.reserve(*b),"reserved")

    def test_concurrent_process_reservation(self):
        self.configure()
        ops=[self.approve(self.start(),60),self.approve(self.start(self.wid2),60)]
        script="""
import sys
from ai_studio.automation.governance import MockGovernance
g=MockGovernance(sys.argv[1],actor='operator')
try:
    print(g.reserve(sys.argv[2],sys.argv[3]),flush=True)
except PermissionError:
    print('denied',flush=True)
"""
        ps=[]
        try:
            for oid,h in ops:
                ps.append(subprocess.Popen([sys.executable,"-c",script,str(self.path),oid,h],
                    stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True))
            result=[]
            for p in ps:
                out,err=p.communicate(timeout=30)
                self.assertEqual(p.returncode,0,err)
                result.append(out.strip())
            self.assertEqual(sorted(result),["denied","reserved"])
        finally:
            for p in ps:
                if p.poll() is None:
                    p.kill()
                    p.communicate()

    def test_abrupt_exit_after_claim_and_reconciliation(self):
        self.configure()
        rid=self.start()
        a=self.approve(rid)
        self.operator.reserve(*a)
        marker=self.path.with_name("claimed.marker")
        script="""
import sys,time
from pathlib import Path
from ai_studio.automation.governance import MockGovernance
g=MockGovernance(sys.argv[1],actor='operator')
g.claim(sys.argv[2],sys.argv[3])
Path(sys.argv[4]).write_text('claimed',encoding='utf-8')
time.sleep(120)
"""
        p=subprocess.Popen([sys.executable,"-c",script,str(self.path),*a,str(marker)],
                           stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        try:
            deadline=time.monotonic()+15
            while not marker.exists() and p.poll() is None and time.monotonic()<deadline:
                time.sleep(.02)
            self.assertTrue(marker.exists(),"child did not claim")
        finally:
            if p.poll() is None:
                p.kill()
            p.communicate(timeout=15)
        self.assertNotEqual(p.returncode,0)
        owner=MockGovernance(self.path,actor="owner",role="owner")
        operator=MockGovernance(self.path,actor="operator")
        self.assertEqual(owner.inspect(*a)["state"],"submitting")
        with self.assertRaises(Conflict):
            operator.claim(*a)
        self.assertEqual(owner.uncertain(*a),"uncertain")
        self.assertEqual(owner.reconcile(*a,outcome="settled",actual_microusd=20),"settled")
        self.assertEqual(Engine(self.path).run_until_blocked(rid),"succeeded")

    def test_mock_records_immutable(self):
        self.configure()
        a=self.approve(self.start())
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute("PRAGMA recursive_triggers=OFF")
            for sql in ("UPDATE automation_mock_operations SET digest='changed'",
                        "UPDATE automation_mock_operations SET state='settled',actual=0,settled_at=1",
                        "INSERT OR REPLACE INTO automation_mock_operations SELECT * FROM automation_mock_operations",
                        "DELETE FROM automation_mock_operations",
                        "UPDATE automation_mock_contexts SET scope=X'7b7d'",
                        "DELETE FROM automation_mock_contexts",
                        "UPDATE automation_mock_events SET actor='fake'",
                        "DELETE FROM automation_mock_events"):
                with self.subTest(sql=sql),self.assertRaises(sqlite3.IntegrityError):
                    db.execute(sql)
        self.assertEqual(self.owner.inspect(*a)["state"],"approved")

    def test_v3_migration_preserves_pure_simulation(self):
        rid=self.engine.start(self.wid,version=1,request_key="pure",mode="simulation")
        self.engine.advance(rid)
        first=self.engine.get(rid)["steps"][0]
        with closing(sqlite3.connect(self.path)) as db,db:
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
                db.execute("DROP TABLE "+table)
            db.execute("PRAGMA user_version=3")
        engine=Engine(self.path)
        self.assertEqual(engine.run_until_blocked(rid),"succeeded")
        self.assertEqual(engine.get(rid)["steps"][0],first)
        self.assertFalse(engine.get(rid)["mock_guarded"])
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0],10)

    def test_guarded_approval_node_requires_own_review(self):
        wid=self.repo.create(document(),author="owner")
        extra=[["global","local","approval.request"],["activity","activity","approval.request"],
               ["team","team","approval.request"],["agent","agent","approval.request"],
               ["workflow",wid,"approval.request"],["action","control.approval","approval.request"]]
        self.owner.configure(grants(wid)+extra,limits(100),expected_revision=0)
        rid=self.start(wid)
        first=self.approve(rid,0)
        self.operator.reserve(*first)
        self.operator.claim(*first)
        self.operator.settle(*first,actual_microusd=0)
        self.assertEqual(self.engine.advance(rid),"running")
        self.assertEqual(self.engine.advance(rid),"awaiting_governance")
        second=self.prepare(rid,0)
        self.assertNotEqual(first,second)
        self.assertEqual(self.owner.inspect(*second)["payload"]["binding"]["inputs"],{"document":"SIMULATION: Test"})
        with self.assertRaises(Conflict):
            self.owner.decide(second[0],first[1],approve=True)
        self.owner.decide(*second,approve=True)
        self.operator.reserve(*second)
        self.operator.claim(*second)
        self.operator.settle(*second,actual_microusd=0)
        self.assertEqual(self.engine.advance(rid),"succeeded")
        self.assertEqual(self.engine.get(rid)["steps"][-1]["output"],{"approved":True})

    def test_cumulative_run_cap(self):
        d=graph()
        d["nodes"].append({"id":"second","type":"agent.task","type_version":1,
                           "config":{"agent_id":"recherche","instruction":"Second"},"position":{"x":0,"y":0}})
        d["edges"].append({"from":"start","output":"event","to":"second","input":"trigger"})
        wid=self.repo.create(d,author="owner")
        self.owner.configure(grants(wid),limits(1000),expected_revision=0)
        rid=self.start(wid)
        a=self.approve(rid,60)
        self.operator.reserve(*a)
        self.operator.claim(*a)
        self.operator.settle(*a,actual_microusd=60)
        self.assertEqual(self.engine.advance(rid),"running")
        b=self.approve(rid,50)
        with self.assertRaises(PermissionError):
            self.operator.reserve(*b)

    def test_expired_reservation_cannot_be_claimed(self):
        self.configure()
        a=self.approve(self.start())
        self.operator.reserve(*a)
        expires=self.owner.inspect(*a)["expires_at"]
        with patch("ai_studio.automation.governance.stamp",return_value=expires):
            with self.assertRaisesRegex(Conflict,"expired"):
                self.operator.claim(*a)
        self.assertEqual(self.operator.cancel(*a),"released")
