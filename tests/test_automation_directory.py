"""Fictional staffing and delegated permission restriction tests."""
import copy
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from ai_studio.agents import ROLES
from ai_studio.automation.directory import Directory, catalogue, validate_directory
from ai_studio.automation.engine import Engine
from ai_studio.automation.governance import MockGovernance
from ai_studio.automation.governance_rules import LIMITS
from ai_studio.automation.http_api import storage
from ai_studio.automation.validation import InvalidWorkflow
from ai_studio.automation.workflows import Repository, Conflict
from test_automation import document
from test_server import ServerBase

ROOT="/api/automation"
CAP=["agent.request"]
def restrictions():
    return {"responsibility":"Mission fictive","capabilities":CAP.copy(),"max_autonomy":3}

def directory():
    return {"schema_version":1,
        "profiles":[dict(restrictions(),agent_id=a,label=a,enabled=True) for a in ("pdg","recherche")],
        "teams":[dict(restrictions(),id="team",name="Équipe fictive",members=["pdg","recherche"])],
        "assignments":[dict(restrictions(),activity="activity",team_id="team",agent_id=a,
                        delegates_to=["recherche"] if a=="pdg" else []) for a in ("pdg","recherche")]}

def grants(wid):
    return [["global","local","agent.request"],["activity","activity","agent.request"],
            ["team","team","agent.request"],["agent","pdg","agent.request"],
            ["agent","recherche","agent.request"],["workflow",wid,"agent.request"],
            ["action","agent.task","agent.request"]]

def request(wid,key="review",revision=1):
    return {"request_key":key,"workflow_id":wid,"version":1,"node_id":"research",
            "activity":"activity","team":"team","agent":"pdg","expected_revision":revision}

class DirectoryTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/"automation.db"
        self.repo=Repository(self.path)
        self.wid=self.repo.create(document(),author="owner")
        self.directory=Directory(self.path)
        self.owner=MockGovernance(self.path,actor="owner",role="owner")
        self.operator=MockGovernance(self.path,actor="operator")
        self.engine=Engine(self.path)

    def policy(self):
        self.owner.configure(grants(self.wid),{k:0 for k in LIMITS},expected_revision=0)

    def save(self):
        return self.directory.save(directory(),expected_revision=0)

    def review(self,key="review",revision=1):
        return self.directory.review(request(self.wid,key,revision),mode="simulation")

    def test_closed_registry_and_strict_references(self):
        self.assertEqual({a["agent_id"] for a in catalogue()},set(ROLES))
        self.assertEqual(self.directory.get()["revision"],0)
        for mutate in (
            lambda d:d["profiles"][0].update(agent_id="unknown"),
            lambda d:d["profiles"][0].update(enabled=1),
            lambda d:d["profiles"][0].update(capabilities=["shell.exec"]),
            lambda d:d["profiles"][0].update(max_autonomy=True),
            lambda d:d["teams"][0].update(members=["pdg","pdg"]),
            lambda d:d["assignments"][0].update(delegates_to=["pdg"]),
            lambda d:d["assignments"].pop(),
            lambda d:d["assignments"][0].update(team_id="missing"),
            lambda d:d["profiles"][0].update(tools=["shell.exec"]),
        ):
            d=directory();mutate(d)
            with self.subTest(d=d),self.assertRaises(InvalidWorkflow):
                validate_directory(d)
        self.assertEqual(self.directory.get()["revision"],0)

    def test_history_cas_and_immutable_sql(self):
        first=self.save()
        changed=directory();changed["profiles"][0]["label"]="Nouvelle responsabilité"
        self.directory.save(changed,expected_revision=1)
        with self.assertRaises(Conflict):
            self.directory.save(changed,expected_revision=1)
        self.assertEqual(Directory(self.path).get(1)["document"],first["document"])
        self.assertEqual([x["revision"] for x in self.directory.history()["items"]],[2,1])
        self.review("review",2)
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute("PRAGMA recursive_triggers=OFF")
            for table in ("automation_directory_versions","automation_directory_reviews"):
                for sql in ("UPDATE "+table+" SET digest='changed'","DELETE FROM "+table,
                            "INSERT OR REPLACE INTO "+table+" SELECT * FROM "+table):
                    with self.subTest(sql=sql),self.assertRaises(sqlite3.IntegrityError):
                        db.execute(sql)

    def test_intersection_default_deny_and_receipt_replay(self):
        self.save()
        denied=self.review("denied")
        self.assertFalse(denied["result"]["permitted"])
        self.assertIn("shared_mock_policy_denied",denied["result"]["reasons"])
        self.policy()
        ok=self.review("allowed")
        self.assertTrue(ok["result"]["permitted"])
        self.assertFalse(ok["result"]["execution_authorized"])
        self.assertEqual(ok["result"]["effective_capabilities"],CAP)
        self.assertEqual(self.review("denied"),denied)
        d=directory();d["assignments"][0]["delegates_to"]=[]
        self.directory.save(d,expected_revision=1)
        self.assertEqual(self.review("allowed"),ok)
        self.assertTrue(ok["historical_only"])
        with self.assertRaises(Conflict):
            self.review("stale")
        self.assertIn("delegation_not_granted",self.review("new",2)["result"]["reasons"])
        other=request(self.wid,"allowed",2)
        with self.assertRaises(Conflict):
            self.directory.review(other,mode="simulation")
        self.assertEqual(len(self.directory.reviews()["items"]),3)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM automation_runs").fetchone()[0],0)

    def test_all_layers_and_autonomy_restrict(self):
        self.policy();self.save()
        cases=[
            (lambda d:d["profiles"][0].update(enabled=False),"disabled_profile"),
            (lambda d:d["profiles"][1].update(capabilities=[]),"capability_intersection_denied"),
            (lambda d:d["teams"][0].update(capabilities=[]),"capability_intersection_denied"),
            (lambda d:d["assignments"][0].update(capabilities=[]),"capability_intersection_denied"),
            (lambda d:d["assignments"][1].update(max_autonomy=2),"autonomy_ceiling"),
        ]
        for rev,(mutate,reason) in enumerate(cases,2):
            d=directory();mutate(d)
            self.directory.save(d,expected_revision=rev-1)
            result=self.review("test"+str(rev),rev)["result"]
            self.assertFalse(result["permitted"])
            self.assertIn(reason,result["reasons"])

    def test_shared_policy_each_scope_required(self):
        self.policy();self.save()
        all_grants=grants(self.wid)
        for i in range(len(all_grants)):
            self.owner.configure([g for j,g in enumerate(all_grants) if j!=i],
                                 {k:0 for k in LIMITS},expected_revision=i+1)
            self.assertFalse(self.review("scope"+str(i))["result"]["permitted"])

    def test_governed_approval_bound_to_directory_revision(self):
        self.policy();self.save()
        rid=self.operator.start(self.wid,version=1,request_key="run",activity="activity",team="team",agent="pdg",mode="simulation")
        self.engine.advance(rid)
        op=self.operator.prepare(rid,maximum_microusd=0)
        oid,h=op["id"],op["digest"]
        self.assertEqual(self.owner.inspect(oid,h)["payload"]["binding"]["directory_revision"],1)
        self.owner.decide(oid,h,approve=True)
        self.operator.reserve(oid,h)
        self.directory.save(directory(),expected_revision=1)
        with self.assertRaises(Conflict):
            self.operator.claim(oid,h)
        self.engine.cancel(rid)
        rid=self.operator.start(self.wid,version=1,request_key="new",activity="activity",team="team",agent="pdg",mode="simulation")
        self.engine.advance(rid)
        op=self.operator.prepare(rid,maximum_microusd=0)
        self.owner.decide(op["id"],op["digest"],approve=True)
        self.operator.reserve(op["id"],op["digest"])
        self.operator.claim(op["id"],op["digest"])
        self.operator.settle(op["id"],op["digest"],actual_microusd=0)
        self.assertEqual(self.engine.advance(rid),"running")
        self.assertEqual(self.engine.get(rid)["simulated_cost_microusd"],0)

    def test_concurrent_process_save(self):
        self.save()
        script="""
import sys
from ai_studio.automation.directory import Directory
from ai_studio.automation.workflows import Conflict
d=Directory(sys.argv[1])
doc=d.get(1)['document']
try:
    d.save(doc,expected_revision=1)
    print('saved',flush=True)
except Conflict:
    print('conflict',flush=True)
"""
        ps=[]
        try:
            for _ in range(4):
                ps.append(subprocess.Popen([sys.executable,"-c",script,str(self.path)],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True))
            result=[]
            for p in ps:
                out,err=p.communicate(timeout=30)
                self.assertEqual(p.returncode,0,err)
                result.append(out.strip())
            self.assertEqual(result.count("saved"),1)
            self.assertEqual(result.count("conflict"),3)
        finally:
            for p in ps:
                if p.poll() is None:
                    p.kill();p.communicate()

    def test_migration_v6_preserves_runs_and_schedules(self):
        from ai_studio.automation.scheduler import Scheduler
        rid=self.engine.start(self.wid,version=1,request_key="old",mode="simulation")
        before=self.engine.get(rid)
        scheduler=Scheduler(self.path)
        s=scheduler.create(self.wid,version=1,request_key="schedule",definition={"kind":"event","topic":"demo"},mode="simulation")
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute("DROP TABLE automation_connector_receipts")
            db.execute("DROP TABLE automation_template_instances")
            db.execute("DROP TABLE automation_template_versions")
            db.execute("DROP TABLE automation_design_decisions")
            db.execute("DROP TABLE automation_design_proposals")
            db.execute("DROP TABLE automation_business_exchanges")
            db.execute("DROP TABLE automation_directory_reviews")
            db.execute("DROP TABLE automation_directory_versions")
            db.execute("PRAGMA user_version=6")
        self.assertEqual(Directory(self.path).get()["revision"],0)
        self.assertEqual(self.engine.get(rid),before)
        self.assertEqual(scheduler.get(s["id"]),s)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0],10)

