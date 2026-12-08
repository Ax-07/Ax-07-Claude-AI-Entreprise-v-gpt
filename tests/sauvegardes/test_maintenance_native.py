"""Fenêtre de maintenance quotidienne pour les stores natifs (sans réseau, sans modèle)."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ai_studio import backup
from ai_studio import maintenance_native as mn
from ai_studio import module_native_backup as native
from ai_studio.config import load_config
from ai_studio.db import DB


class MaintenanceNative(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.cfg = load_config(Path(temp.name))
        db = DB(self.cfg.db_path)
        db.conn.close()
        self.alerts = []
        p = patch.object(backup, "_alert", lambda cfg, db, msg: self.alerts.append(msg))
        p.start()
        self.addCleanup(p.stop)

    def _db(self):
        db = DB(self.cfg.db_path)
        self.addCleanup(db.conn.close)
        return db

    def _native_store(self):
        from ai_studio.multimedia.repository import Repository
        Repository(self.cfg.data_dir / "multimedia" / "jobs.sqlite3")

    def test_sans_store_natif_rien_ne_change(self):
        db = self._db()
        self.assertFalse(mn.due(self.cfg, db))
        self.assertFalse(mn.request(self.cfg, db))
        self.assertEqual(mn.run(self.cfg)["status"], "rien")
        self.assertIsNone(db.kv_get("native_maintenance_requested"))

    def test_moteur_lance_par_le_lanceur_demande_une_seule_fois_par_jour(self):
        self._native_store()
        db = self._db()
        with patch.dict(os.environ, {mn.LAUNCHER_ENV: "1"}):
            self.assertTrue(mn.request(self.cfg, db))
            self.assertFalse(mn.request(self.cfg, db))     # pas de boucle d'arrêts si la maintenance échoue
        self.assertEqual(self.alerts, [])

    def test_moteur_hors_lanceur_previent_une_fois_sans_s_arreter(self):
        self._native_store()
        db = self._db()
        with patch.dict(os.environ, {mn.LAUNCHER_ENV: ""}):
            self.assertFalse(mn.request(self.cfg, db))
            self.assertFalse(mn.request(self.cfg, db))
        self.assertEqual(len(self.alerts), 1)

    def test_cycle_s_arrete_pour_maintenance_sans_appeler_la_sauvegarde_ordinaire(self):
        from ai_studio.orchestrator import Studio
        self._native_store()
        db = self._db()
        st = Studio(self.cfg, db, object())
        with patch.dict(os.environ, {mn.LAUNCHER_ENV: "1"}), \
                patch.object(backup, "daily", side_effect=AssertionError("sauvegarde ordinaire appelée")):
            s = st._cycle_locked()
        self.assertTrue(s.get("maintenance"))
        self.assertEqual(s["ran"], 0)

    def test_run_forever_rend_le_code_de_maintenance(self):
        from ai_studio.orchestrator import Studio
        db = self._db()
        st = Studio(self.cfg, db, object())
        with patch.object(Studio, "cycle", return_value={"ran": 0, "paused": None, "reviews": 0,
                                                         "error": None, "maintenance": True}), \
                patch.object(Studio, "recover"), patch("ai_studio.mail_watch.start", return_value=False):
            self.assertEqual(st.run_forever(lambda *_: None), mn.MAINTENANCE_EXIT)

    def test_maintenance_capture_publie_et_permet_la_restauration(self):
        self._native_store()
        report = mn.run(self.cfg)
        self.assertEqual(report["status"], "ok", report)
        self.assertEqual(report["stores"], ["multimedia"])
        common = Path(report["common"])
        self.assertEqual(backup.verify_dir(common), [])
        self.assertIn(common.name, [b["name"] for b in backup.list_backups(self.cfg)])
        bundle = Path(report["bundle"])
        native.verify(self.cfg, bundle.name, report["digest"])
        db = self._db()
        self.assertEqual(db.kv_get("last_backup_day"), report["day"])
        self.assertFalse(mn.due(self.cfg, db))
        db.conn.close()                                   # la restauration exige le verrou P0 exclusif
        # Deuxième passage le même jour : rien de recapturé.
        self.assertEqual(mn.run(self.cfg)["status"], "deja")
        # Sinistre : store perdu et base commune modifiée depuis. Restauration en deux temps documentée :
        # la base commune publiée, puis les seuls stores manquants depuis le bundle.
        import shutil
        shutil.rmtree(self.cfg.data_dir / "multimedia")
        backup.restore(self.cfg, common.name, force=True)
        self.assertEqual(native.restore_missing(self.cfg, bundle.name, report["digest"], confirmed=True),
                         ["multimedia"])

    def test_base_laissee_ouverte_remise_d_aplomb_avant_capture(self):
        # 07/12/2026 : un processus arrêté sans fermer sa connexion laisse studio.db avec -wal et -shm.
        # Le lanceur, moteur arrêté, rouvre la base (journal appliqué, rien supprimé) puis capture.
        import subprocess
        import sys
        self._native_store()
        code = ("import os,sqlite3,sys;c=sqlite3.connect(sys.argv[1]);c.execute('PRAGMA journal_mode=WAL');"
                "c.execute(\"INSERT INTO kv(k,v) VALUES ('test:apres-coupure','garde')\");c.commit();os._exit(0)")
        subprocess.run([sys.executable, "-c", code, str(self.cfg.db_path)], check=True)
        self.assertTrue(Path(str(self.cfg.db_path) + "-wal").exists())
        report = mn.run(self.cfg)
        self.assertEqual(report["status"], "ok", report)
        self.assertEqual(report["recovered"], ["studio.db"])
        for suffix in ("-wal", "-shm"):
            self.assertFalse(Path(str(self.cfg.db_path) + suffix).exists())
        db = self._db()
        self.assertEqual(db.kv_get("test:apres-coupure"), "garde")       # la transaction confirmée est conservée
        self.assertIn("remise(s) d'aplomb", db.one("SELECT message FROM events WHERE message LIKE '%aplomb%'")[0])

    def test_echec_de_capture_journalise_et_previent_sans_lever(self):
        self._native_store()
        with patch.object(native, "capture", side_effect=native.CoordinationError("moteur actif")):
            report = mn.run(self.cfg)
        self.assertEqual(report["status"], "echec")
        self.assertEqual(len(self.alerts), 1)
        db = self._db()
        self.assertIsNone(db.kv_get("last_backup_day"))

    def test_copie_externe_du_bundle_en_clair(self):
        ext = tempfile.TemporaryDirectory()
        self.addCleanup(ext.cleanup)
        self.cfg.data.setdefault("backup", {}).update(external_dir=ext.name, external_encrypt=False)
        self._native_store()
        report = mn.run(self.cfg)
        self.assertEqual(report["status"], "ok", report)
        self.assertTrue(report.get("external"))
        copied = Path(ext.name) / "AI-Enterprise-Studio" / "natifs" / Path(report["bundle"]).name
        self.assertTrue((copied / "manifest.json").is_file())

    def test_copie_externe_du_bundle_chiffree(self):
        from ai_studio import backup_crypto as bc
        ext = tempfile.TemporaryDirectory()
        self.addCleanup(ext.cleanup)
        self.cfg.data.setdefault("backup", {})["external_dir"] = ext.name
        self._native_store()
        with patch.dict(os.environ, {"BACKUP_PASSPHRASE": "phrase de test assez longue"}):
            report = mn.run(self.cfg)
            self.assertEqual(report["status"], "ok", report)
            if bc.problem():                  # sans cryptography (socle de la CI) : copie refusée, rien en clair
                self.assertEqual(report.get("external_error"), "BackupError", report)
                self.assertFalse(Path(ext.name, "AI-Enterprise-Studio").exists())
                return
            self.assertTrue(report.get("external"), report)
            root = Path(ext.name) / "AI-Enterprise-Studio-chiffre"
            sealed = root / "natifs" / (Path(report["bundle"]).name + bc.SUFFIX)
            self.assertTrue(sealed.is_file())
            self.assertEqual(len(list(root.glob("*" + bc.SUFFIX))), 1)        # base commune
            bc.decrypt_file(sealed, None, bc.passphrase())
        self.assertFalse((Path(ext.name) / "AI-Enterprise-Studio").exists(), "rien en clair sur la destination")

    def _schedule(self):
        from ai_studio.automation.design import candidate
        from ai_studio.automation.scheduler import Scheduler
        from ai_studio.automation.workflows import Repository
        path = self.cfg.data_dir / "automation.db"
        wid = Repository(path).create(candidate("research", None), author="owner")
        scheduler = Scheduler(path)
        item = scheduler.create(wid, version=1, request_key="maintenance", mode="simulation",
                                definition={"kind": "event", "topic": "demo"})
        return scheduler, item

    def test_planification_en_pause_n_empeche_pas_la_sauvegarde(self):
        scheduler, item = self._schedule()
        self.assertEqual(item["state"], "paused")             # état de création
        report = mn.run(self.cfg)
        self.assertEqual(report["status"], "ok", report)
        self.assertIn("automation.db", report["stores"])
        self.assertEqual(self.alerts, [])

    def test_planification_prete_sauvegardee_en_pause(self):
        # Lot 10 (06/12/2026) : une planification prête ne fait plus échouer la sauvegarde du jour. La source reste
        # prête ; la copie sauvegardée la met en pause, pour qu'aucune restauration ne la relance d'elle-même.
        import sqlite3
        from contextlib import closing
        scheduler, item = self._schedule()
        ready = scheduler.control(item["id"], action="resume", expected_revision=item["revision"])
        self.assertEqual(ready["state"], "ready")
        report = mn.run(self.cfg)
        self.assertEqual(report["status"], "ok", report)
        self.assertIn("automation.db", report["stores"])
        self.assertEqual(self.alerts, [])
        with closing(sqlite3.connect(self.cfg.data_dir / "automation.db")) as live:
            self.assertEqual(live.execute("SELECT state,revision FROM automation_schedules").fetchone(), ("ready", ready["revision"]))
        bundle = next(p for p in native._root(self.cfg).iterdir() if p.name.startswith("quotidien-"))
        with closing(sqlite3.connect(bundle / "automation.db")) as saved:
            state, revision, due = saved.execute("SELECT state,revision,next_due FROM automation_schedules").fetchone()
        self.assertEqual((state, revision, due), ("paused", ready["revision"] + 1, None))
        for suffix in ("-wal", "-shm", "-journal"):
            self.assertFalse((bundle / ("automation.db" + suffix)).exists())

    def test_elagage_ne_touche_que_les_bundles_quotidiens(self):
        root = native._root(self.cfg)
        for n in ("quotidien-2026-01-01", "quotidien-2026-01-02", "quotidien-2026-01-03", "manuel"):
            (root / n).mkdir()
        self.assertEqual(mn._prune_bundles(root, 2), ["quotidien-2026-01-01"])
        self.assertTrue((root / "manuel").is_dir())


if __name__ == "__main__":
    unittest.main()
