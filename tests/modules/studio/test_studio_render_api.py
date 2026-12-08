"""API d'export : propriétaire, révision, annulation et absence de lancement HTTP."""
import io
from unittest.mock import patch
from ai_studio.studio import media
from ai_studio.studio.repository import Store, uid
from test_server import ServerBase


class RenderApiTest(ServerBase):
    def post(self, path, body):
        return self.req("POST", path, body, {"X-AI-Studio": "1", "Origin": f"http://127.0.0.1:{self.port}"})

    def test_export_queue_access_and_cancel(self):
        store=Store(self.cfg)
        with patch.object(media,"probe",return_value=("audio",240000,None,None,"pcm_s16le")):
            asset=media.import_stream(self.cfg,store,io.BytesIO(b"fake"),"synthetic.wav",4)
        p=store.create("Montage")
        p["document"]["asset_ids"]=[asset["id"]]
        p["document"]["tracks"]=[{"id":uid(),"type":"audio","name":"Audio","locked":False,
            "muted":False,"hidden":False,"clips":[{"id":uid(),"asset_id":asset["id"],"start":0,
            "source_in":0,"duration":240000}]}]
        p=store.change(p["id"],1,"save",p["document"])
        path="/api/studio-edit/exports"
        data={"project_id":p["id"],"expected_revision":2,"profile":"draft"}
        self.assertEqual(self.req("GET",path,session=False)[0],401)
        self.assertEqual(self.req("POST",path,data)[0],403)
        self.assertEqual(self.post(path,{**data,"expected_revision":1})[0],409)
        self.assertEqual(self.post(path,{**data,"profile":"invalid"})[0],400)
        self.assertEqual(self.post(path,{**data,"command":"forbidden"})[0],400)
        code,job,_=self.post(path,data)
        self.assertEqual(code,201)
        self.assertEqual(job["status"],"queued")
        self.assertNotIn("plan",job)
        self.assertEqual(self.req("GET",path+"?project="+p["id"])[1],[job])
        jid=job["id"]
        self.assertEqual(self.req("GET",path+"/"+jid)[1],job)
        self.assertEqual(self.post(path+"/"+jid+"/run",{})[0],404)
        self.assertEqual(self.req("POST",path+"/"+jid+"/cancel",{},session=False)[0],401)
        self.assertEqual(self.post(path+"/"+jid+"/cancel",{})[1]["status"],"cancelled")
        self.assertEqual(store.get(p["id"]),p)

    def test_download_verified_export(self):
        import hashlib
        from ai_studio.studio.render.jobs import Queue
        store = Store(self.cfg)
        p = store.create("Montage")
        p["document"]["schema_version"] = 2
        p["document"]["tracks"] = [{"id": uid(), "type": "text", "name": "Texte",
            "locked": False, "muted": False, "hidden": False, "clips": [
                {"id": uid(), "asset_id": None, "start": 0, "source_in": 0,
                 "duration": 240000, "text": "Fixture"}]}]
        p = store.change(p["id"], 1, "save", p["document"])
        queue = Queue(store)
        job = queue.enqueue(p["id"], 2, "draft")
        jid = job["id"]
        path = "/api/studio-edit/exports/" + jid + "/download"
        self.assertEqual(self.req("GET", path, session=False)[0], 401)
        self.assertEqual(self.req("GET", path)[0], 400)
        queue.claim()
        folder = queue.root / jid
        folder.mkdir()
        output = folder / "result.mp4"
        data = b"synthetic-output-fixture"
        output.write_bytes(data)
        queue.finish(jid, result={"filename": jid + "/result.mp4", "size": len(data),
                                  "sha256": hashlib.sha256(data).hexdigest(),
                                  "duration": 1, "width": 852, "height": 480,
                                  "fps_num": 30, "fps_den": 1})
        self.assertEqual(self.req("GET", path, headers={"Sec-Fetch-Site": "cross-site"})[0], 403)
        code, body, response = self.req("GET", path)
        self.assertEqual((code, body), (200, data.decode()))
        self.assertIn("attachment", response.getheader("Content-Disposition"))
        self.assertEqual(response.getheader("Content-Type"), "video/mp4")
        output.write_bytes(b"x" * len(data))
        self.assertEqual(self.req("GET", path)[0], 409)
        output.unlink()
        self.assertEqual(self.req("GET", path)[0], 404)
