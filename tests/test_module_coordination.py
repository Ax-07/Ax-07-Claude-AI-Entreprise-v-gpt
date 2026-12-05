"""Coordination des contrats métiers sur données fictives uniquement."""
import sqlite3
import unittest
from pathlib import Path

from ai_studio import backup, module_coordination as mc, module_witness as mw
from ai_studio import module_witness_recovery as wr
from ai_studio.db import DB
from ai_studio.module_maintenance import CoordinationError
from ai_studio.process_lock import MaintenanceBusy
from test_core import Base
from test_module_authorization import AuthMixin


class WitnessRecoveryTest(AuthMixin, Base):
    def setUp(self):
        super().setUp()
        self.init_case()

    def terminal(self):
        req = self.propose()
        self.approve(req)
        with self.reserve(req) as reservation:
            reservation.settle(.01)
        return req

    def test_external_terminal_copy_and_exact_missing_recovery(self):
        req = self.terminal()
        self.db.conn.close()
        copy = self.dir / "independent.json"
        digest = wr.export_terminal(self.cfg, copy)
        with self.assertRaises((ValueError, FileExistsError)):
            wr.recover_missing(self.cfg, copy, expected_digest=digest, confirmed=True)
        witness = mw.location(self.cfg.db_path)
        witness.unlink()
        with self.assertRaises(mw.WitnessError):
            wr.recover_missing(self.cfg, copy, expected_digest="0"*64, confirmed=True)
        with self.assertRaises(mw.WitnessError):
            wr.recover_missing(self.cfg, copy, expected_digest=digest, confirmed=False)
        self.assertFalse(witness.exists())
        self.assertEqual(wr.recover_missing(self.cfg, copy, expected_digest=digest, confirmed=True), digest)
        self.db = DB(self.cfg.db_path)
        self.assertEqual(self.db.approval(req["id"])["status"], "consumed")
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM costs")[0], 1)

    def test_stale_copy_cannot_replace_newer_history(self):
        self.terminal()
        self.db.conn.close()
        copy = self.dir / "independent.json"
        digest = wr.export_terminal(self.cfg, copy)
        self.db = DB(self.cfg.db_path)
        self.ctx.db = self.db
        req = self.propose("other")
        self.approve(req)
        with self.reserve(req) as reservation:
            reservation.confirmed_refusal()
        self.db.conn.close()
        mw.location(self.cfg.db_path).unlink()
        with self.assertRaises(mw.WitnessError):
            wr.recover_missing(self.cfg, copy, expected_digest=digest, confirmed=True)
        self.assertFalse(mw.location(self.cfg.db_path).exists())

    def test_active_and_live_access_refused(self):
        req = self.propose()
        self.approve(req)
        copy = self.dir / "independent.json"
        with self.assertRaises(MaintenanceBusy):
            wr.export_terminal(self.cfg, copy)
        self.db.conn.close()
        with self.assertRaises(CoordinationError):
            wr.export_terminal(self.cfg, copy)
        self.assertFalse(copy.exists())


