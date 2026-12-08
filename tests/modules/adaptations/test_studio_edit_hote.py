"""Montage studio-edit ouvert sur la vraie base (décision du 05/12/2026) : cas d'origine inchangés.

Origine : studio/tests/test_studio_{api,arrangement_api,render_api,stream,templates_api}.py. Seule la
fixture HTTP est alignée sur l'hôte intégré :
- POST : le navigateur envoie toujours l'en-tête Origin ; l'hôte l'exige exact pour studio-edit ;
- session : cookie obtenu par le vrai bootstrap du lien d'accès (owner_cookie), plus la clé maîtresse.
Les originaux sont exclus du lanceur (outils/ci/ci_modules_tests.py, EXCLUDED).
"""
import http.client

import test_studio_api as _api
import test_studio_arrangement_api as _arrangement
import test_studio_render_api as _render
import test_studio_stream as _stream
import test_studio_templates_api as _templates
from test_studio_stream import DescriptorIdentityTest  # noqa: F401  (cas sans HTTP, repris tels quels)


class _HostOrigin:
    def post(self, path, body):
        return self.req("POST", path, body, {"X-AI-Studio": "1", "Origin": f"http://127.0.0.1:{self.port}"})


class StudioApiHote(_HostOrigin, _api.StudioApiTest):
    pass


class ArrangementApiHote(_HostOrigin, _arrangement.ArrangementApiTest):
    def test_arrangement_http(self):
        # Le dernier cas de l'original (JSON à clé dupliquée → 400) ouvre sa propre connexion avec la clé
        # maîtresse et sans Origin ; seuls ces deux en-têtes sont alignés sur l'hôte, assertions inchangées.
        # Le serveur et ai_studio.auth ne sont pas modifiés : seule la requête du test est réécrite.
        from unittest.mock import patch

        from ai_studio.auth import COOKIE, get_key
        master = f"{COOKIE}={get_key(self.cfg)}"
        original = http.client.HTTPConnection.request

        def request(conn, method, url, body=None, headers=None, **kw):
            headers = dict(headers or {})
            if headers.get("Cookie") == master:
                headers["Cookie"] = self.owner_cookie()
                headers.setdefault("Origin", f"http://127.0.0.1:{self.port}")
            return original(conn, method, url, body, headers, **kw)

        with patch.object(http.client.HTTPConnection, "request", request):
            super().test_arrangement_http()


class RenderApiHote(_HostOrigin, _render.RenderApiTest):
    pass


class TemplateApiHote(_HostOrigin, _templates.TemplateApiTest):
    pass


class StreamHote(_stream.StreamTest):
    def get(self, headers=None, session=True, path=None):
        h = {"Cookie": self.owner_cookie()} if session else {}
        h.update(headers or {})
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            connection.request("GET", path or self.path, headers=h)
            response = connection.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            connection.close()
