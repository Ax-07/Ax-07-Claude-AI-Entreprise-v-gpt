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

    def test_normal_shutdown_retains_exclusivity_until_confirmed_call_finishes(self):
        import http.client
        import json
        import os
        import threading
        from ai_studio import auth
        from ai_studio.runner import selected_text_preview
        from test_server import login_test_cookie

        self.cfg.data["runtime"]["selected_text_enabled"] = True
        self.cfg.data["provider"] = "anthropic"
        os.environ["ANTHROPIC_API_KEY"] = "fixture-only"
        tid = self.db.add_task("Arrêt pendant transport fictif", "data", "Note de recette")
        entered, release, revoked = threading.Event(), threading.Event(), threading.Event()
        client = FakeLLM([[{"type": "text", "text": "Résultat avant fermeture"}]])
        native_complete = client.complete
        native_stop_session = auth.stop_session
        answers, errors = [], []

        def complete(*args, **kwargs):
            entered.set()
            if not release.wait(15):
                raise AssertionError("Libération de recette manquante")
            return native_complete(*args, **kwargs)

        def stop_session(*args, **kwargs):
            native_stop_session(*args, **kwargs)
            revoked.set()

        srv = serve_in_thread(self.cfg, 0)
        port = srv.server_port
        worker = closer = None

        def request(cookie, body):
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
            try:
                conn.request("POST", f"/api/tasks/{tid}/execute-text", body=json.dumps(body),
                             headers={"Cookie": cookie, "Origin": f"http://127.0.0.1:{port}",
                                      "X-AI-Studio": "1", "Content-Type": "application/json"})
                response = conn.getresponse()
                answers.append((response.status, json.loads(response.read())))
            except BaseException as exc:
                errors.append(exc)
            finally:
                conn.close()

        def close_server():
            try:
                srv.shutdown()
                srv.server_close()
            except BaseException as exc:
                errors.append(exc)

        try:
            cookie = login_test_cookie(self.cfg, port)
            plan = selected_text_preview(self.cfg, self.db, self.db.task(tid))
            body = {"confirm": True, "digest": plan["confirmation_digest"], "max_micros": 50000}
            with patch("ai_studio.llm.make_llm", return_value=client), patch.object(
                    client, "complete", side_effect=complete), patch.object(
                    auth, "stop_session", side_effect=stop_session):
                worker = threading.Thread(target=request, args=(cookie, body))
                worker.start()
                try:
                    self.assertTrue(entered.wait(5), "transport non entré")
                    closer = threading.Thread(target=close_server)
                    closer.start()
                    self.assertTrue(revoked.wait(5), "session non révoquée")
                    self.assertTrue(closer.is_alive(), "fermeture prématurée")
                    with self.assertRaises(MaintenanceBusy):
                        execution_mode_gate(self.cfg.db_path)
                finally:
                    release.set()
                    worker.join(20)
                    if closer is not None:
                        closer.join(20)
                self.assertFalse(worker.is_alive())
                self.assertIsNotNone(closer)
                self.assertFalse(closer.is_alive())
                self.assertFalse(errors, repr(errors))
                self.assertEqual(len(answers), 1)
                self.assertEqual(answers[0][0], 200)
                self.assertEqual(answers[0][1]["task"]["result"], "Résultat avant fermeture")
                self.assertEqual(len(client.calls), 1)
        finally:
            release.set()
            if worker is not None:
                worker.join(20)
            if closer is not None:
                closer.join(20)
            else:
                srv.shutdown()
                srv.server_close()
        with execution_mode_gate(self.cfg.db_path):
            pass
        self.assertEqual(self.db.task(tid)["status"], "done")
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM budget_operations")[0], 1)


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
