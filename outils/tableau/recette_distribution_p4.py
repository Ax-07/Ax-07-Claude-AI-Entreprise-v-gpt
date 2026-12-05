"""Exercise the actual distribution port on isolated fictive profiles only."""
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from ai_studio import distribution_runtime as native, distribution_db as sealed, server
from ai_studio.config import Config, DEFAULTS
from ai_studio.db import DB


class CrossDistributionTest(unittest.TestCase):
    def test_native_authorizer_with_optimized_host(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = native.prepare_home(Path(tmp).resolve() / "profile")
            cfg = Config(DEFAULTS, root)
            cfg.ensure_dirs()
            db = DB(cfg.db_path)
            oid = db.add_objective("P4 fictif")
            tid = db.add_task("P4 fictif", "data", objective_id=oid)
            db.set_task(tid, status="done", outcome="verified")
            before = server.agents(cfg, db)
            objectives = server.objectives(cfg, db)
            db.conn.close()
            # This receipt is for the newly created test fixture, never an
            # adoption procedure for an existing profile.
            sealed.receipt_path(cfg.db_path).write_text(sealed.fingerprint(cfg.db_path) + "\n", encoding="ascii", newline="\n")
            digest = sealed.fingerprint(cfg.db_path)
            read = sealed.QueryDB(cfg.db_path)
            try:
                self.assertEqual(server.agents(cfg, read), before)
                self.assertEqual(server.objectives(cfg, read), objectives)
                for sql in ("UPDATE tasks SET status='failed'", "SELECT * FROM budget_operations",
                            "ATTACH DATABASE ':memory:' AS other", "SELECT random()"):
                    with self.assertRaises(sqlite3.DatabaseError):
                        read.conn.execute(sql)
            finally:
                read.conn.close()
            self.assertEqual(sealed.fingerprint(cfg.db_path), digest)

    def test_native_smoke_isolated_and_repeated(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = native.prepare_home(Path(tmp).resolve() / "profile")
            with patch.dict(os.environ, {"OPENAI_API_KEY": "fake-p4-secret",
                                        "AI_STUDIO_HOME": str(Path(tmp) / "legacy")}, clear=False):
                env = native.isolated_environment(os.environ)
                self.assertNotIn("OPENAI_API_KEY", env)
                self.assertNotIn("AI_STUDIO_HOME", env)
                with patch.dict(os.environ, env, clear=True):
                    with native.instance_lock(root):
                        native.smoke(root)
                        path = root / "data/studio.db"
                        before = sealed.fingerprint(path)
                        receipt = sealed.receipt_path(path).read_bytes()
                        native.smoke(root)
                        self.assertEqual(sealed.fingerprint(path), before)
                        self.assertEqual(sealed.receipt_path(path).read_bytes(), receipt)
                        report = native.diagnostics(root)
                        self.assertFalse(report["gpu_required"])
                        self.assertFalse(report["external_operations_enabled"])
                        self.assertFalse(report["local_ai_enabled"])
                self.assertFalse((Path(tmp) / "legacy").exists())


if __name__ == "__main__":
    program = unittest.main(verbosity=2, exit=False)
    result = program.result
    raise SystemExit(0 if result.wasSuccessful() and result.testsRun == 2 and not result.skipped else 1)
