"""H1 : routes authentifiées et approbation séparée, sans fournisseur réseau."""
import io
import http.client
from unittest.mock import patch
from ai_studio.studio import media
from ai_studio.studio.models import TICKS
from ai_studio.studio.repository import Store
from test_studio_templates import grant
from test_server import ServerBase


class ArrangementApiTest(ServerBase):
    def post(self, path, body):
        return self.req("POST", path, body, {"X-AI-Studio": "1", "Origin": f"http://127.0.0.1:{self.port}"})

    def test_arrangement_http(self):
        store=Store(self.cfg)
        with patch.object(media,"probe",return_value=("audio",2*TICKS,None,None,"pcm_s16le")):
            a=media.import_stream(self.cfg,store,io.BytesIO(b"fiction"),"h.wav",7)
        grant(store,a)
        p=store.create("H API")
        url="/api/studio-edit/arrangements/"+p["id"]
        data={"expected_revision":1,"brief":"Fictif","duration_ticks":TICKS,"asset_ids":[a["id"]]}
        self.assertEqual(self.req("GET",url,session=False)[0],401)
        self.assertEqual(self.req("POST",url,data)[0],403)
        self.assertEqual(self.post(url,{**data,"provider":"network"})[0],400)
        self.assertEqual(self.post(url,{**data,"expected_revision":2})[0],409)
        code,proposal,_=self.post(url,data)
        self.assertEqual(code,201)
        path=url+"/"+proposal["id"]
        decision={"expected_revision":1,"digest":proposal["digest"]}
        self.assertEqual(self.req("GET",path)[1],proposal)
        self.assertEqual(self.post(path+"/apply",decision)[0],409)
        adjustment={**decision,"plan":{"schema":2,"operations":[]}}
        self.assertEqual(self.req("POST",path+"/revise",adjustment)[0],403)
        self.assertEqual(self.post(path+"/revise",adjustment)[0],400)
        self.assertEqual(self.post(path+"/revise",{**adjustment,"provider":"network"})[0],400)
        self.assertEqual(self.req("POST",path+"/approve",decision)[0],403)
        self.assertEqual(self.post(path+"/approve",{**decision,"approved":True})[0],400)
        self.assertEqual(self.post(path+"/approve",decision)[1]["status"],"approved")
        self.assertEqual(store.get(p["id"]),p)
        self.assertEqual(self.post(path+"/apply",decision)[1]["project"]["revision"],2)
        self.assertEqual(self.post(path+"/apply",decision)[0],409)
        self.assertEqual(self.req("GET",path)[1]["status"],"applied")
        self.assertEqual(self.req("GET",url+"/audit",session=False)[0],401)
        self.assertEqual(self.req("GET",url+"/audit")[1][0]["status"],"applied")
        self.assertEqual(self.post(url,{**data,"mode":"network"})[0],400)
        from ai_studio.auth import COOKIE, get_key
        connection=http.client.HTTPConnection("127.0.0.1",self.port,timeout=10)
        try:
            connection.request("POST",path+"/approve",
                               body='{"expected_revision":1,"expected_revision":2,"digest":"'+proposal["digest"]+'"}',
                               headers={"Cookie":f"{COOKIE}={get_key(self.cfg)}","X-AI-Studio":"1","Content-Type":"application/json"})
            response=connection.getresponse()
            self.assertEqual(response.status,400)
            response.read()
        finally:
            connection.close()
        self.assertEqual(store.get(p["id"])["revision"],2)