class DirectoryHttpTest(ServerBase):
    def post_auto(self,path,body,headers=None,session=True):
        h={"X-AI-Studio":"1","Origin":f"http://127.0.0.1:{self.port}"}
        h.update(headers or {})
        return self.req("POST",ROOT+path,body,h,session=session)

    def test_api_security_cas_and_review(self):
        base="/directory"
        self.assertEqual(self.req("GET",ROOT+base,session=False)[0],401)
        self.assertEqual(self.req("GET",ROOT+base,headers={"Sec-Fetch-Site":"cross-site"})[0],403)
        body={"document":directory(),"expected_revision":0,"mode":"simulation"}
        self.assertEqual(self.post_auto(base+"/save",body,session=False)[0],401)
        self.assertEqual(self.post_auto(base+"/save",body,{"Origin":"http://evil.example"})[0],403)
        self.assertEqual(self.post_auto(base+"/save",dict(body,mode="real"))[0],403)
        self.assertEqual(self.post_auto(base+"/save",dict(body,expected_revision=True))[0],400)
        with ThreadPoolExecutor(max_workers=4) as pool:
            result=list(pool.map(lambda _:self.post_auto(base+"/save",body)[0],range(4)))
        self.assertEqual(result.count(200),1)
        self.assertEqual(result.count(409),3)
        self.assertEqual(self.req("GET",ROOT+base)[1]["snapshot"]["revision"],1)
        self.assertEqual(self.req("GET",ROOT+base+"/versions/1")[1]["document"],directory())
        self.assertEqual(self.req("GET",ROOT+base+"/history?offset=-1")[0],400)
        wid=self.post_auto("/workflows",{"document":document()})[1]["workflow_id"]
        review={"request":request(wid),"mode":"simulation"}
        self.assertEqual(self.post_auto(base+"/review",dict(review,mode="real"))[0],403)
        self.assertEqual(self.post_auto(base+"/review",dict(review,request=dict(review["request"],target="pdg")))[0],400)
        st,receipt,_=self.post_auto(base+"/review",review)
        self.assertEqual(st,200,receipt)
        self.assertFalse(receipt["result"]["permitted"])
        self.assertFalse(receipt["result"]["execution_authorized"])
        self.assertEqual(self.post_auto(base+"/review",review)[1],receipt)
        self.assertEqual(len(self.req("GET",ROOT+base+"/reviews")[1]["items"]),1)
        self.assertEqual(self.post_auto(base+"/execute",{})[0],404)
        self.assertEqual(self.post_auto(base+"/grant",{})[0],404)
