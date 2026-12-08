"""Stockage Automation adopté sur la vraie base (05/12/2026) : cas d'origine inchangés.

Origine : automation/tests/test_automation_http.py. Seule la fixture `raw` (requêtes brutes)
est alignée sur l'hôte : session obtenue par le vrai bootstrap du lien d'accès (owner_cookie)
au lieu de la clé maîtresse. L'original est exclu du lanceur (outils/ci/ci_modules_tests.py, EXCLUDED).
"""
import http.client

import test_automation_http as _http


class AutomationHttpHote(_http.AutomationHttpTest):
    def raw(self, path, raw, extra=None):
        h = {"Host": f"127.0.0.1:{self.port}", "Cookie": self.owner_cookie(),
             "Content-Type": "application/json", "X-AI-Studio": "1",
             "Origin": f"http://127.0.0.1:{self.port}"}
        h.update(extra or {})
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            c.request("POST", _http.ROOT + path, body=raw, headers=h)
            response = c.getresponse()
            response.read()
            return response.status
        finally:
            c.close()
