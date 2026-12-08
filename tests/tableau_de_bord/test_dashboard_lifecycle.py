"""Cycle de vie du lanceur natif sur profil neuf, sans appel fournisseur."""
import argparse
import os
from pathlib import Path
import socket
import tempfile
import unittest
from unittest.mock import patch

from ai_studio import __main__ as cli
from ai_studio.config import load_config
from ai_studio.db import DB


class DashboardLifecycleTest(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {}, clear=False)
        env.start()
        self.addCleanup(env.stop)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.cfg = load_config(Path(self.temp.name))
        self.db = DB(self.cfg.db_path)
        self.addCleanup(self.db.conn.close)

    def test_port_occupied_refuses_engine_and_server_claim(self):
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen(1)
            args = argparse.Namespace(tableau=True, once=False,
                                      sans_navigateur=True, port=listener.getsockname()[1])
            with patch.object(cli, "_studio") as studio:
                with self.assertRaisesRegex(RuntimeError, "Tableau de bord non démarré"):
                    cli.cmd_run(self.cfg, self.db, args)
                studio.assert_not_called()
            with patch.object(cli, "_out") as output:
                with self.assertRaisesRegex(RuntimeError, "Tableau de bord non démarré"):
                    cli.cmd_serveur(self.cfg, self.db, args)
                output.assert_not_called()
        self.assertIsNone(self.db.kv_get("dashboard_url"))

    def test_native_dynamic_port_stop_and_restart(self):
        srv = cli._start_dashboard(self.cfg, 0, False)
        try:
            self.assertGreater(srv.server_port, 0)
            self.assertEqual(self.db.kv_get("dashboard_url"),
                             f"http://127.0.0.1:{srv.server_port}")
            self.assertIsNotNone(srv.owner_session)
        finally:
            cli._stop_dashboard(srv)
        self.assertIsNone(srv.owner_session)
        self.assertEqual(srv.socket.fileno(), -1)
        restarted = cli._start_dashboard(self.cfg, 0, False)
        try:
            self.assertIsNotNone(restarted.owner_session)
        finally:
            cli._stop_dashboard(restarted)

    def test_failed_bootstrap_releases_native_session(self):
        with patch("ai_studio.auth.login_url", side_effect=OSError("bootstrap fixture")):
            with self.assertRaises(OSError):
                cli._start_dashboard(self.cfg, 0, True)
        # Reopening the exact same profile would fail if its session were leaked.
        srv = cli._start_dashboard(self.cfg, 0, False)
        try:
            self.assertIsNotNone(srv.owner_session)
        finally:
            cli._stop_dashboard(srv)


if __name__ == "__main__":
    unittest.main()
