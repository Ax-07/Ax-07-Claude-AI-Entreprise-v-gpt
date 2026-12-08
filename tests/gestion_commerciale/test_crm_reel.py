"""CRM sur la vraie base (/api/business/crm) : vraies adresses, aucun envoi, opposition commune."""
import base64
import json

from ai_studio import prospects
from test_server import ServerBase

PATH = "/api/business/crm"


class CRMReel(ServerBase):
    def act(self, payload, origin=True):
        headers = {"X-AI-Studio": "1"}
        if origin:
            headers["Origin"] = f"http://127.0.0.1:{self.port}"
        return self.req("POST", PATH, payload, headers)

    def test_session_csrf_et_origin_exiges(self):
        self.assertEqual(self.req("GET", PATH, session=False)[0], 401)
        payload = {"action": "create", "email": "marie@entreprise.fr", "name": "Marie"}
        self.assertEqual(self.req("POST", PATH, payload, {"X-AI-Studio": "1",
                                  "Origin": f"http://127.0.0.1:{self.port}"}, session=False)[0], 401)
        self.assertEqual(self.req("POST", PATH, payload, {"Origin": f"http://127.0.0.1:{self.port}"})[0], 403)
        self.assertEqual(self.act(payload, origin=False)[0], 403)
        self.assertEqual(self.act(payload)[0], 200)
        status, data, _ = self.req("GET", PATH)
        self.assertEqual((status, data["mode"]), (200, "owner"))

    def test_vraie_adresse_acceptee_adresse_invalide_refusee(self):
        status, created, _ = self.act({"action": "create", "email": "Jean.Dupont@Exemple.FR", "name": "Jean"})
        self.assertEqual(status, 200, created)
        self.assertEqual(self.act({"action": "create", "email": "pas-une-adresse", "name": "X"})[0], 400)
        board = self.req("GET", PATH)[1]
        self.assertEqual([c["email"] for c in board["contacts"]], ["jean.dupont@exemple.fr"])
        self.assertEqual(self.act({"action": "inconnue"})[0], 400)

    def test_opposition_commune_avec_la_prospection(self):
        prospects.save(self.db, "client@exemple.fr", "manuel", name="Client")
        status, result, _ = self.act({"action": "project_legacy"})
        self.assertEqual((status, result["count"]), (200, 1))
        self.assertEqual(self.act({"action": "suppress", "email": "client@exemple.fr"})[0], 200)
        self.assertEqual(prospects.get(self.db, "client@exemple.fr")["status"], "stop")
        contact = self.req("GET", PATH)[1]["contacts"][0]
        self.assertTrue(contact["opposed"])

    def test_aucun_envoi_ni_cout(self):
        self.act({"action": "create", "email": "a@exemple.fr", "name": "A"})
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM approvals")[0], 0)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM costs")[0], 0)

    def test_export_import_et_dossier_de_droits(self):
        cid = self.act({"action": "create", "email": "b@exemple.fr", "name": "B"})[1]["id"]
        csv_data = base64.b64decode(self.act({"action": "export_csv"})[1]["data"])
        self.assertIn(b"b@exemple.fr", csv_data)
        imported = b"email,name,source,opposed\nc@exemple.fr,C,import,0\n"
        status, result, _ = self.act({"action": "import_csv", "data": base64.b64encode(imported).decode()})
        self.assertEqual(status, 200, result)
        emails = {c["email"] for c in self.req("GET", PATH)[1]["contacts"]}
        self.assertEqual(emails, {"b@exemple.fr", "c@exemple.fr"})
        rights = json.loads(base64.b64decode(self.act({"action": "rights_export", "id": cid})[1]["data"]))
        self.assertIsInstance(rights, dict)
        page = self.act({"action": "page", "options": {}})
        self.assertEqual(page[0], 200, page[1])

    def test_demo_fictive_inchangee(self):
        # La route de démonstration reste fermée sur la vraie base.
        self.assertEqual(self.req("GET", "/api/business/demo")[0], 503)


class CRMDemoIsolee(ServerBase):
    """Dans le lanceur de démonstration isolée, le même écran reste branché sur la démo fictive."""
    def setUp(self):
        from unittest.mock import patch
        from ai_studio import server
        with patch("test_server.make_server", side_effect=lambda cfg, port: server.make_server(cfg, port, demo_mode=True)):
            super().setUp()

    def test_route_crm_servie_par_la_demo(self):
        status, data, _ = self.req("GET", PATH)
        self.assertEqual((status, data["mode"]), (200, "demo"))
        headers = {"X-AI-Studio": "1", "Origin": f"http://127.0.0.1:{self.port}"}
        self.assertEqual(self.req("POST", PATH, {"action": "create", "email": "vrai@exemple.fr"}, headers)[0], 400)
        self.assertEqual(self.req("POST", PATH, {"action": "create", "email": "x@example.invalid"}, headers)[0], 200)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM sqlite_master WHERE name='crm_contacts'")[0], 0)


class RestaurationAvecCRMReel(ServerBase):
    """Décision du 05/12/2026 : « restaurer --forcer » passe malgré un CRM modifié, sans perdre d'opposition."""
    def test_restauration_refusee_puis_forcee_en_gardant_les_oppositions(self):
        from ai_studio import backup
        from ai_studio.business.crm import CRM
        from ai_studio.db import DB
        crm = CRM(self.db)
        crm.contact("ancien@exemple.fr", "Ancien", source="owner")
        backup.make_backup(self.cfg, self.db, "avant")
        crm.contact("nouveau@exemple.fr", "Nouveau", source="owner")
        crm.suppress("nouveau@exemple.fr")
        crm.suppress("inconnu@exemple.fr")
        prospects.save(self.db, "prospect@exemple.fr", "manuel")
        prospects.set_status(self.db, "prospect@exemple.fr", "stop")
        self.srv.shutdown()
        self.srv.server_close()
        self.db.conn.close()
        with self.assertRaisesRegex(backup.BackupError, "--forcer"):
            backup.restore(self.cfg, "avant")
        backup.restore(self.cfg, "avant", force=True)
        self.db = DB(self.cfg.db_path)
        restored = CRM(self.db)
        self.assertEqual([r[0] for r in self.db.q("SELECT email FROM crm_contacts")], ["ancien@exemple.fr"])
        for email in ("nouveau@exemple.fr", "inconnu@exemple.fr", "prospect@exemple.fr"):
            with self.subTest(email=email):
                self.assertTrue(restored.is_suppressed(email))
        # La fiche prospect plus récente que la sauvegarde est perdue ; son opposition, non.
        self.assertIsNone(prospects.get(self.db, "prospect@exemple.fr"))
        prospects.save(self.db, "prospect@exemple.fr", "manuel")
        self.assertEqual(prospects.get(self.db, "prospect@exemple.fr")["status"], "stop")
