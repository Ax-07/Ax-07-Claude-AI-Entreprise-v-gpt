"""Prove the real read-only native distribution still refuses Automation.

The composition contains Automation, but the development launcher deliberately
has no write authority. Never exercise an installed or real owner profile.
"""
import json
from http.cookiejar import CookieJar
from pathlib import Path
import tempfile
import threading
import unittest
import urllib.request
from urllib.error import HTTPError
from ai_studio import distribution_runtime as native, distribution_db as sealed


class DistributionBoundary(unittest.TestCase):
    def test_read_only_launcher_refuses_automation_even_when_composed(self):
        with tempfile.TemporaryDirectory(prefix="automation-distribution-") as tmp:
            root=native.prepare_home(Path(tmp).resolve()/"profile")
            with native.instance_lock(root):
                srv,cfg=native.create_server(root)
                thread=threading.Thread(target=srv.serve_forever,daemon=True)
                thread.start()
                try:
                    before=sealed.fingerprint(cfg.db_path)
                    receipt=sealed.receipt_path(cfg.db_path).read_bytes()
                    client=urllib.request.build_opener(urllib.request.ProxyHandler({}),
                            urllib.request.HTTPCookieProcessor(CookieJar()))
                    base=srv.origin
                    body=json.dumps({"token":srv.bootstrap_url.split("#")[1]}).encode()
                    headers={"Origin":base,"X-CommandHQ-Bootstrap":"1","Content-Type":"application/json"}
                    with client.open(urllib.request.Request(base+"/session",data=body,headers=headers),timeout=10) as res:
                        self.assertEqual(res.status,204)
                    with client.open(base+"/api/status",timeout=10) as res:
                        status=json.load(res)
                        self.assertEqual(status["provider"],"disabled")
                        self.assertEqual(status["budget"]["day_limit"],0)
                    for path,data in (("/api/automation/integration-readiness",None),
                                      ("/automation.js",None),
                                      ("/api/automation/runs/fixture/advance",b'{}')):
                        request=urllib.request.Request(base+path,data=data,headers={
                            "Origin":base,"Content-Type":"application/json","X-AI-Studio":"1"})
                        with self.assertRaises(HTTPError) as err:
                            client.open(request,timeout=10)
                        self.assertEqual(err.exception.code,403)
                        err.exception.close()
                    self.assertFalse((cfg.data_dir/"automation.db").exists())
                    self.assertEqual(sealed.fingerprint(cfg.db_path),before)
                    self.assertEqual(sealed.receipt_path(cfg.db_path).read_bytes(),receipt)
                finally:
                    srv.shutdown()
                    thread.join(timeout=10)
                    srv.server_close()


if __name__=="__main__":
    result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(DistributionBoundary))
    if result.testsRun!=1 or result.skipped or not result.wasSuccessful():
        raise SystemExit(1)
