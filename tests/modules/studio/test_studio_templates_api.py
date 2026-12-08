"""API G1 : session, anti-CSRF, contrat fermé, versions et création."""
from ai_studio.studio.repository import Store
from test_server import ServerBase


class TemplateApiTest(ServerBase):
    def post(self, path, body):
        return self.req("POST", path, body, {"X-AI-Studio": "1", "Origin": f"http://127.0.0.1:{self.port}"})

    def test_template_routes(self):
        store=Store(self.cfg)
        p=store.create("Source API")
        url="/api/studio-edit/templates"
        data={"project_id":p["id"],"expected_revision":1,"name":"Démo","category":"social"}
        self.assertEqual(self.req("GET",url,session=False)[0],401)
        self.assertEqual(self.req("POST",url,data)[0],403)
        self.assertEqual(self.post(url,{**data,"command":"bad"})[0],400)
        self.assertEqual(self.post(url,{**data,"expected_revision":2})[0],409)
        code,t,_=self.post(url,data)
        self.assertEqual(code,201)
        path=url+"/"+t["template_id"]
        self.assertEqual(self.req("GET",path+"/1")[1],t)
        self.assertEqual(self.req("GET",path+"/00")[0],400)
        self.assertEqual(self.req("GET",path+"/2")[0],404)
        self.assertEqual(self.post(path+"/versions",{**data,"expected_version":1})[0],201)
        self.assertEqual(self.post(path+"/versions",{**data,"expected_version":1})[0],409)
        self.assertEqual(self.post(path+"/1/instantiate",{"name":"Refus","parameters":{"path":"x"}})[0],400)
        code,result,_=self.post(path+"/1/instantiate",{"name":"Copie API","parameters":{}})
        self.assertEqual(code,201)
        self.assertNotEqual(result["id"],p["id"])
        self.assertEqual(result["revision"],1)
        self.assertEqual(self.post(path+"/1/duplicate",{"name":"Modèle dupliqué"})[0],201)
        self.assertEqual(self.post(path+"/1/render",{})[0],404)
        self.assertEqual(store.get(p["id"]),p)
