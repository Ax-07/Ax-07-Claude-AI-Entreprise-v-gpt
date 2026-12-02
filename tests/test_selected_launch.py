"""Mode individuel lancé réellement : verrou natif et interface propriétaire."""
from argparse import Namespace
from copy import deepcopy
from unittest.mock import patch
from ai_studio import __main__ as cli
from ai_studio.process_lock import MaintenanceBusy, execution_mode_gate
from ai_studio.orchestrator import Studio
from ai_studio.runner import run_task
from ai_studio.server import make_server, serve_in_thread
from test_core import Base, FakeLLM
from test_server import ServerBase


class SelectedLaunchTest(Base):
    def test_existing_historical_server_refuses_individual_launch(self):
        old = make_server(self.cfg, 0)
        try:
            selected = deepcopy(self.cfg)
            selected.data["runtime"]["selected_text_enabled"] = True
            with self.assertRaises(MaintenanceBusy):
                make_server(selected, 0)
        finally:
            old.server_close()

    def test_individual_lifetime_excludes_historical_engine_and_releases(self):
        old = deepcopy(self.cfg)
        self.cfg.data["runtime"]["selected_text_enabled"] = True
        tid = self.db.add_task("Interrompue", "data")
        other = self.db.add_task("Non choisie", "data")
        self.db.claim_task(tid, 0)
        srv = serve_in_thread(self.cfg, 0)
        try:
            self.assertEqual(self.db.task(tid)["status"], "blocked")
            fake = FakeLLM([])
            self.assertTrue(Studio(old, self.db, fake).cycle()["busy"])
            self.assertEqual(run_task(old, self.db, fake, self.guard, self.db.task(other)), "skipped")
            with patch.object(cli, "_studio", side_effect=AssertionError("client interdit")):
                with self.assertRaises(MaintenanceBusy):
                    cli.cmd_run(old, self.db, Namespace())
            with self.assertRaises(MaintenanceBusy):
                make_server(old, 0)
            self.assertEqual(fake.calls, [])
        finally:
            srv.shutdown()
            srv.server_close()
        with execution_mode_gate(old.db_path):
            pass
        self.assertEqual(self.db.task(other)["status"], "pending")


class SelectedPageTest(ServerBase):
    def test_mode_page_session_and_strict_csp(self):
        self.cfg.data["runtime"]["selected_text_enabled"] = True
        for path in ("/", "/selected-text.js", "/selected-text.css"):
            self.assertEqual(self.req("GET", path, session=False)[0], 401)
            status, body, response = self.req("GET", path)
            self.assertEqual(status, 200)
            csp = response.getheader("Content-Security-Policy")
            self.assertIn("script-src 'self'", csp)
            self.assertNotIn("unsafe-inline", csp)
        page = self.req("GET", "/")[1]
        script = self.req("GET", "/selected-text.js")[1]
        self.assertIn('id="execute"', page)
        self.assertIn("max_micros", script)
        self.assertIn("confirmation_digest", script)
        self.assertNotIn("innerHTML", script)
        self.assertEqual(self.req("GET", "/studio-creative")[0], 403)
