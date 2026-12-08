"""Moteur « IA locales » retiré (05/12/2026) : plus de route ni de menu, données existantes préservées."""
from ai_studio import local_ai
from test_server import ServerBase


class RetraitIALocales(ServerBase):
    def test_routes_retirees(self):
        headers = {"X-AI-Studio": "1", "Origin": f"http://127.0.0.1:{self.port}"}
        for method, path in (("GET", "/api/local-ai"), ("GET", "/api/local-ai/output/1"),
                             ("POST", "/api/local-ai/jobs"), ("POST", "/api/local-ai/profile"),
                             ("POST", "/api/local-ai/recover"), ("POST", "/api/local-ai/resume")):
            with self.subTest(method=method, path=path):
                status, _, _ = self.req(method, path, {} if method == "POST" else None, headers)
                self.assertEqual(status, 404)

    def test_menu_retire_du_tableau(self):
        status, page, _ = self.req("GET", "/")
        self.assertEqual(status, 200)
        self.assertNotIn("local-ai", page)
        self.assertNotIn("IA locales", page)

    def test_file_existante_reste_lisible(self):
        with local_ai.store(self.cfg) as db:
            db.execute("INSERT INTO jobs(kind,state,payload,created,updated) VALUES ('generate','done','{}',0,0)")
        with local_ai.store(self.cfg) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM jobs").fetchone()[0], 1)
