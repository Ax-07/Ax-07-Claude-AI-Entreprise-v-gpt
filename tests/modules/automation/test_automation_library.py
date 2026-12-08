"""K: disabled template versions and offline connector rehearsal."""
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from ai_studio.automation.library import Library, catalogue
from ai_studio.automation.connectors import Connectors, catalogue as connectors
from ai_studio.automation.business_exchange import BusinessExchange
from ai_studio.automation.engine import Engine
from ai_studio.automation.http_api import storage
from ai_studio.automation.validation import InvalidWorkflow, canonical
from ai_studio.automation.workflows import Repository, Conflict, NotFound, ExchangeDisabled
from test_automation_business_exchange import fixture, envelope
from test_server import ServerBase

ROOT="/api/automation"
def values(name="Fictif",duration=300):
    return {"name":name,"duration_seconds":duration}

def template(recipe="research"):
    return {"schema_version":1,"enabled":False,"recipe":recipe,"defaults":values()}

def instance(preview,key="instance",params=None):
    return {"mode":"simulation","request_key":key,"parameters":params or values(),
            "preview_digest":preview["preview_digest"],"confirmed":True}

def connector(source,kind="fixture.github",action="preview_issue"):
    return {"schema_version":1,"contract_version":1,"mode":"simulation","connector":kind,
            "action":action,"source_id":source,"confirmed":True}

def sources(path):
    repo=Repository(path)
    wid=repo.create(fixture(),author="owner")
    engine=Engine(path)
    rid=engine.start(wid,version=1,request_key=wid,mode="simulation")
    if engine.run_until_blocked(rid)!="succeeded":
        raise AssertionError("fixture must finish")
    ex=BusinessExchange(path)
    result={action:ex.submit(envelope(rid,action,node)) for action,node in (
        ("core.mission","research"),("core.deliverable","deliver"),
        ("commerce.dossier","research"),("cloud.generate","cloud"))}
    result["studio.media_reference"]=ex.submit(envelope(rid,"studio.media_reference","cloud",result["cloud.generate"]["id"]))
    return result

class LibraryTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/"automation.db"
        self.lib=Library(self.path)
        self.repo=self.lib.repo

    def save(self,tid="t",rev=0,doc=None):
        return self.lib.save(tid,rev,doc or template(),mode="simulation")

    def preview(self,tid="t",rev=1,params=None):
        return self.lib.preview(tid,rev,params or values(),mode="simulation")

    def counts(self):
        with closing(sqlite3.connect(self.path)) as db:
            return tuple(db.execute("SELECT COUNT(*) FROM "+t).fetchone()[0] for t in
                         ("automation_workflows","automation_runs","automation_template_instances"))

    def test_recipes_preview_and_explicit_instantiation(self):
        for i,recipe in enumerate(catalogue()["recipes"]):
            tid="t"+str(i)
            self.save(tid,doc=template(recipe))
            params=values("Recette "+recipe,120)
            p=self.preview(tid,params=params)
            self.assertFalse(p["document"]["enabled"])
            self.assertEqual(p["document"]["autonomy"],1)
            self.assertEqual(p["document"]["limits"]["max_duration_seconds"],120)
            self.assertEqual(p["document"]["name"],params["name"])
            self.assertFalse(p["authorization"])
            self.assertEqual(p["real_cost_microusd"],0)
            self.assertTrue(all(v==0 for k,v in p["document"]["budget"].items() if k!="currency"))
            self.assertEqual(self.counts(),(i,0,i))
            body=instance(p,"request"+str(i),params)
            row=self.lib.instantiate(tid,1,body)
            self.assertEqual(self.repo.get(row["workflow_id"])["document"],p["document"])
            self.assertEqual(Library(self.path).instantiate(tid,1,body),row)
        self.assertEqual(self.counts(),(4,0,4))

    def test_versions_duplicate_and_stale_preview(self):
        old=self.save()
        p=self.preview()
        doc=template("video")
        self.save(rev=1,doc=doc)
        self.assertEqual(self.lib.get("t",1)["document"],old["document"])
        self.assertEqual([x["revision"] for x in self.lib.history("t")["items"]],[2,1])
        with self.assertRaises(Conflict):
            self.save(rev=1)
        with self.assertRaises(Conflict):
            self.lib.duplicate("t",1,"copy",mode="simulation")
        with self.assertRaises(Conflict):
            self.lib.instantiate("t",1,instance(p))
        duplicate=self.lib.duplicate("t",2,"copy",mode="simulation")
        self.assertEqual(duplicate["document"],doc)
        with self.assertRaises(Conflict):
            self.lib.duplicate("t",2,"copy",mode="simulation")
        self.assertEqual(len(self.lib.list()["items"]),2)
        self.assertEqual(self.counts(),(0,0,0))

    def test_strict_fields_and_confirmation(self):
        for change in ({"enabled":True},{"enabled":0},{"schema_version":True},{"recipe":"shell"},
                       {"recipe":[]},{"permissions":["admin"]},{"defaults":values(duration=True)},
                       {"defaults":values(duration=901)},{"defaults":{"name":"x","duration_seconds":3,"budget":1}}):
            with self.subTest(change=change),self.assertRaises(InvalidWorkflow):
                self.save(doc=dict(template(),**change))
        with self.assertRaises(PermissionError):
            self.lib.save("t",0,template(),mode="real")
        self.save()
        p=self.preview()
        for change in ({"confirmed":False},{"confirmed":1},{"mode":"real"}):
            with self.assertRaises(PermissionError):
                self.lib.instantiate("t",1,dict(instance(p),**change))
        with self.assertRaises(Conflict):
            self.lib.instantiate("t",1,dict(instance(p),preview_digest="0"*64))
        with self.assertRaises(Conflict):
            self.lib.instantiate("t",1,dict(instance(p),parameters=values("Autre")))
        self.assertEqual(self.counts(),(0,0,0))
        result=self.lib.instantiate("t",1,instance(p))
        self.save(rev=1)
        self.assertEqual(self.lib.instantiate("t",1,instance(p)),result)
        with self.assertRaises(Conflict):
            self.lib.instantiate("t",2,instance(self.preview(rev=2)))
        self.assertEqual(self.counts(),(1,0,1))

    def test_exchange_disabled_and_strict_import(self):
        self.save()
        with self.assertRaises(ExchangeDisabled):
            self.lib.export_json("t",1,mode="simulation")
        with self.assertRaises(ExchangeDisabled):
            self.lib.import_json("copy",b"{}",mode="simulation")
        lib=Library(self.path,exchange_enabled=True)
        raw=lib.export_json("t",1,mode="simulation")
        self.assertEqual(lib.import_json("copy",raw,mode="simulation")["document"],template())
        for data in (b'{"exchange_version":1,"exchange_version":1,"template":{}}',
                     canonical({"exchange_version":True,"template":template()}),
                     canonical({"exchange_version":1,"template":dict(template(),enabled=True)}),
                     canonical({"exchange_version":1,"template":template(),"author":"owner"}),
                     b'\xff',b' '*100001):
            with self.assertRaises(InvalidWorkflow):
                lib.import_json("invalid",data,mode="simulation")
        self.assertEqual(len(lib.list()["items"]),2)

    def test_interprocess_instance_replay(self):
        self.save()
        p=self.preview()
        script="""
import sys
from ai_studio.automation.library import Library
row=Library(sys.argv[1]).instantiate('t',1,{'mode':'simulation','request_key':'instance',
 'parameters':{'name':'Fictif','duration_seconds':300},'preview_digest':sys.argv[2],'confirmed':True})
print(row['workflow_id'],flush=True)
"""
        ps=[]
        try:
            for _ in range(4):
                ps.append(subprocess.Popen([sys.executable,"-c",script,str(self.path),p["preview_digest"]],
                    stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True))
            result=[]
            for proc in ps:
                out,err=proc.communicate(timeout=30)
                self.assertEqual(proc.returncode,0,err)
                result.append(out.strip())
            self.assertEqual(len(set(result)),1)
            self.assertEqual(self.counts(),(1,0,1))
        finally:
            for proc in ps:
                if proc.poll() is None:
                    proc.kill();proc.communicate()

    def test_rollback_and_migration(self):
        wid=self.repo.create(fixture(),author="owner")
        before=self.repo.get(wid)
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute("DROP TABLE automation_connector_receipts")
            db.execute("DROP TABLE automation_template_instances")
            db.execute("DROP TABLE automation_template_versions")
            db.execute("PRAGMA user_version=9")
        self.lib=Library(self.path)
        self.assertEqual(self.repo.get(wid),before)
        self.save()
        p=self.preview()
        with patch("ai_studio.automation.library.now",side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.lib.instantiate("t",1,instance(p))
        self.assertEqual(self.counts(),(1,0,0))
        self.lib.instantiate("t",1,instance(p))
        with closing(sqlite3.connect(self.path)) as db,db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0],10)
            db.execute("PRAGMA recursive_triggers=OFF")
            for table in ("automation_template_versions","automation_template_instances"):
                for sql in ("UPDATE "+table+" SET digest='bad'","DELETE FROM "+table,
                            "INSERT OR REPLACE INTO "+table+" SELECT * FROM "+table):
                    with self.assertRaises(sqlite3.IntegrityError):
                        db.execute(sql)

    def test_concurrent_revision_cas(self):
        self.save()
        def save(i):
            try:
                Library(self.path).save("t",1,dict(template(),defaults=values(str(i))),mode="simulation")
                return "saved"
            except Conflict:
                return "conflict"
        with ThreadPoolExecutor(max_workers=4) as pool:
            result=list(pool.map(save,range(4)))
        self.assertEqual(result.count("saved"),1)
        self.assertEqual(result.count("conflict"),3)

class ConnectorTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/"automation.db"
        self.sources=sources(self.path)
        self.c=Connectors(self.path)

    def test_four_closed_adapters(self):
        for spec in connectors()["connectors"]:
            source=self.sources[spec["source_action"]]
            req=connector(source["id"],spec["id"],spec["action"])
            row=self.c.submit(req)
            self.assertEqual(row["source_digest"],source["receipt_digest"])
            self.assertEqual(row["reference"]["source_reference"],source["reference"]["id"])
            self.assertEqual(row["run_id"],source["run_id"])
            self.assertFalse(row["authorization"])
            self.assertFalse(row["external_effect"])
            self.assertEqual(row["real_cost_microusd"],0)
            self.assertFalse(row["reference"]["verified_bytes"])
            self.assertFalse(spec["enabled"])
            self.assertEqual(spec["authentication"],"none_fixture")
            self.assertEqual(Connectors(self.path).get(row["id"]),row)
            self.assertEqual(self.c.submit(req),row)
        self.assertEqual(len(self.c.list()["items"]),4)

    def test_wrong_source_and_injection_denied(self):
        base=connector(self.sources["core.mission"]["id"])
        for change in ({"connector":"github"},{"connector":[]},{"action":"send"},
                       {"contract_version":True},{"contract_version":2},{"schema_version":2},
                       {"source_id":"../path"},{"url":"https://example.invalid"},{"token":"fake"}):
            with self.subTest(change=change),self.assertRaises(InvalidWorkflow):
                self.c.submit(dict(base,**change))
        with self.assertRaises(NotFound):
            self.c.submit(dict(base,source_id=self.sources["commerce.dossier"]["id"]))
        with self.assertRaises(NotFound):
            self.c.submit(dict(base,source_id="0"*64))
        for change in ({"confirmed":False},{"mode":"real"}):
            with self.assertRaises(PermissionError):
                self.c.submit(dict(base,**change))
        self.assertEqual(self.c.list()["items"],[])

    def test_concurrent_replay_and_immutable_sql(self):
        req=connector(self.sources["core.mission"]["id"])
        with ThreadPoolExecutor(max_workers=4) as pool:
            rows=list(pool.map(lambda _:Connectors(self.path).submit(req),range(4)))
        self.assertEqual(len({r["id"] for r in rows}),1)
        self.assertEqual(len(self.c.list()["items"]),1)
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute("PRAGMA recursive_triggers=OFF")
            for sql in ("UPDATE automation_connector_receipts SET digest='bad'",
                        "DELETE FROM automation_connector_receipts",
                        "INSERT OR REPLACE INTO automation_connector_receipts SELECT * FROM automation_connector_receipts"):
                with self.assertRaises(sqlite3.IntegrityError):
                    db.execute(sql)

