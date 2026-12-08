"""Offline contract rehearsal: no service or network integration."""
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from ai_studio.automation.business_exchange import BusinessExchange, contract_catalogue
from ai_studio.automation.engine import Engine
from ai_studio.automation.http_api import storage
from ai_studio.automation.validation import InvalidWorkflow
from ai_studio.automation.workflows import Repository, Conflict, NotFound
from test_automation import document
from test_server import ServerBase

ROOT="/api/automation"
def fixture():
    d=document()
    d["nodes"]=d["nodes"][:2]
    d["edges"]=d["edges"][:1]
    d["nodes"][1]["config"]["agent_id"]="ventes"
    def add(nid,kind,config,source="start",out="event",inp="trigger"):
        d["nodes"].append({"id":nid,"type":kind,"type_version":1,"config":config,"position":{"x":0,"y":0}})
        d["edges"].append({"from":source,"output":out,"to":nid,"input":inp})
    add("deliver","internal.deliverable",{"title":"Fictif"},"research","result","document")
    add("render","studio.render",{"project_id":"fixture_project"})
    add("cloud","cloud.generate",{"model_id":"fixture_video","prompt":"Fictif"})
    return d

def envelope(rid,action="core.mission",node="research",source=None):
    return {"schema_version":1,"mode":"simulation","run_id":rid,"node_id":node,
            "action":action,"source_id":source}

class BusinessExchangeTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/"automation.db"
        self.repo=Repository(self.path)
        self.engine=Engine(self.path)
        self.wid=self.repo.create(fixture(),author="owner")
        self.x=BusinessExchange(self.path)

    def start(self,key="first",**kw):
        return self.engine.start(self.wid,version=1,request_key=key,mode="simulation",**kw)

    def finish(self,key="first"):
        rid=self.start(key)
        self.assertEqual(self.engine.run_until_blocked(rid),"succeeded")
        return rid

    def test_six_adapters_and_persistence(self):
        rid=self.finish()
        before=self.engine.get(rid)
        rows=[]
        for action,node in (("core.mission","research"),("core.deliverable","deliver"),
                            ("studio.render","render"),("cloud.generate","cloud"),("commerce.dossier","research")):
            rows.append(self.x.submit(envelope(rid,action,node)))
        media=self.x.submit(envelope(rid,"studio.media_reference","cloud",rows[3]["id"]))
        self.assertEqual(media["reference"]["source_reference"],rows[3]["reference"]["id"])
        self.assertFalse(media["reference"]["verified_bytes"])
        self.assertFalse(rows[-1]["reference"]["contact_permitted"])
        self.assertEqual(rows[-1]["reference"]["opposition"],"unknown")
        self.assertEqual(len(contract_catalogue()),6)
        for row in rows+[media]:
            self.assertEqual(row["version"],1)
            self.assertFalse(row["authorization"])
            self.assertFalse(row["external_effect"])
            self.assertEqual(row["real_cost_microusd"],0)
            self.assertFalse(row["reference"]["exists_in_real_module"])
            self.assertEqual(BusinessExchange(self.path).get(row["id"]),row)
        self.assertEqual(self.engine.get(rid),before)
        self.assertEqual(len(self.x.list(rid)["items"]),6)
        self.assertNotIn("SIMULATION:",str(rows))
        self.assertNotIn("fixture_project",str(rows))

    def test_closed_contract_and_default_deny(self):
        rid=self.finish()
        base=envelope(rid)
        for changes in ({"schema_version":True},{"schema_version":2},{"action":"shell"},
                        {"node_id":"../file"},{"source_id":"x"},{"url":"https://example.invalid"},
                        {"run_id":[]},{"action":[]},{"action":"studio.render"}):
            with self.subTest(changes=changes),self.assertRaises(InvalidWorkflow):
                self.x.submit(dict(base,**changes))
        with self.assertRaises(PermissionError):
            self.x.submit(dict(base,mode="real"))
        with self.assertRaises(NotFound):
            self.x.submit(dict(base,run_id="missing"))
        self.assertEqual(self.x.list()["items"],[])

    def test_unfinished_and_protected_runs_denied(self):
        rid=self.start()
        with self.assertRaises(Conflict):
            self.x.submit(envelope(rid))
        self.engine.cancel(rid)
        with self.assertRaises(Conflict):
            self.x.submit(envelope(rid))
        hidden=self.start("hidden",fixture_approval=True)
        self.engine.run_until_blocked(hidden)
        with self.assertRaises(NotFound):
            self.x.submit(envelope(hidden))
        guarded=self.start("guarded",mock_scope={"actor":"operator","activity":"a","team":"t","agent":"pdg"})
        with self.assertRaises(NotFound):
            self.x.submit(envelope(guarded))
        self.assertEqual(self.x.list()["items"],[])

    def test_reference_scope_and_version_binding(self):
        a=self.finish()
        cloud=self.x.submit(envelope(a,"cloud.generate","cloud"))
        b=self.finish("second")
        with self.assertRaises(NotFound):
            self.x.submit(envelope(b,"studio.media_reference","cloud",cloud["id"]))
        mission=self.x.submit(envelope(a))
        with self.assertRaises(NotFound):
            self.x.submit(envelope(a,"studio.media_reference","cloud",mission["id"]))
        with self.assertRaises(NotFound):
            self.x.submit(envelope(a,"studio.media_reference","cloud","0"*64))
        revised=fixture()
        revised["name"]="changed"
        self.repo.save(self.wid,revised,expected_version=1,author="owner")
        self.assertEqual(self.x.submit(envelope(a,"cloud.generate","cloud")),cloud)
        self.assertEqual(self.x.get(cloud["id"])["version"],1)

    def test_fixture_project_model_and_commercial_role_only(self):
        d=fixture()
        d["nodes"][1]["config"]["agent_id"]="recherche"
        next(n for n in d["nodes"] if n["id"]=="render")["config"]["project_id"]="real_id"
        next(n for n in d["nodes"] if n["id"]=="cloud")["config"]["model_id"]="real_model"
        wid=self.repo.create(d,author="owner")
        rid=self.engine.start(wid,version=1,request_key="other",mode="simulation")
        self.engine.run_until_blocked(rid)
        for action,node in (("studio.render","render"),("cloud.generate","cloud"),("commerce.dossier","research")):
            with self.assertRaises(PermissionError):
                self.x.submit(envelope(rid,action,node))
        self.assertEqual(self.x.list()["items"],[])

    def test_process_replay_and_immutable_sql(self):
        rid=self.finish()
        script="""
import sys
from ai_studio.automation.business_exchange import BusinessExchange
r=BusinessExchange(sys.argv[1]).submit({'schema_version':1,'mode':'simulation','run_id':sys.argv[2],
    'node_id':'research','action':'core.mission','source_id':None})
print(r['id'],flush=True)
"""
        ps=[]
        try:
            for _ in range(4):
                ps.append(subprocess.Popen([sys.executable,"-c",script,str(self.path),rid],
                    stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True))
            result=[]
            for p in ps:
                out,err=p.communicate(timeout=30)
                self.assertEqual(p.returncode,0,err)
                result.append(out.strip())
            self.assertEqual(len(set(result)),1)
            self.assertEqual(len(self.x.list()["items"]),1)
        finally:
            for p in ps:
                if p.poll() is None:
                    p.kill();p.communicate()
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute("PRAGMA recursive_triggers=OFF")
            for sql in ("UPDATE automation_business_exchanges SET digest='bad'",
                        "DELETE FROM automation_business_exchanges",
                        "INSERT OR REPLACE INTO automation_business_exchanges SELECT * FROM automation_business_exchanges"):
                with self.assertRaises(sqlite3.IntegrityError):
                    db.execute(sql)

    def test_rollback_and_migration_v7(self):
        rid=self.finish()
        before=self.engine.get(rid)
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute("DROP TABLE automation_connector_receipts")
            db.execute("DROP TABLE automation_template_instances")
            db.execute("DROP TABLE automation_template_versions")
            db.execute("DROP TABLE automation_design_decisions")
            db.execute("DROP TABLE automation_design_proposals")
            db.execute("DROP TABLE automation_business_exchanges")
            db.execute("PRAGMA user_version=7")
        self.x=BusinessExchange(self.path)
        self.assertEqual(self.engine.get(rid),before)
        with patch.object(self.x,"_receipt",side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.x.submit(envelope(rid))
        self.assertEqual(self.x.list()["items"],[])
        row=self.x.submit(envelope(rid))
        self.assertEqual(self.x.submit(envelope(rid)),row)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0],10)

