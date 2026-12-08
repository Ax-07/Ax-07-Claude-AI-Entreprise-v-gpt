from test_server import ServerBase


class StudioApiTest(ServerBase):
    def post(self, path, body):
        return self.req("POST", path, body, {"X-AI-Studio": "1", "Origin": f"http://127.0.0.1:{self.port}"})

    def test_owner_only_and_conflict(self):
        path = "/api/studio-edit/projects"
        self.assertEqual(self.req("GET", path, session=False)[0], 401)
        self.assertEqual(self.req("POST", path, {"name":"A","preset":"16:9"})[0], 403)
        self.assertEqual(self.req("POST", path, {"name":"A","preset":"16:9"}, {"X-AI-Studio":"1"})[0],403)
        self.assertEqual(self.req("POST", path, {"name":"A","preset":"16:9"},
                                  {"X-AI-Studio":"1","Origin":"https://other.invalid"})[0],403)
        code, p, _ = self.post(path, {"name":"A","preset":"16:9"})
        self.assertEqual(code,201)
        p["document"]["name"] = "B"
        save = path+"/"+p["id"]+"/save"
        self.assertEqual(self.post(save,{"expected_revision":1,"document":p["document"]})[0],200)
        self.assertEqual(self.post(save,{"expected_revision":1,"document":p["document"]})[0],409)
        self.assertEqual(self.req("GET",path+"/"+p["id"])[1]["document"]["name"],"B")
        self.assertEqual(self.req("GET",path+"/"+"0"*32)[0],404)
        self.assertEqual(self.req("GET","/api/studio")[0],200)

    def test_legacy_requires_approval_and_upload_rejects_json(self):
        self.assertEqual(self.post("/api/studio-edit/assets/legacy",{"id":999})[0],400)
        self.assertEqual(self.post("/api/studio-edit/assets/upload?name=x.wav",{})[0],400)
        self.assertEqual(self.req("GET","/api/studio-edit/assets")[1],[])


    def test_license_requires_current_value_and_owner(self):
        import io
        from unittest.mock import patch
        from ai_studio.studio import media
        from ai_studio.studio.repository import Store
        with patch.object(media, "probe", return_value=("audio", 240000, None, None, "pcm_s16le")):
            a = media.import_stream(self.cfg, Store(self.cfg), io.BytesIO(b"x"), "x.wav", 1)
        path = "/api/studio-edit/assets/"+a["id"]+"/license"
        doc = {**a["license"], "status":"licensed", "reference":"Contrat fictif"}
        payload = {"expected":a["license"], "document":doc}
        self.assertEqual(self.req("POST", path, payload, {"X-AI-Studio":"1"}, session=False)[0],401)
        self.assertEqual(self.post(path,payload)[0],200)
        self.assertEqual(self.post(path,payload)[0],409)
        self.assertEqual(self.req("GET","/api/studio-edit/assets")[1][0]["license"],doc)
