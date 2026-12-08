"""Contrat HTTP du passage au Centre de décisions, sans transport externe."""
from test_server import ServerBase


class PublicationApiTest(ServerBase):
    def test_publication_requires_session_origin_and_explicit_confirmation(self):
        path = "/api/studio/publication"
        headers = {"X-AI-Studio": "1", "Origin": f"http://127.0.0.1:{self.port}"}
        eid = "a" * 32
        status = {"action": "status", "exports": [eid]}
        self.assertEqual(self.req("POST", path, status, headers, session=False)[0], 401)
        self.assertEqual(self.req("POST", path, status, {"X-AI-Studio": "1"})[0], 403)
        self.assertEqual(self.req("POST", path, status, headers)[:2], (200, {}))
        self.assertEqual(self.req("POST", path, {"action": "status", "exports": [eid] * 201}, headers)[0], 400)
        body = {"action": "propose", "export_id": eid, "channel": "promo-fr",
                "title": "Fixture", "description": "", "tags": [], "privacy": "private", "confirm": False}
        self.assertEqual(self.req("POST", path, body, headers)[0], 400)
        self.assertEqual(self.req("POST", path, {**body, "confirm": True, "file": "/tmp/intrus.mp4"}, headers)[0], 400)
        self.assertEqual(self.req("POST", path, {"action": "publish"}, headers)[0], 400)
        self.assertEqual(self.db.q("SELECT id FROM approvals"), [])
        self.assertEqual(self.db.q("SELECT id FROM videos"), [])
