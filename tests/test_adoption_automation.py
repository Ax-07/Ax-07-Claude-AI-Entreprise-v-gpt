"""Adoption du stockage Automation sur la vraie base (sans modèle, sans réseau externe)."""
import sqlite3
from contextlib import closing

from ai_studio.automation.native_contract import SCHEMA_VERSION, HostMaintenance
from ai_studio.automation.native_entry import native_profile
from test_server import ServerBase

ROOT = "/api/automation"


class AdoptionAutomation(ServerBase):
    def store(self):
        return self.cfg.data_dir / "automation.db"

    def mutation(self, path, body):
        return self.req("POST", ROOT + path, body, {"X-AI-Studio": "1", "Origin": f"http://127.0.0.1:{self.port}"})

    def test_store_cree_au_premier_usage_proprietaire_en_v10(self):
        self.assertFalse(self.store().exists())
        self.assertEqual(self.req("GET", ROOT, session=False)[0], 401)
        self.assertFalse(self.store().exists())             # aucune création sans session
        status, data, _ = self.req("GET", ROOT)
        self.assertEqual(status, 200, data)
        with closing(sqlite3.connect(self.store())) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], SCHEMA_VERSION)

    def test_refus_metier_reste_403_et_non_503(self):
        self.assertEqual(self.req("GET", ROOT)[0], 200)
        bad = {"mode": "real", "version": 1, "request_key": "k"}
        status, data, _ = self.mutation("/workflows/" + "0" * 32 + "/simulate", bad)
        self.assertEqual(status, 403, data)

    def test_store_perdu_apres_capture_jamais_recree(self):
        # Un bundle coordonné qui contient automation.db prouve que le store a existé : restaurer, pas recréer.
        bundle = self.cfg.data_dir / "coordination-snapshots" / "quotidien-2026-12-01"
        bundle.mkdir(parents=True)
        (bundle / "automation.db").write_bytes(b"")
        self.assertEqual(self.req("GET", ROOT)[0], 503)
        self.assertFalse(self.store().exists())

    def test_bundle_d_un_autre_module_n_empeche_pas_l_adoption(self):
        (self.cfg.data_dir / "coordination-snapshots" / "quotidien-2026-12-01" / "multimedia").mkdir(parents=True)
        self.assertEqual(self.req("GET", ROOT)[0], 200)
        self.assertTrue(self.store().exists())

    def test_cli_et_appels_internes_ne_creent_rien(self):
        with self.assertRaises(HostMaintenance):
            with native_profile(self.cfg):
                pass
        self.assertFalse(self.store().exists())

    def test_fichiers_sqlite_orphelins_refuses(self):
        (self.cfg.data_dir / "automation.db-wal").write_bytes(b"x")
        self.assertEqual(self.req("GET", ROOT)[0], 503)
        self.assertFalse(self.store().exists())
