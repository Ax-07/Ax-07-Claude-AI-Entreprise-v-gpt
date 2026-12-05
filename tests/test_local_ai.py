"""Tests sans GPU, réseau, téléchargement ou dépendance ML."""
import json
from unittest.mock import patch

from test_server import ServerBase
from ai_studio import local_ai as ai

GPU = "GPU-12345678-1234-1234-1234-123456789abc"
GPU2 = "GPU-22345678-1234-1234-1234-123456789abc"
HW = {"gpus":[{"uuid":GPU,"free_mib":11500},{"uuid":GPU2,"free_mib":7000}],
      "ram":{}, "error":"", "sampled_at":0}


class LocalAITest(ServerBase):
    def test_profile_and_selection(self):
        with patch.object(ai, "hardware", return_value=HW):
            code, data, _ = self.post("/api/local-ai/profile", {"gpus":[GPU,GPU2]})
        self.assertEqual(code,200)
        self.assertEqual(ai.choose_gpu(data, HW), GPU)
        self.assertEqual(ai.profile(self.cfg)["gpus"], [GPU,GPU2])
        with self.assertRaises(ai.EngineError):
            ai.validate({"strategy":"split","gpus":[GPU,GPU2]})
        with self.assertRaises(ai.EngineError):
            ai.choose_gpu({**data,"gpus":[GPU2]}, HW)

    def test_read_only_status_and_protected_api(self):
        with patch.object(ai,"hardware",return_value=HW):
            code, data, _ = self.req("GET","/api/local-ai")
        self.assertEqual(code,200)
        self.assertFalse(data["runtime_ready"])
        self.assertEqual(data["jobs"],[])
        self.assertEqual(self.req("GET","/api/local-ai",session=False)[0],401)
        self.assertEqual(self.req("POST","/api/local-ai/jobs",{"kind":"install"})[0],403)

    def test_queue_claim_cancel_and_failure(self):
        a=ai.enqueue(self.cfg,{"kind":"install"},start=lambda cfg:None)["id"]
        with self.assertRaises(ai.EngineError):
            ai.enqueue(self.cfg,{"kind":"install"},start=lambda cfg:None)
        job = ai.claim(self.cfg)
        self.assertEqual(job["id"],a)
        self.assertEqual(job["state"],"running")
        self.assertIsNone(ai.claim(self.cfg))
        ai.update(self.cfg,a,job["claim_token"],state="failed")
        b=ai.enqueue(self.cfg,{"kind":"install"},start=lambda cfg:None)["id"]
        self.assertEqual(ai.cancel(self.cfg,b),{"ok":True})
        self.assertIsNone(ai.claim(self.cfg))
        with self.assertRaises(ai.EngineError):
            ai.output(self.cfg,b)

    def test_rejects_uninstalled_and_invalid_inputs(self):
        for data in ({"kind":"generate","prompt":"demo"},{"kind":"download","model":"../arbitrary"},{"kind":"shell"}):
            with self.assertRaises(ai.EngineError):
                ai.enqueue(self.cfg,data,start=lambda cfg:self.fail("must not start"))
        for profile in ({"model":"https://example.invalid"},{"gpus":["../"]},{"steps":999},{"guidance":float("nan")},{"frames":48}):
            with self.assertRaises(ai.EngineError):
                ai.validate(profile)

    def test_child_env_no_secrets(self):
        with patch.dict("os.environ",{"ELEVENLABS_API_KEY":"secret","OPENAI_API_KEY":"secret","HF_TOKEN":"secret"}):
            env=ai.child_env()
        self.assertNotIn("ELEVENLABS_API_KEY",env)
        self.assertNotIn("OPENAI_API_KEY",env)
        self.assertNotIn("HF_TOKEN",env)

    def test_recovery_endpoints_require_session_csrf_and_explicit_confirmation(self):
        jid = ai.enqueue(self.cfg, {"kind":"install"}, start=lambda c:None)["id"]
        ai.claim(self.cfg)
        self.assertEqual(self.req("POST", "/api/local-ai/recover", {}, session=False)[0],401)
        self.assertEqual(self.req("POST", "/api/local-ai/recover", {})[0],403)
        code, data, _ = self.post("/api/local-ai/recover", {})
        self.assertEqual(code,200)
        self.assertEqual(data["interrupted"],1)
        self.assertEqual(self.post("/api/local-ai/resume", {"confirm":"true"})[0],400)
        self.assertEqual(ai.job_state(self.cfg,jid),"interrupted")
        code, data, _ = self.post("/api/local-ai/resume", {"confirm":True})
        self.assertEqual(code,200)
        self.assertEqual(data["unresolved"],0)
        self.assertEqual(ai.job_state(self.cfg,jid),"interrupted")
