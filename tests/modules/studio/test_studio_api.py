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

    def test_native_preview_route_owner_and_origin(self):
        from unittest.mock import patch
        from ai_studio.studio import native_monitor
        path="/api/studio-edit/native-monitor/"+"a"*32+"/preview"
        data={"position":0,"expected_revision":1,"clip":"b"*32,"values":{"x":10}}
        with patch.object(native_monitor,"preview",side_effect=lambda handler,store,sid,body:handler._send(200,body)) as call:
            self.assertEqual(self.req("POST",path,data,session=False)[0],401)
            self.assertEqual(self.req("POST",path,data,{"X-AI-Studio":"1","Origin":"https://other.invalid"})[0],403)
            self.assertEqual(self.post(path,data)[0],200)
            self.assertEqual(call.call_count,1)

    def test_native_preview_contract(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from ai_studio.studio import native_monitor as nm, project_player as player
        from ai_studio.studio.models import StudioError, Conflict
        sid,cid,pid="a"*32,"b"*32,"c"*32
        layout={"width":2,"height":2,"total":30,"dynamic":True,"clips":[{"id":cid,"start":0,"duration":30,"native_rotation":True}]}
        box=player.Mailbox(memory=True)
        box.ready(layout)
        track={"locked":False,"hidden":False,"clips":[{"id":cid}]}
        current=SimpleNamespace(id=sid,project=pid,revision=1,stale=False,box=box,target=0,alive=lambda:True,snapshot={"document":{"tracks":[track]}})
        handler=SimpleNamespace(server=SimpleNamespace(server_port=1))
        store=SimpleNamespace(cfg=self.cfg)
        data={"position":0,"expected_revision":1,"clip":cid,"values":{"rotation":30}}
        original=box.request_preview
        def request(pos,override):
            serial=original(pos,override)
            box.deliver_preview(box.preview_pending,b"x"*12,(1,1))
            return serial
        with patch.object(nm,"owner",return_value="token"),patch.object(nm,"available",return_value=True),patch.object(nm.auth,"browser_valid",return_value=True),patch.object(nm,"_current",return_value=current),patch.object(box,"request_preview",side_effect=request),patch.object(nm,"_send_rgb") as send:
            nm.preview(handler,store,sid,data)
            self.assertEqual(send.call_args.kwargs,{"preview":True})
            self.assertEqual(send.call_args.args[1],b"x"*12)
            self.assertIsNone(box.view()[3])
            with self.assertRaises(Conflict):
                nm.preview(handler,store,sid,{**data,"expected_revision":2})
            track["locked"]=True
            with self.assertRaises(StudioError):
                nm.preview(handler,store,sid,data)
            track["locked"]=False
            with self.assertRaises(StudioError):
                nm.preview(handler,store,sid,{**data,"values":{"scale":0}})
            self.assertEqual(send.call_count,1)