class BusinessExchangeHttpTest(ServerBase):
    def post_auto(self,path,body,headers=None,session=True):
        h={"X-AI-Studio":"1","Origin":f"http://127.0.0.1:{self.port}"}
        h.update(headers or {})
        return self.req("POST",ROOT+path,body,h,session=session)

    def test_api_security_and_replay(self):
        wid=self.post_auto("/workflows",{"document":fixture()})[1]["workflow_id"]
        engine=Engine(storage(self.cfg))
        rid=engine.start(wid,version=1,request_key="api",mode="simulation")
        engine.run_until_blocked(rid)
        body=envelope(rid)
        path="/business-exchanges"
        self.assertEqual(self.req("GET",ROOT+path,session=False)[0],401)
        self.assertEqual(self.req("GET",ROOT+path,headers={"Sec-Fetch-Site":"cross-site"})[0],403)
        self.assertEqual(self.post_auto(path,body,session=False)[0],401)
        self.assertEqual(self.post_auto(path,body,{"Origin":"http://evil.example"})[0],403)
        self.assertEqual(self.post_auto(path,dict(body,mode="real"))[0],403)
        self.assertEqual(self.post_auto(path,dict(body,reference="other"))[0],400)
        with ThreadPoolExecutor(max_workers=4) as pool:
            result=list(pool.map(lambda _:self.post_auto(path,body),range(4)))
        self.assertEqual([x[0] for x in result],[200]*4)
        self.assertEqual(len({x[1]["id"] for x in result}),1)
        row=result[0][1]
        self.assertEqual(self.req("GET",ROOT+path+"/"+row["id"])[1],row)
        self.assertEqual(self.req("GET",ROOT+path+"?run="+rid)[1]["items"],[row])
        self.assertEqual(self.req("GET",ROOT+path+"?offset=-1")[0],400)
        self.assertEqual(self.req("GET",ROOT+path+"?run="+rid+"&run=other")[0],400)
        self.assertEqual(self.req("GET",ROOT+path+"/catalogue")[1]["authorization"],False)
        self.assertEqual(self.post_auto(path+"/execute",body)[0],404)
