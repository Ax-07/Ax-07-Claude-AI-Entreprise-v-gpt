"""ComfyUI integration tests: no GPU, downloads, subprocess or network."""
from unittest.mock import patch
from test_server import ServerBase
from ai_studio import local_ai as ai, comfy_video as comfy, local_ai_worker as worker

GPU = "GPU-12345678-1234-1234-1234-123456789abc"
GPU2 = "GPU-22345678-1234-1234-1234-123456789abc"
HW = {"gpus":[{"uuid":GPU,"name":"NVIDIA GeForce RTX 3060","free_mib":11500,"temperature":48,"utilization":5},
              {"uuid":GPU2,"name":"NVIDIA GeForce RTX 3060 Ti","free_mib":2000,"temperature":46,"utilization":2}],
      "ram":{"available_mib":16000}, "error":"", "sampled_at":0}
PROBE = {"devices":[{"name":"cuda:0 NVIDIA GeForce RTX 3060 : cudaMallocAsync","type":"cuda"}]}


class LocalAITest(ServerBase):
    def test_profile_gpu(self):
        with patch.object(ai,"hardware",return_value=HW):
            code,data,_=self.post("/api/local-ai/profile",{"gpus":[GPU,GPU2],"port":8000})
        self.assertEqual(code,200)
        self.assertEqual(comfy.bound_gpu(data,HW,PROBE),GPU)
        with self.assertRaises(comfy.ComfyError):
            comfy.bound_gpu({**data,"gpus":[GPU2]},HW,PROBE)
        with self.assertRaises(comfy.ComfyError):
            comfy.bound_gpu(data,HW,{"devices":[{"name":"cuda:0 NVIDIA GeForce RTX 3060 Ti","type":"cuda"}]})
        for p in ({"strategy":"split"},{"port":80},{"port":"8188"},{"frames":121}):
            with self.assertRaises(ai.EngineError):
                ai.validate(p)

    def test_status_auth(self):
        with patch.object(ai,"hardware",return_value=HW):
            code,data,_=self.req("GET","/api/local-ai")
        self.assertEqual(code,200)
        self.assertEqual(data["backend"],"comfyui")
        self.assertEqual(data["jobs"],[])
        self.assertEqual(self.req("GET","/api/local-ai/probe",session=False)[0],401)
        self.assertEqual(self.req("POST","/api/local-ai/jobs",{"kind":"generate"})[0],403)

    def test_queue_and_unknown_lock(self):
        with patch.object(ai,"hardware",return_value=HW):
            ai.save_profile(self.cfg,{"gpus":[GPU]})
        make=lambda:ai.enqueue(self.cfg,{"kind":"generate","prompt":"Demo"},start=lambda cfg:None)["id"]
        a=make()
        with self.assertRaises(ai.EngineError):
            make()
        self.assertEqual(ai.claim(self.cfg)["id"],a)
        ai.update(self.cfg,a,state="unknown")
        self.assertIsNone(ai.claim(self.cfg))
        with self.assertRaises(ai.EngineError):
            make()
        with patch.object(comfy,"idle"):
            self.assertEqual(ai.reconcile(self.cfg,a),{"ok":True})
        b=make()
        self.assertEqual(ai.cancel(self.cfg,b),{"ok":True})

    def test_refuse_install_and_arbitrary_ports(self):
        for data in ({"kind":"install"},{"kind":"download"},{"kind":"shell"},{"kind":"generate","prompt":"demo"}):
            with self.assertRaises(ai.EngineError):
                ai.enqueue(self.cfg,data,start=lambda cfg:self.fail("must not start"))
        with self.assertRaises(comfy.ComfyError):
            comfy.request(80,"/system_stats")
        with patch.dict("os.environ",{"ELEVENLABS_API_KEY":"secret","OPENAI_API_KEY":"secret","HF_TOKEN":"secret"}):
            env=ai.child_env()
        self.assertNotIn("OPENAI_API_KEY",env)

    def test_graph_and_output(self):
        prefix="commandhq_123"
        graph=comfy.workflow(ai.DEFAULT,{"unet":"x","clip":"y","vae":"z"},"prompt","negative",42,prefix)
        self.assertEqual(graph["1"],{"class_type":"UNETLoader","inputs":{"unet_name":"x","weight_dtype":"default"}})
        self.assertEqual(graph["7"]["inputs"]["width"],640)
        self.assertEqual(graph["7"]["inputs"]["height"],352)
        self.assertEqual(graph["7"]["inputs"]["length"],49)
        self.assertEqual(graph["8"]["inputs"]["steps"],25)
        self.assertEqual(graph["8"]["inputs"]["sampler_name"],"euler")
        self.assertEqual(graph["7"]["class_type"],"Wan22ImageToVideoLatent")
        self.assertEqual(graph["7"]["inputs"]["batch_size"],1)
        self.assertEqual(graph["8"]["inputs"]["seed"],42)
        self.assertEqual(graph["11"]["inputs"]["format.codec"],"h264")
        ref={"filename":prefix+"_00001_.mp4","subfolder":"","type":"output"}
        self.assertEqual(comfy.video_ref({"outputs":{"11":{"images":[ref]}}},prefix),ref)
        for filename in ("../"+prefix+"_00001_.mp4","other.mp4"):
            with self.assertRaises(comfy.ComfyError):
                comfy.video_ref({"outputs":{"11":{"images":[{**ref,"filename":filename}]}}},prefix)

    def test_probe_existing_components(self):
        nodes={n:{"input":{"required":{}}} for n in comfy.CORE}
        for node,field,name in comfy.WEIGHTS.values():
            nodes[node]={"input":{"required":{field:[[name],{}]}}}
        with patch.object(comfy,"request",side_effect=[{"devices":PROBE["devices"]},nodes]):
            self.assertTrue(comfy.inspect(8000)["ready"])
        nodes.pop("UNETLoader")
        with patch.object(comfy,"request",side_effect=[{"devices":PROBE["devices"]},nodes]):
            self.assertFalse(comfy.inspect(8000)["ready"])


    def test_worker_success_and_no_resubmit_on_timeout(self):
        with patch.object(ai,"hardware",return_value=HW):
            ai.save_profile(self.cfg,{"gpus":[GPU]})
        def make():
            return ai.enqueue(self.cfg,{"kind":"generate","prompt":"Demo"},start=lambda cfg:None)["id"]
        jid=make()
        remote="12345678-1234-1234-1234-123456789abc"
        probe={**PROBE,"ready":True,"weights":{"unet":"u","clip":"c","vae":"v"},"codec_key":"format.codec"}
        calls=[]
        def req(port,path,payload=None,**kw):
            calls.append(path)
            if path=="/prompt":
                self.assertEqual(next(j for j in ai.jobs(self.cfg) if j["id"]==jid)["state"],"running")
                return {"prompt_id":remote}
            if path.startswith("/history/"):
                prefix=next(j for j in ai.jobs(self.cfg) if j["id"]==jid)["prefix"]
                return {remote:{"status":{"completed":True},"outputs":{"11":{"images":[{"filename":prefix+"_00001_.mp4","type":"output","subfolder":""}]}}}}
            if path.startswith("/view?"):
                return b"\x00\x00\x00\x18ftypmp42"
            self.fail(path)
        with patch.object(comfy,"inspect",return_value=probe),patch.object(ai,"hardware",return_value=HW),patch.object(comfy,"idle"),patch.object(comfy,"request",side_effect=req):
            worker.supervise(self.cfg)
        self.assertEqual(calls.count("/prompt"),1)
        self.assertEqual(ai.output(self.cfg,jid),b"\x00\x00\x00\x18ftypmp42")
        second=make()
        with patch.object(comfy,"inspect",return_value=probe),patch.object(ai,"hardware",return_value=HW),patch.object(comfy,"idle"),patch.object(comfy,"request",side_effect=comfy.ComfyError("timeout")) as req:
            worker.supervise(self.cfg)
        self.assertEqual(req.call_count,1)
        self.assertEqual(next(j for j in ai.jobs(self.cfg) if j["id"]==second)["state"],"unknown")
        with self.assertRaises(ai.EngineError):
            make()


    def test_i2v_allowlist(self):
        nodes={n:{"input":{"required":{}}} for n in comfy.CORE}
        for node,field,name in comfy.WEIGHTS.values():
            nodes[node]={"input":{"required":{field:[[name],{}]}}}
        nodes["Wan22ImageToVideoLatent"]["input"]["optional"]={"start_image":["IMAGE"]}
        nodes["LoadImage"]={"input":{"required":{"image":[["test.png","folder/test.jpg","../bad.png","C:\\bad.png","test.mp4"],{}]}}}
        with patch.object(comfy,"request",side_effect=[{"devices":PROBE["devices"]},nodes]):
            probe=comfy.inspect(8000)
        self.assertTrue(probe["i2v"])
        self.assertEqual(probe["images"],["folder/test.jpg","test.png"])
        graph=comfy.workflow(ai.DEFAULT,probe["weights"],"p","",42,"commandhq_test",image="test.png")
        self.assertEqual(graph["12"]["inputs"]["image"],"test.png")
        self.assertEqual(graph["7"]["inputs"]["start_image"],["12",0])
        with self.assertRaises(comfy.ComfyError):
            comfy.workflow(ai.DEFAULT,probe["weights"],"p","",42,"commandhq_test",image="../test.png")

    def test_worker_refuses_unlisted_image(self):
        with patch.object(ai,"hardware",return_value=HW):
            ai.save_profile(self.cfg,{"gpus":[GPU]})
        jid=ai.enqueue(self.cfg,{"kind":"generate","prompt":"p","image":"test.png"},start=lambda cfg:None)["id"]
        with patch.object(comfy,"inspect",return_value={**PROBE,"ready":True,"i2v":True,"images":["other.png"]}),patch.object(ai,"hardware",return_value=HW),patch.object(comfy,"request") as req:
            worker.supervise(self.cfg)
        req.assert_not_called()
        self.assertEqual(ai.jobs(self.cfg)[0]["state"],"failed")


    def test_gguf_remains_explicit_and_legacy_profile_preserved(self):
        import json
        with ai.store(self.cfg) as db:
            db.execute("INSERT OR REPLACE INTO settings VALUES (1,?)",(json.dumps({"model":"wan22-5b","width":480,"height":832,"frames":17,"steps":4,"gpus":[GPU],"port":8188}),))
        p=ai.profile(self.cfg)
        self.assertEqual(p["model"],"wan22-5b")
        self.assertEqual(p["sampler"],"uni_pc")
        graph=comfy.workflow(p,{"unet":"u","clip":"c","vae":"v"},"p","",42,"test")
        self.assertEqual(graph["1"]["class_type"],"UnetLoaderGGUF")
        nodes={n:{"input":{"required":{}}} for n in comfy.CORE}
        for node,field,name in comfy.MODEL_WEIGHTS["wan22-5b"].values():
            nodes[node]={"input":{"required":{field:[[name],{}]}}}
        with patch.object(comfy,"request",side_effect=[{"devices":PROBE["devices"]},nodes]):
            self.assertTrue(comfy.inspect(8188,"wan22-5b")["ready"])
        with patch.object(comfy,"request",side_effect=[{"devices":PROBE["devices"]},nodes]):
            self.assertFalse(comfy.inspect(8188,"wan22-5b-fp16")["ready"])
        for value in ({"sampler":"unknown"},{"scheduler":"unknown"},{"shift":float("nan")},{"fps":60}):
            with self.assertRaises(ai.EngineError):
                ai.validate(value)
