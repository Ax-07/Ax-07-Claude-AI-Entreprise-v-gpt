"""API d'export : propriétaire, révision, annulation et absence de lancement HTTP."""
import io
from unittest.mock import patch
from ai_studio.studio import media
from ai_studio.studio.repository import Store, uid
from test_server import ServerBase


class RenderApiTest(ServerBase):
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