class CoordinationTest(Base):
    def test_legacy_stop_without_crm_tables_survives_restore_veto(self):
        from ai_studio import prospects
        email="stop@example.invalid"
        prospects.save(self.db,email,"https://example.invalid")
        backup.make_backup(self.cfg,self.db,"before-stop")
        prospects.set_status(self.db,email,"stop",next_action_at=None)
        self.db.conn.close()
        try:
            with self.assertRaisesRegex(backup.BackupError,"Opposition"):
                backup.restore(self.cfg,"before-stop")
            # Décision du 05/12/2026 : --forcer restaure et réapplique les oppositions actuelles.
            backup.restore(self.cfg,"before-stop",force=True)
        finally:
            self.db=DB(self.cfg.db_path)
        self.assertEqual(prospects.get(self.db,email)["status"],"stop")

    def test_crm_evidence_and_common_reference_restore_veto(self):
        self.db.run("CREATE TABLE crm_evidence(id INTEGER PRIMARY KEY, evidence TEXT)")
        self.db.run("INSERT INTO crm_evidence VALUES (1,'fictif')")
        backup.make_backup(self.cfg, self.db, "before")
        self.db.run("UPDATE crm_evidence SET evidence='fictif nouveau'")
        self.db.conn.close()
        try:
            with self.assertRaisesRegex(backup.BackupError, "CRM"):
                backup.restore(self.cfg, "before")
        finally:
            self.db = DB(self.cfg.db_path)
        self.assertEqual(self.db.one("SELECT evidence FROM crm_evidence")[0], "fictif nouveau")
        # Décision du 05/12/2026 : --forcer accepte un CRM divergent (oppositions réappliquées).
        self.db.conn.close()
        try:
            backup.restore(self.cfg, "before", force=True)
        finally:
            self.db = DB(self.cfg.db_path)
        self.assertEqual(self.db.one("SELECT evidence FROM crm_evidence")[0], "fictif")

    def test_crm_references_preserved_even_if_crm_tables_identical(self):
        mission = self.db.add_objective("Mission fictive")
        self.db.run("CREATE TABLE crm_demo_orders(id INTEGER PRIMARY KEY, objective_id INTEGER NOT NULL)")
        self.db.run("INSERT INTO crm_demo_orders VALUES (1,?)", (mission,))
        backup.make_backup(self.cfg, self.db, "before")
        self.db.run("UPDATE objectives SET text='Mission modifiée' WHERE id=?", (mission,))
        self.db.conn.close()
        try:
            with self.assertRaisesRegex(backup.BackupError, "Référence CRM"):
                backup.restore(self.cfg, "before", force=True)
        finally:
            self.db = DB(self.cfg.db_path)
        self.assertEqual(self.db.one("SELECT text FROM objectives WHERE id=?", (mission,))[0], "Mission modifiée")

    def test_cloud_history_without_media_refuses_legacy_restore(self):
        backup.make_backup(self.cfg, self.db, "before")
        self.db.kv_set("creative:profile-id", "a"*32)
        self.db.conn.close()
        try:
            with self.assertRaisesRegex(backup.BackupError, "Cloud"):
                backup.restore(self.cfg, "before", force=True)
        finally:
            self.db = DB(self.cfg.db_path)

    def test_preflight_actual_layout_versions_and_nonterminal_refusal(self):
        for ident, relative, version, tables in mc.STORES:
            path = self.cfg.data_dir / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(path)
            try:
                conn.execute("PRAGMA user_version=%d" % version)
                for table in tables:
                    conn.execute("CREATE TABLE "+table+"(id INTEGER PRIMARY KEY,state TEXT)")
                conn.commit()
            finally:
                conn.close()
        self.db.conn.close()
        report = mc.inspect_profile(self.cfg)
        self.assertEqual({name: report[name]["version"] for name in ("automation", "studio", "cloud")},
                         {"automation": 10, "studio": 2, "cloud": 3})
        self.assertEqual(report["cloud"]["restore"], "native_adapter_required")
        path = self.cfg.data_dir / "automation.db"
        conn = sqlite3.connect(path)
        try:
            conn.execute("INSERT INTO automation_runs VALUES (1,'running')")
            conn.commit()
        finally:
            conn.close()
        with self.assertRaisesRegex(CoordinationError, "Automation"):
            mc.inspect_profile(self.cfg)

    def test_offline_capture_does_not_create_wal_sidecars(self):
        self.db.conn.close()
        backup._require_no_sqlite_sidecars(self.cfg.db_path)
        archive = backup.make_offline_backup(self.cfg, "clean")
        backup._require_no_sqlite_sidecars(self.cfg.db_path)
        self.assertEqual(backup.verify_dir(archive), [])

    def test_existing_wal_is_read_not_ignored(self):
        path = self.dir / "wal-fixture.sqlite"
        writer = sqlite3.connect(path)
        try:
            writer.execute("PRAGMA journal_mode=WAL")
            writer.execute("PRAGMA wal_autocheckpoint=0")
            writer.execute("CREATE TABLE fixture(value TEXT)")
            writer.execute("INSERT INTO fixture VALUES ('fictif confirmé')")
            writer.commit()
            wal = Path(str(path) + "-wal")
            self.assertTrue(wal.exists())
            before = wal.read_bytes()
            reader = backup._offline_read_connection(path)
            try:
                self.assertEqual(reader.execute("SELECT value FROM fixture").fetchone()[0], "fictif confirmé")
            finally:
                reader.close()
            self.assertEqual(wal.read_bytes(), before)
        finally:
            writer.close()