class LibraryHttpTest(ServerBase):
    def post_auto(self,path,body,headers=None,session=True):
        h={"X-AI-Studio":"1","Origin":f"http://127.0.0.1:{self.port}"}
        h.update(headers or {})
        return self.req("POST",ROOT+path,body,h,session=session)

    def test_template_api_security_and_concurrency(self):
        path="/templates"
        body={"mode":"simulation","template_id":"t","expected_revision":0,"document":template()}
        self.assertEqual(self.req("GET",ROOT+path,session=False)[0],401)
        self.assertEqual(self.post_auto(path+"/save",body,session=False)[0],401)
        self.assertEqual(self.post_auto(path+"/save",body,{"Origin":"http://evil.example"})[0],403)
        self.assertEqual(self.post_auto(path+"/save",body,{"X-AI-Studio":"0"})[0],403)
        self.assertEqual(self.post_auto(path+"/save",dict(body,mode="real"))[0],403)
        self.assertEqual(self.post_auto(path+"/save",body)[0],200)
        self.assertEqual(self.post_auto(path+"/save",body)[0],409)
        v=path+"/t/versions/1"
        p=self.post_auto(v+"/preview",{"mode":"simulation","parameters":values()})[1]
        self.assertEqual(self.post_auto(v+"/instantiate",dict(instance(p),confirmed=False))[0],403)
        self.assertEqual(self.post_auto(v+"/export",{"mode":"simulation"})[0],403)
        imp={"mode":"simulation","template_id":"copy","exchange_json":'{"exchange_version":1,"exchange_version":1,"template":{}}'}
        self.assertEqual(self.post_auto(path+"/import",imp)[0],403)
        self.cfg.data["automation"]={"exchange_enabled":"true"}
        self.assertEqual(self.post_auto(v+"/export",{"mode":"simulation"})[0],403)
        self.cfg.data["automation"]={"exchange_enabled":True}
        self.assertEqual(self.post_auto(path+"/import",imp)[0],400)
        exported=self.post_auto(v+"/export",{"mode":"simulation"})[1]
        self.assertEqual(self.post_auto(path+"/import",dict(imp,exchange_json=canonical(exported).decode()))[0],200)
        with ThreadPoolExecutor(max_workers=4) as pool:
            rows=list(pool.map(lambda _:self.post_auto(v+"/instantiate",instance(p)),range(4)))
        self.assertEqual([r[0] for r in rows],[200]*4)
        self.assertEqual(len({r[1]["workflow_id"] for r in rows}),1)
        self.assertEqual(len(self.req("GET",ROOT)[1]["workflows"]["items"]),1)
        self.assertEqual(self.req("GET",ROOT+path+"?offset=-1")[0],400)
        self.assertEqual(self.post_auto(v+"/execute",{})[0],404)

    def test_connector_api_security_and_replay(self):
        source=sources(storage(self.cfg))["core.mission"]["id"]
        base="/connectors/receipts"
        req=connector(source)
        self.assertEqual(self.req("GET",ROOT+base,session=False)[0],401)
        self.assertEqual(self.req("GET",ROOT+base,headers={"Sec-Fetch-Site":"cross-site"})[0],403)
        self.assertEqual(self.post_auto(base,req,{"Origin":"http://evil.example"})[0],403)
        self.assertEqual(self.post_auto(base,dict(req,mode="real"))[0],403)
        self.assertEqual(self.post_auto(base,dict(req,confirmed=False))[0],403)
        st,row,_=self.post_auto(base,req)
        self.assertEqual(st,200,row)
        self.assertEqual(self.post_auto(base,req)[1],row)
        self.assertEqual(self.req("GET",ROOT+base+"/"+row["id"])[1],row)
        self.assertEqual(self.req("GET",ROOT+base)[1]["items"],[row])
        self.assertEqual(self.post_auto("/connectors/oauth",{})[0],404)
        self.assertEqual(self.post_auto("/connectors/webhook",{})[0],404)
