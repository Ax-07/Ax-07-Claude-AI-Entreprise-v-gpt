"""Contrats financiers historiques de Creative, rejoués sur le socle (20 tests).

Ces deux fichiers (`cloud/tests/contracts_finance_r05.py`, `contracts_finance_http.py`) ne commencent pas par
`test_` : le lanceur des modules ne les découvre pas. Les autres suites historiques que cette recette rejouait
jusqu'au 08/12/2026 sont toutes exécutées par `outils/ci_modules_tests.py`.
"""

from pathlib import Path
import sys
import unittest
import http.client
import json

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tests"))
from test_server import login_test_cookie
loader=unittest.TestLoader()
base=ROOT/"qualification"/"integration-v3"
cases=(("cloud","contracts_finance_r05.py",17),
       ("cloud","contracts_finance_http.py",3))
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
raise SystemExit(0 if ok else 1)
