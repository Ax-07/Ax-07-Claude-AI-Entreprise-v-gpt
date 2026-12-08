"""Port Creative de l'hôte (/api/creative/jobs et /api/creative/finance) : seul port Creative exposé.

Décision du 05/12/2026 : Runway seul (en sommeil), pas de fournisseur fictif « demo ». Ni soumission,
ni approbation, ni téléchargement, ni réglage de fournisseur ne sont exposés. Aucun réseau, aucun coût.
"""
from ai_studio.multimedia.repository import Repository
from test_server import ServerBase

JOB = {"provider": "runway", "model": "gen4.5", "mode": "text_to_video", "prompt": "Fixture",
       "duration": 2, "ratio": "16:9", "reference_id": None, "request_key": "hote-1"}


class CreativePortHote(ServerBase):
    def origin(self):
        return {"X-AI-Studio": "1", "Origin": f"http://127.0.0.1:{self.port}"}

    def counts(self):
        return (self.db.one("SELECT COUNT(*) FROM costs")[0],
                self.db.one("SELECT COUNT(*) FROM budget_reservations")[0])

    def store(self):
        Repository(self.cfg.data_dir / "multimedia" / "jobs.sqlite3")

    def test_session_origin_et_csrf_exiges(self):
        path = "/api/creative/jobs"
        self.assertEqual(self.req("POST", path, JOB, self.origin(), session=False)[0], 401)
        self.assertEqual(self.req("POST", path, JOB, {"X-AI-Studio": "1"})[0], 403)
        self.assertEqual(self.req("POST", path, JOB, {"X-AI-Studio": "1", "Origin": "http://evil.invalid"})[0], 403)
        self.assertEqual(self.req("POST", path, JOB, {"Origin": f"http://127.0.0.1:{self.port}"})[0], 403)
        self.assertEqual(self.counts(), (0, 0))

    def test_fournisseur_demo_refuse_et_routes_non_exposees(self):
        self.store()
        status, data, _ = self.req("POST", "/api/creative/jobs", dict(JOB, provider="demo", model="demo-video"),
                                   self.origin())
        self.assertEqual((status, data["error"]), (403, "paid_generation_disabled"))
        for route in ("/api/creative/settings", "/api/creative/jobs/" + "0" * 32 + "/submit",
                      "/api/creative/finance/" + "0" * 32 + "/reserve"):
            with self.subTest(route=route):
                self.assertEqual(self.req("POST", route, {}, self.origin())[0], 400)
        self.assertEqual(self.counts(), (0, 0))

    def test_store_absent_refuse_sans_creation(self):
        status, data, _ = self.req("POST", "/api/creative/jobs", JOB, self.origin())
        self.assertEqual(status, 409, data)
        self.assertFalse((self.cfg.data_dir / "multimedia" / "jobs.sqlite3").exists())

    def test_job_runway_simule_cree_en_attente_de_validation_sans_cout(self):
        self.store()
        status, job, _ = self.req("POST", "/api/creative/jobs", JOB, self.origin())
        self.assertEqual(status, 200, job)
        from ai_studio.multimedia.contracts import State
        self.assertEqual(job["state"], State.AWAITING_APPROVAL.value)
        again = self.req("POST", "/api/creative/jobs", JOB, self.origin())
        self.assertEqual(again[1]["id"], job["id"])                  # même clé de requête : idempotent
        self.assertEqual(self.counts(), (0, 0))
