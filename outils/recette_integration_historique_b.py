"""Suites historiques directes et deux adaptations explicites au socle P0/P2."""

from pathlib import Path
import sys
import os
import unittest
import http.client
import json

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tests"))
from test_server import login_test_cookie
loader=unittest.TestLoader()
base=ROOT/"qualification"/"integration-v3"
cases=(("cloud","test_multimedia_studio_source.py",12),
       ("cloud","contracts_finance_r05.py",17),
       ("studio","test_studio_projects.py",11),
       ("adapted","test_cloud_backup_p2.py",11),
       ("adapted","test_studio_archive_p0.py",11),
       ("studio","test_studio_effects.py",5),
       ("cloud","test_multimedia_auth_race.py",5),
       ("cloud","test_multimedia_media.py",8),
       ("cloud","test_multimedia_runway_queue.py",9),
       ("cloud","contracts_finance_http.py",3),
       ("adapted","test_cloud_maintenance_p2.py",4))
ok=True
for module,pattern,expected in cases:
    folder=base/module/"tests"
    suite=loader.discover(str(folder),pattern=pattern,top_level_dir=str(folder))
    if pattern == "contracts_finance_http.py":
        # Adaptation de transport uniquement : conserver les trois méthodes
        # historiques et toutes leurs assertions. Aucun cookie maître.
        from contracts_finance_http import RealFinanceHTTP
        class SessionFinanceHTTP(RealFinanceHTTP):
            def start(self):
                super().start()
                self.browser_cookie = login_test_cookie(self.cfg, self.port)
                self.session = self.browser_cookie.split("=", 1)[1]

            def post(self,path,body,*,session=True,origin=True):
                host=f"127.0.0.1:{self.port}"
                headers={"Host":host,"Content-Type":"application/json","X-AI-Studio":"1"}
                if session:
                    headers["Cookie"]=self.browser_cookie
                if origin:
                    headers["Origin"]="http://"+host
                con=http.client.HTTPConnection("127.0.0.1",self.port,timeout=10)
                try:
                    con.request("POST",path,body=json.dumps(body),headers=headers)
                    reply=con.getresponse()
                    return reply.status,json.loads(reply.read())
                finally:
                    con.close()

        suite=loader.loadTestsFromTestCase(SessionFinanceHTTP)
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    ok=ok and result.wasSuccessful() and result.testsRun==expected and not result.skipped
# Suite E1 native : cas Job Object uniquement applicable sous Windows.
# Le fichier historique reste intact, aucun autre cas n'est exclu.
folder=base/"studio"/"tests"
sys.path.insert(0,str(folder))
import test_studio_render as render
suite=unittest.TestSuite([loader.loadTestsFromTestCase(render.QueueTest),
                         loader.loadTestsFromTestCase(render.RealRenderTest)])
if os.name=="nt":
    suite.addTests(loader.loadTestsFromTestCase(render.ProcessTreeTest))
result=unittest.TextTestRunner(verbosity=2).run(suite)
ok=ok and result.wasSuccessful() and result.testsRun==(12 if os.name=="nt" else 11) and not result.skipped
raise SystemExit(0 if ok else 1)
