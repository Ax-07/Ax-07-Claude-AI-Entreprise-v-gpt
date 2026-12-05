"""Tests de l'API locale et du tableau de bord (serveur réel sur un port aléatoire, sans appel aux IA)."""
import http.client
import json
import os
import shutil
import tempfile
import threading
import unittest
import unittest.mock
from pathlib import Path

from ai_studio.config import load_config
from ai_studio.db import DB
from ai_studio.server import make_server


def login_test_cookie(cfg, port):
    """Fixture via le vrai bootstrap HTTP, jamais injection d'une clé maîtresse."""
    from ai_studio.auth import login_url, cookie_name
    from urllib.parse import urlsplit
    link = urlsplit(login_url(cfg, f"http://127.0.0.1:{port}"))
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        conn.request("GET", link.path + "?" + link.query)
        response = conn.getresponse()
        response.read()
        if response.status != 303:
            raise AssertionError("Bootstrap de recette refusé")
        cookie = response.getheader("Set-Cookie").split(";", 1)[0]
        if not cookie.startswith(cookie_name(port) + "="):
            raise AssertionError("Cookie de recette divergent")
        return cookie
    finally:
        conn.close()


class ServerBase(unittest.TestCase):
    """Serveur réel et fonctions d'appel (sans test : les classes de tests en héritent sans dupliquer)."""
    def setUp(self):
        env = unittest.mock.patch.dict(os.environ, {}, clear=False)
        env.start(); self.addCleanup(env.stop)
        for k in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "BRAVE_API_KEY", "OPENAI_BASE_URL", "STRIPE_SECRET_KEY"):
            os.environ.pop(k, None)
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.cfg = load_config(self.dir)
        self.cfg.data["security"]["daily_review"] = False   # revue quotidienne testée à part
        self.cfg.data["finance"] = {"daily_review": False}
        self.db = DB(self.cfg.db_path)
        self.addCleanup(self.db.conn.close)
        self.srv = make_server(self.cfg, 0)
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)

    def owner_cookie(self):
        if not getattr(self, "_owner_cookie", None):
            self._owner_cookie = login_test_cookie(self.cfg, self.port)
        return self._owner_cookie

    def req(self, method, path, body=None, headers=None, host=None, session=True):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = {"Host": host or f"127.0.0.1:{self.port}"}
        if session:
            h["Cookie"] = self.owner_cookie()
        if body is not None:
            h["Content-Type"] = "application/json"
        h.update(headers or {})
        c.request(method, path, body=json.dumps(body) if body is not None else None, headers=h)
        r = c.getresponse()
        raw = r.read()
        c.close()
        ctype = r.getheader("Content-Type") or ""
        return r.status, (json.loads(raw) if "json" in ctype else raw.decode("utf-8")), r

    def post(self, path, body):
        return self.req("POST", path, body, {"X-AI-Studio": "1"})


class ServerTest(ServerBase):

    def test_http_invalid_lengths_are_rejected_before_body_read(self):
        for raw in ("-1", "abc", "+2", "1, 2"):
            with self.subTest(length=raw):
                st, _, _ = self.req("POST", "/api/objectives", {},
                                    {"X-AI-Studio": "1", "Content-Length": raw})
                self.assertEqual(st, 400)
        self.assertEqual(self.req("POST", "/api/objectives", {},
                         {"X-AI-Studio": "1", "Content-Length": "100001"})[0], 413)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM objectives")[0], 0)
        self.assertEqual(self.req("GET", "/api/status")[0], 200)

    def test_http_invalid_numeric_queries_are_400(self):
        for path in ("/api/tasks?limit=abc", "/api/chat?thread=abc",
                     "/api/library?id=abc", "/api/insights?days=abc",
                     "/api/events?since=abc", "/api/events?limit=abc",
                     "/api/events?since=999999999999999999999"):
            with self.subTest(path=path):
                self.assertEqual(self.req("GET", path)[0], 400)
        self.assertEqual(self.req("GET", "/api/tasks?limit=1")[0], 200)

    def test_http_internal_error_diagnostic_does_not_log_secrets(self):
        with unittest.mock.patch("ai_studio.server.status",
                                 side_effect=RuntimeError("SECRET-FIXTURE-DO-NOT-LOG")):
            with self.assertLogs("ai_studio.server", level="ERROR") as captured:
                st, body, _ = self.req("GET", "/api/status?private=SECRET-QUERY")
        self.assertEqual(st, 500)
        self.assertEqual(body["error"], "Erreur interne du serveur.")
        self.assertRegex(body["incident"], r"^[0-9a-f]{32}$")
        logged = " ".join(captured.output)
        self.assertIn(body["incident"], logged)
        self.assertIn("RuntimeError", logged)
        self.assertIn("dispatch:status", logged)
        self.assertNotIn("SECRET-", logged + str(body))
        self.assertNotIn(str(self.dir), logged)
        self.assertEqual(self.req("GET", "/api/status")[0], 200)

    def test_http_idle_connection_times_out(self):
        import socket
        cls = self.srv.RequestHandlerClass
        self.assertEqual(cls.timeout, 30)
        with unittest.mock.patch.object(cls, "timeout", 0.2):
            with socket.create_connection(("127.0.0.1", self.port), timeout=5) as conn:
                conn.sendall(b"GET /api/status HTTP/1.1\r\nHost:")
                self.assertEqual(conn.recv(1), b"")
        self.assertEqual(self.req("GET", "/api/status")[0], 200)

    def _slow_input(self, prefix, fragment):
        """Sonde locale bornée : l'entrée continue mais ne devient jamais complète."""
        import socket
        import time
        with socket.create_connection(("127.0.0.1", self.port), timeout=3) as conn:
            conn.sendall(prefix)
            conn.settimeout(0.06)
            start = time.monotonic()
            attempts = 0
            received = bytearray()
            closed = False
            while time.monotonic() - start < 3:
                try:
                    if not received:
                        conn.sendall(fragment)
                        attempts += 1
                    chunk = conn.recv(4096)
                    if not chunk:
                        closed = True
                        break
                    received.extend(chunk)
                except socket.timeout:
                    continue
                except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
                    closed = True
                    break
            self.assertTrue(closed, "Connexion encore ouverte malgré l'échéance absolue")
            self.assertGreaterEqual(attempts, 2, "Sonde sans trafic continu")
            self.assertLess(time.monotonic() - start, 3.5)
            if received:
                self.assertRegex(bytes(received), rb"^HTTP/1\.[01] [45][0-9][0-9] ")
            return bytes(received)

    def test_http_slow_headers_have_absolute_deadline(self):
        cls = self.srv.RequestHandlerClass
        self.assertEqual(cls.request_header_seconds, 15)
        with unittest.mock.patch.object(cls, "timeout", 5), \
                unittest.mock.patch.object(cls, "request_header_seconds", 0.6):
            prefix = f"GET /api/status HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\nX-Test:".encode("ascii")
            self.assertEqual(self._slow_input(prefix, b"a"), b"")
        self.assertEqual(self.req("GET", "/api/status")[0], 200)

    def test_http_slow_bodies_have_absolute_deadline_before_dispatch(self):
        cls = self.srv.RequestHandlerClass
        self.assertEqual(cls.request_body_seconds, 60)
        self.assertEqual(cls.media_upload_seconds, 600)
        cookie = self.owner_cookie()
        for path in ("/api/objectives", "/api/automation/workflows"):
            with self.subTest(path=path), \
                    unittest.mock.patch.object(cls, "timeout", 5), \
                    unittest.mock.patch.object(cls, "request_body_seconds", 0.6), \
                    unittest.mock.patch("ai_studio.automation.http_api.dispatch") as dispatch:
                prefix = (f"POST {path} HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\n"
                          f"Origin: http://127.0.0.1:{self.port}\r\nCookie: {cookie}\r\n"
                          "X-AI-Studio: 1\r\nContent-Type: application/json\r\n"
                          "Content-Length: 1024\r\n\r\n{").encode("ascii")
                self._slow_input(prefix, b" ")
                dispatch.assert_not_called()
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM objectives")[0], 0)
        self.assertEqual(self.req("GET", "/api/status")[0], 200)

    def test_http_read_deadline_does_not_limit_media_response(self):
        import time
        from hashlib import sha256
        cls = self.srv.RequestHandlerClass
        cookie = self.owner_cookie()
        data = b"fixture-media-response"
        folder = Path(self.cfg.data_dir) / "videos"
        folder.mkdir(parents=True, exist_ok=True)
        media = folder / "fixture.mp4"
        media.write_bytes(data)
        aid = self.db.add_approval("systeme", None, "youtube_upload",
                                   {"file": str(media), "sha256": sha256(data).hexdigest()}, "Test")
        preview = cls._preview
        observed = []

        def delayed(handler, *args, **kwargs):
            observed.append(handler.connection.gettimeout())
            # Le traitement/sortie dépasse le délai d'entrée raccourci.
            time.sleep(0.4)
            return preview(handler, *args, **kwargs)

        with unittest.mock.patch.object(cls, "request_body_seconds", 0.1), \
                unittest.mock.patch.object(cls, "_preview", delayed):
            conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
            try:
                conn.request("GET", f"/api/approvals/{aid}/video", headers={"Cookie": cookie})
                response = conn.getresponse()
                self.assertEqual(response.status, 200)
                self.assertEqual(response.getheader("Content-Type"), "video/mp4")
                self.assertEqual(response.read(), data)
            finally:
                conn.close()
        self.assertEqual(observed, [30.0])
        self.assertEqual(self.req("GET", "/api/status")[0], 200)

    def test_approval_media_previews_confined_even_with_matching_hash(self):
        from hashlib import sha256
        from ai_studio.server import ApiError, media_preview, video_preview
        data = b"fixture-media"
        outside = self.cfg.workspace / "outside.png"
        outside.parent.mkdir(parents=True, exist_ok=True)
        outside.write_bytes(data)
        for action, folder, ext, preview in (
            ("media", "medias", ".png", media_preview),
            ("youtube_upload", "videos", ".mp4", video_preview),
        ):
            with self.subTest(action=action):
                payload = {"file": str(outside), "sha256": sha256(data).hexdigest()}
                aid = self.db.add_approval("systeme", None, action, payload, "Test")
                with self.assertRaises(ApiError) as denied:
                    preview(self.cfg, self.db, aid)
                self.assertEqual(denied.exception.status, 404)
                inside = Path(self.cfg.data_dir) / folder / ("fixture" + ext)
                inside.parent.mkdir(parents=True, exist_ok=True)
                inside.write_bytes(data)
                payload["file"] = str(inside)
                aid = self.db.add_approval("systeme", None, action, payload, "Test")
                result = preview(self.cfg, self.db, aid)
                self.assertEqual(result[0] if isinstance(result, tuple) else result, data)
                # Refus réel d'un répertoire traversant la frontière : lien
                # symbolique POSIX ou jonction NTFS, pas de skip Windows.
                alias = inside.parent / "outside-link"
                if os.name == "nt":
                    import subprocess
                    subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J", str(alias), str(outside.parent)],
                                   check=True, capture_output=True, timeout=10)
                else:
                    alias.symlink_to(outside.parent, target_is_directory=True)
                try:
                    payload["file"] = str(alias / outside.name)
                    aid = self.db.add_approval("systeme", None, action, payload, "Test")
                    with self.assertRaises(ApiError) as linked:
                        preview(self.cfg, self.db, aid)
                    self.assertEqual(linked.exception.status, 404)
                finally:
                    if os.name == "nt":
                        alias.rmdir()
                    else:
                        alias.unlink()

    def test_html_preview_disallows_external_assets(self):
        aid = self.db.add_approval("atelier", None, "publish_page",
                    {"html": '<img src="https://example.invalid/pixel.png">'}, "Test")
        st, _, response = self.req("GET", f"/api/approvals/{aid}/preview")
        self.assertEqual(st, 200)
        csp = response.getheader("Content-Security-Policy")
        self.assertIn("img-src 'self' data:", csp)
        self.assertIn("font-src 'self' data:", csp)
        self.assertIn("sandbox", csp)
        self.assertNotIn("https:", csp)

    def test_v2_queue_keeps_old_priority_tasks(self):
        old = self.db.add_task("Priorité ancienne", "data", priority=1)
        for i in range(45):
            self.db.set_task(self.db.add_task(f"Terminée {i}", "data"), status="done")
        running = self.db.add_task("En cours", "support", priority=5)
        self.db.set_task(running, status="running")
        self.db.add_task("Moins urgente", "support", priority=4)
        st, rows, _ = self.req("GET", "/api/queue")
        self.assertEqual(st, 200)
        self.assertEqual([r["id"] for r in rows[:2]], [running, old])
        self.assertEqual(self.req("GET", "/api/queue", session=False)[0], 401)

    def test_v2_order_dossier_and_mission_history(self):
        from ai_studio.db import iso
        stamp = iso()
        for ident, email, live in (("one", "a@example.invalid", 1), ("two", "a@example.invalid", 0), ("three", "b@example.invalid", 1)):
            self.db.run("INSERT INTO sales(id,created_at,amount,currency,customer_email,livemode,recorded_at,stage) VALUES (?,?,?,?,?,?,?,?)",
                        (ident,stamp,12,"EUR",email,live,stamp,"a_livrer"))
        n = self.db.one("SELECT rowid FROM sales WHERE id='one'")[0]
        t = self.db.add_task("Livraison fictive", "support", order_ref=n)
        aid = self.db.add_approval("support", t, "decision", {"question":"Test"}, "test")
        self.db.log("support", "info", "Événement fictif", t)
        self.db.run("INSERT INTO inbox(from_addr,subject,body,recorded_at) VALUES (?,?,?,?)", ("a@example.invalid","Question","Texte fictif",stamp))
        st, d, _ = self.req("GET", f"/api/sales/{n}")
        self.assertEqual(st, 200)
        self.assertEqual(len(d["orders"]), 1)
        self.assertEqual(d["messages"][0]["subject"], "Question")
        self.assertEqual(d["tasks"][0]["id"], t)
        st, m, _ = self.req("GET", f"/api/missions/commande/{n}")
        self.assertEqual(st, 200)
        self.assertEqual(m["decisions"][0]["id"], aid)
        self.assertTrue(any(e["message"]=="Événement fictif" for e in m["events"]))
        self.assertEqual(self.req("GET", f"/api/sales/{n}", session=False)[0], 401)
        self.assertEqual(self.req("GET", "/api/sales/99999")[0], 404)

    def test_v2_progress_and_cohort_exclude_tests(self):
        from ai_studio.db import iso
        stamp = iso()
        t = self.db.add_task("Résultat contrôlé", "data")
        self.db.set_task(t, status="done", outcome="verified")
        self.db.run("INSERT INTO prospects(email,first_contact_at,replied_at,created_at,updated_at) VALUES (?,?,?,?,?)",
                    ("demo@example.invalid",stamp,stamp,stamp,stamp))
        self.db.run("INSERT INTO sales(id,created_at,amount,currency,customer_email,livemode,recorded_at) VALUES (?,?,?,?,?,?,?)",
                    ("test-sale",stamp,100,"EUR","demo@example.invalid",0,stamp))
        _, before, _ = self.req("GET", "/api/status")
        self.assertEqual(before["xp"], 10)
        self.assertEqual(before["real_revenue_month"], 0)
        _, d, _ = self.req("GET", "/api/insights")
        self.assertEqual((d["commercial"]["contacted"], d["commercial"]["answered"], d["commercial"]["paid"]), (1,1,0))
        self.db.run("INSERT INTO sales(id,created_at,amount,currency,customer_email,livemode,recorded_at) VALUES (?,?,?,?,?,?,?)",
                    ("real-sale",stamp,50,"EUR","demo@example.invalid",1,stamp))
        _, after, _ = self.req("GET", "/api/status")
        self.assertEqual(after["xp"], 110)
        self.assertEqual(after["real_revenue_month"], 50)
        _, d, _ = self.req("GET", "/api/insights")
        self.assertEqual(d["commercial"]["paid"], 1)

    def test_v2_download_attachment(self):
        self.cfg.workspace.mkdir(parents=True, exist_ok=True)
        (self.cfg.workspace / "test.html").write_text("<script>alert(1)</script>", encoding="utf-8")
        st, content, headers = self.req("GET", "/api/download?path=test.html")
        self.assertEqual(st, 200)
        self.assertEqual(content, "<script>alert(1)</script>")
        self.assertIn("attachment", headers.getheader("Content-Disposition"))
        self.assertEqual(headers.getheader("Content-Type"), "application/octet-stream")
        self.assertEqual(self.req("GET", "/api/download?path=../secret")[0], 400)
        self.assertEqual(self.req("GET", "/api/download?path=test.html", session=False)[0], 401)

    def test_agent_rules_list_and_remove(self):
        rid = self.db.run("INSERT INTO agent_rules(agent, rule, created_at) VALUES ('ventes', 'Consulte list_prospects avant tout email.', '2026-11-28T10:00:00+00:00')")
        st, rules, _ = self.req("GET", "/api/agent-rules")
        self.assertEqual((st, rules[0]["agent"]), (200, "ventes"))
        st, r, _ = self.post(f"/api/agent-rules/{rid}/remove", {})
        self.assertEqual((st, r["ok"]), (200, True))
        self.assertEqual(self.req("GET", "/api/agent-rules")[1], [])
        self.assertEqual(self.post(f"/api/agent-rules/{rid}/remove", {})[0], 404)

    def test_library(self):
        self.db.cache_put("search", "FR|boulangeries lyon", "recherche", None, "1. Boulangeries à Lyon https://exemple.fr")
        self.db.cache_put("page", "https://martin.fr/", "atelier", None, "Pain au levain")
        st, lib, _ = self.req("GET", "/api/library")
        self.assertEqual((st, lib["total"], lib["searches"]), (200, 2, 1))
        self.assertEqual(lib["items"][1]["key"], "boulangeries lyon")
        st, lib, _ = self.req("GET", "/api/library?q=levain")
        self.assertEqual([i["kind"] for i in lib["items"]], ["page"])
        st, item, _ = self.req("GET", "/api/library?id=%d" % lib["items"][0]["id"])
        self.assertEqual(item["content"], "Pain au levain")

    def test_dashboard_csp_hash_and_cache_revalidation(self):
        from ai_studio import server
        st, html, response = self.req("GET", "/")
        self.assertEqual(st, 200)
        csp = response.getheader("Content-Security-Policy")
        script = next(x for x in csp.split(";") if x.strip().startswith("script-src "))
        self.assertIn("'sha256-", script)
        self.assertNotIn("'unsafe-inline'", script)
        self.assertNotIn("'unsafe-eval'", script)
        self.assertNotIn("https:", csp)
        self.assertNotIn("fonts.googleapis.com", html)
        self.assertEqual(self.req("GET", "/", headers={"If-None-Match": response.getheader("ETag")})[2].getheader("Content-Security-Policy"), csp)
        with self.assertRaises(server.ApiError) as refused:
            server._dashboard_csp(html.replace("<script>", "<script>/* modifié */", 1).encode("utf-8"))
        self.assertEqual(refused.exception.status, 503)

    def test_dashboard_page_is_served_with_security_headers(self):
        st, html, r = self.req("GET", "/")
        self.assertEqual(st, 200)
        self.assertIn("Command HQ", html)
        self.assertIn("frame-ancestors 'none'", r.getheader("Content-Security-Policy"))
        self.assertEqual(r.getheader("X-Frame-Options"), "DENY")

    def test_status_and_agents_reflect_database(self):
        oid = self.db.add_objective("Objectif test")
        t = self.db.add_task("Étude", "recherche", objective_id=oid)
        self.db.set_task(t, status="done", result="ok")
        self.db.add_task("Suite", "ventes")
        self.db.add_cost("recherche", t, "gpt-6-luna", 1000, 100, 1, 0.01)
        st, s, _ = self.req("GET", "/api/status")
        self.assertEqual(st, 200)
        self.assertEqual(s["tasks"]["done"], 1)
        self.assertIsNone(s["verified_rate"])
        self.assertEqual(s["orders_to_deliver"], 0)
        self.assertEqual(s["real_revenue_month"], 0)
        self.assertIn("approval_counts", s)
        self.assertIn("test_mode", s)
        self.assertEqual(s["tasks"]["pending"], 1)
        self.assertEqual(s["xp"], 0)
        self.assertTrue(s["xp_breakdown"])
        self.assertAlmostEqual(s["budget"]["day"], 0.01)
        self.assertEqual(s["objective"]["tasks_done"], 1)
        self.assertFalse(s["engine"]["running"])
        st, ag, _ = self.req("GET", "/api/agents")
        by = {a["name"]: a for a in ag}
        self.assertEqual(len(ag), 14)
        self.assertEqual(by["video"]["division"], "Division production")
        self.assertEqual(by["atelier"]["division"], "Division production")
        self.assertEqual(by["data"]["division"], "Tech & Données")
        self.assertEqual(by["securite"]["division"], "Tech & Données")
        self.assertEqual(by["finance"]["division"], "Direction")
        self.assertEqual(by["recherche"]["done"], 1)
        self.assertEqual((by["recherche"]["level"], by["ventes"]["level"]), (1, 1))   # 10 tâches réussies par niveau
        for i in range(10):
            self.db.set_task(self.db.add_task(f"T{i}", "recherche"), status="done", result="ok", outcome="verified")
        st, ag, _ = self.req("GET", "/api/agents")
        self.assertEqual({a["name"]: a for a in ag}["recherche"]["level"], 2)
        self.assertEqual(by["ventes"]["state"], "waiting")

    def test_studio_and_maintenance_are_read_only_views(self):
        st, studio, _ = self.req("GET", "/api/studio")
        self.assertEqual(st, 200)
        self.assertIn("channels", studio)
        self.assertEqual(studio["videos"], [])
        self.assertEqual(studio["medias"], [])
        self.assertTrue(all("token_env" not in ch for ch in studio["channels"]))
        st, maintenance, _ = self.req("GET", "/api/maintenance")
        self.assertEqual(st, 200)
        self.assertIn("backups", maintenance)
        self.assertIn("engine", maintenance)
        _, agents, _ = self.req("GET", "/api/agents")
        self.assertIn("mission", agents[0])
        self.assertIn("granted_tools", agents[0])

    def test_engine_heartbeat(self):
        from ai_studio.db import iso
        self.db.kv_set("last_cycle_at", iso())
        _, s, _ = self.req("GET", "/api/status")
        self.assertTrue(s["engine"]["running"])

    def test_post_requires_custom_header(self):
        st, body, _ = self.req("POST", "/api/objectives", {"text": "Objectif pirate"})
        self.assertEqual(st, 403)
        self.assertEqual(self.db.one("SELECT COUNT(*) FROM objectives")[0], 0)

    def test_foreign_host_rejected(self):
        st, _, _ = self.req("GET", "/api/status", host="evil.example.com")
        self.assertEqual(st, 403)

    def test_approve_from_dashboard(self):
        tid = self.db.add_task("Question", "pdg")
        aid = self.db.add_approval("pdg", tid, "decision", {"question": "On lance ?"}, "On lance ?")
        _, lst, _ = self.req("GET", "/api/approvals")
        self.assertEqual(lst[0]["payload"]["question"], "On lance ?")
        st, r, _ = self.post(f"/api/approvals/{aid}", {"decision": "approve", "note": "Oui"})
        self.assertEqual(st, 200)
        self.assertIn("Oui", r["message"])
        self.assertEqual(r["status"], "approved")
        self.assertEqual(self.db.approval(aid)["status"], "approved")
        follow = self.db.q("SELECT * FROM tasks WHERE created_by='proprietaire'")
        self.assertEqual(follow[0]["agent"], "pdg")
        st, _, _ = self.post(f"/api/approvals/{aid}", {"decision": "maybe"})
        self.assertEqual(st, 400)

    def test_objectives_and_retry(self):
        st, r, _ = self.post("/api/objectives", {"text": "Concevoir une offre"})
        self.assertEqual(st, 200)
        oid = r["id"]
        tid = self.db.add_task("Revue", "pdg", objective_id=oid)
        st, _, _ = self.post(f"/api/objectives/{oid}", {"status": "paused"})
        self.assertEqual(self.db.task(tid)["status"], "blocked")
        st, _, _ = self.post(f"/api/tasks/{tid}/retry", {})
        self.assertEqual(st, 200)
        self.assertEqual(self.db.task(tid)["status"], "pending")
        st, _, _ = self.post(f"/api/tasks/{tid}/retry", {})
        self.assertEqual(st, 400)
        _, objs, _ = self.req("GET", "/api/objectives")
        self.assertEqual(objs[0]["status"], "paused")

    def test_task_detail_events_and_filters(self):
        tid = self.db.add_task("Étude", "recherche", "consigne")
        self.db.log("recherche", "tool", "brave_search(...)", tid)
        child = self.db.add_task("Sous-tâche", "ventes", parent_id=tid)
        _, d, _ = self.req("GET", f"/api/tasks/{tid}")
        self.assertEqual(d["description"], "consigne")
        self.assertEqual(d["children"][0]["id"], child)
        self.assertEqual(len(d["events"]), 1)
        _, lst, _ = self.req("GET", "/api/tasks?agent=ventes")
        self.assertEqual([t["id"] for t in lst], [child])
        st, _, _ = self.req("GET", "/api/tasks/999")
        self.assertEqual(st, 404)
        _, ev, _ = self.req("GET", "/api/events?since=0")
        self.assertEqual(ev[0]["message"], "brave_search(...)")

    def test_journal_paginates_beyond_browser_cache(self):
        for i in range(225):
            self.db.log("atelier", "file", f"Fichier {i}")
        self.db.log("atelier", "tool", "Appel technique")
        st, page, _ = self.req("GET", "/api/events?journal=1&limit=100&importance=nontechnical")
        self.assertEqual(st, 200)
        self.assertEqual(len(page["items"]), 100)
        seen = [e["id"] for e in page["items"]]
        self.db.log("atelier", "file", "Nouveau pendant la consultation")
        while page["next_before"] is not None:
            st, page, _ = self.req("GET", "/api/events?journal=1&limit=100&importance=nontechnical&before=" + str(page["next_before"]))
            self.assertEqual(st, 200)
            seen.extend(e["id"] for e in page["items"])
        self.assertEqual(len(seen), 225)
        self.assertEqual(seen, sorted(set(seen), reverse=True))
        _, old, _ = self.req("GET", "/api/events?limit=1")
        self.assertIsInstance(old, list)
        self.assertEqual(old[0]["message"], "Nouveau pendant la consultation")

    def test_journal_filters_combined_and_mission_exact(self):
        oid = self.db.add_objective("Catalogue interne")
        other = self.db.add_objective("Autre mission")
        t = self.db.add_task("PDF", "atelier", objective_id=oid)
        t2 = self.db.add_task("Autre", "atelier", objective_id=other)
        long = "Échec " + "détail " * 80
        self.db.log("atelier", "error", long, t)
        self.db.log("atelier", "error", "Autre dossier", t2)
        self.db.log("finance", "error", "Autre agent", t)
        self.db.log("atelier", "file", "Fichier", t)
        self.db.log("atelier", "tool", "Outil", t)
        self.db.log("pdg", "mission", f"Mission objectif #{oid} : relance")
        self.db.log("pdg", "mission", f"Mission objectif #{oid}0 : autre")
        st, page, _ = self.req("GET", f"/api/events?journal=1&agent=atelier&kind=error&importance=alert&mission=objectif:{oid}")
        self.assertEqual(st, 200)
        self.assertEqual([e["message"] for e in page["items"]], [long])
        self.assertEqual(page["items"][0]["task_id"], t)
        self.assertEqual(page["items"][0]["mission"]["id"], oid)
        _, page, _ = self.req("GET", f"/api/events?journal=1&kind=mission&mission=objectif:{oid}")
        self.assertEqual([e["message"] for e in page["items"]], [f"Mission objectif #{oid} : relance"])
        _, page, _ = self.req("GET", "/api/events?journal=1&importance=technical")
        self.assertEqual([e["message"] for e in page["items"]], ["Outil"])

    def test_journal_catalog_validation_and_auth(self):
        self.db.log("atelier", "file", "Catalogue")
        st, catalog, _ = self.req("GET", "/api/events?journal=1&catalog=1")
        self.assertEqual(st, 200)
        self.assertIn("atelier", catalog["agents"])
        self.assertIn("file", catalog["kinds"])
        for suffix in ("before=-1", "before=abc", "importance=unknown", "mission=objectif:0", "mission=commande:9999999999999999999"):
            with self.subTest(suffix=suffix):
                self.assertEqual(self.req("GET", "/api/events?journal=1&"+suffix)[0], 400)
        self.assertNotEqual(self.req("GET", "/api/events?journal=1&catalog=1", session=False)[0], 200)

    def test_files_are_sandboxed(self):
        (self.cfg.workspace / "recherche").mkdir(parents=True, exist_ok=True)
        (self.cfg.workspace / "recherche" / "rapport.md").write_text("# Rapport\nété", encoding="utf-8")
        _, fl, _ = self.req("GET", "/api/files")
        self.assertEqual(fl[0]["path"], "recherche/rapport.md")
        _, f, _ = self.req("GET", "/api/file?path=recherche/rapport.md")
        self.assertIn("été", f["content"])
        st, _, _ = self.req("GET", "/api/file?path=../../config.json")
        self.assertEqual(st, 400)
        st, _, _ = self.req("GET", "/../ai_studio/server.py")
        self.assertEqual(st, 404)

    def test_costs(self):
        self.db.add_cost("pdg", None, "gpt-6.1-terra", 1000, 100, 0, 0.02)
        _, c, _ = self.req("GET", "/api/costs")
        self.assertEqual(c["by_agent"][0]["agent"], "pdg")
        self.assertEqual(len(c["days"]), 1)


    def test_zip_and_html_preview(self):
        import zipfile
        from test_quality import GOOD, site
        d = self.cfg.workspace / "livraisons" / "commande-1" / "site"
        site(d, {"css/style.css": "body{color:red}", "app.txt": "x"})
        with zipfile.ZipFile(d.parent / "site.zip", "w") as z:
            for f in d.rglob("*"):
                z.write(f, "site/" + f.relative_to(d).as_posix())
        (d.parent / "rapport.html").write_text(GOOD, encoding="utf-8")
        a1 = self.db.add_approval("support", None, "send_email", {"to": "a@b.fr", "subject": "s", "body": "b", "attachment": "livraisons/commande-1/site.zip"}, "r")
        a2 = self.db.add_approval("support", None, "send_email", {"to": "a@b.fr", "subject": "s", "body": "b", "attachment": "livraisons/commande-1/rapport.html"}, "r")
        st, body, r = self.req("GET", f"/api/approvals/{a1}/livrable/index.html")
        self.assertEqual(st, 200); self.assertIn("Boulangerie Martin", body)
        self.assertIn("sandbox", r.getheader("Content-Security-Policy"))
        st, body, r = self.req("GET", f"/api/approvals/{a1}/livrable/css/style.css")
        self.assertEqual((st, r.getheader("Content-Type")), (200, "text/css; charset=utf-8"))
        self.assertEqual(self.req("GET", f"/api/approvals/{a1}/livrable/../../../secret.html")[0], 404)
        self.assertEqual(self.req("GET", f"/api/approvals/{a1}/livrable/absent.html")[0], 404)
        st, body, _ = self.req("GET", f"/api/approvals/{a2}/livrable")
        self.assertEqual(st, 200); self.assertIn("four à bois", body)


class MaquetteTest(ServerBase):
    def test_map_assets_served_compressed(self):
        import gzip as gz
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request("GET", "/carte.svg", headers={"Host": f"127.0.0.1:{self.port}", "Accept-Encoding": "gzip"})
        r = c.getresponse(); raw = r.read(); c.close()
        self.assertEqual(r.status, 200)
        self.assertEqual(r.getheader("Content-Encoding"), "gzip")
        svg = gz.decompress(raw).decode("utf-8")
        self.assertLess(len(raw), len(svg) / 3)
        self.assertNotIn("{{", svg)
        # quartiers par pôle, un bâtiment par agent (3 au choix, 6 pour le Data Core), 2 terrains réservés
        from ai_studio.agents import ROLES
        st, meta, _ = self.req("GET", "/carte.json")
        self.assertEqual(st, 200)
        self.assertEqual(sorted(a for ags in meta["agents_of_pole"].values() for a in ags), sorted(ROLES))
        self.assertEqual(meta["agents_of_pole"]["hq"], ["pdg", "chef_projet"])                # les chefs de projet logent au HQ
        for p in meta["poles"]:
            letters = "ABCDEF" if p["id"] == "data" else "ABC"
            self.assertEqual("".join(v["L"] for v in p["variants"]), letters)
            for v in letters:
                self.assertIn(f'class="bld" data-pole="{p["id"]}" data-variant="{v}"', svg)
            self.assertIn(f'class="office" data-pole="{p["id"]}"', svg)
        q = {x["id"]: x for x in meta["quarters"]}
        self.assertEqual(q["commercial"]["poles"], ["marketing", "sales", "support", "ecommerce"])
        self.assertEqual(sorted(q["tech"]["poles"]), ["auto", "data", "infra", "security"])
        self.assertEqual(sorted(q["direction"]["poles"]), ["finance", "hq", "legal", "rh"])
        # plateau « ville » : enseigne à l'avant de chaque îlot, pas de nom de code (rester professionnel)
        for p in meta["poles"]:
            self.assertNotIn("code", p)
            self.assertIn(">%s</text>" % p["name"].upper(), svg)
        # case centrale : place de rassemblement avec un personnage par agent (affiché quand il est au repos)
        from ai_studio.agents import ROLES as R2
        for name in R2:
            self.assertIn('class="idle" data-agent="%s"' % name, svg)
        # chaque pôle occupe un coin de 4 emplacements
        slots = {k: len(q[k]["poles"]) + q[k]["free"] for k in ("direction", "commercial", "production", "tech")}
        planned = {p["id"] for p in meta["poles"] if p["planned"]}
        self.assertEqual(planned, {"ecommerce", "infra", "auto"})               # bâtiments des divisions en préparation (RH : auditeur)
        self.assertEqual((meta["agents_of_pole"]["video"], meta["agent_of_pole"]["video"]), (["video"], "video"))   # Studio vidéo actif
        self.assertEqual(set(slots.values()), {4})

    def test_static_files_revalidated_not_stale(self):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request("GET", "/carte.svg", headers={"Host": f"127.0.0.1:{self.port}"})
        r = c.getresponse(); r.read()
        etag = r.getheader("ETag")
        self.assertEqual(r.getheader("Cache-Control"), "no-cache")     # jamais d'ancienne carte après une mise à jour
        self.assertTrue(etag)
        c.request("GET", "/carte.svg", headers={"Host": f"127.0.0.1:{self.port}", "If-None-Match": etag})
        r = c.getresponse(); body = r.read(); c.close()
        self.assertEqual((r.status, body), (304, b""))

    def test_activities_api(self):
        st, _, _ = self.post("/api/objectives", {"text": "Lancer la boutique", "activity": "ecommerce"})
        self.assertEqual(st, 200)
        st, _, _ = self.post("/api/objectives", {"text": "Objectif inconnu", "activity": "lune"})
        self.assertEqual(st, 400)
        _, objs, _ = self.req("GET", "/api/objectives")
        self.assertEqual(objs[0]["activity"], "ecommerce")
        _, acts, _ = self.req("GET", "/api/activities")
        self.assertEqual([a["id"] for a in acts], ["services", "video", "ecommerce", None])

    def test_page_follows_mockup_sections(self):
        _, html, _ = self.req("GET", "/")
        for s in ("Carte de l’entreprise", "Vue bureaux", "Bâtiment du pôle", "Performance", "Journal d’activité", "Succès",
                  "Escouade d’agents", "File de tâches", "Pipeline de revenus", "Prochains événements", "Niveau du HQ", "Progression globale"):
            self.assertIn(s, html)
        self.assertNotIn("__ICONS__", html)

    def test_map_settings_persist(self):
        _, m, _ = self.req("GET", "/api/map")
        self.assertEqual(m["view"], "ville")
        st, m, _ = self.post("/api/map", {"pole": "security", "variant": "C"})
        self.assertEqual(st, 200)
        self.post("/api/map", {"view": "bureaux"})
        _, m, _ = self.req("GET", "/api/map")
        self.assertEqual(m, {"variants": {"security": "C"}, "view": "bureaux"})
        st, m, _ = self.post("/api/map", {"pole": "data", "variant": "F"})
        self.assertEqual((st, m["variants"]["data"]), (200, "F"))
        st, _, _ = self.post("/api/map", {"pole": "commercial", "variant": "A"})    # un quartier n'a pas de bâtiment propre
        self.assertEqual(st, 400)
        st, _, _ = self.post("/api/map", {"pole": "support", "variant": "Z"})
        self.assertEqual(st, 400)

    def test_insights_are_real(self):
        from ai_studio.db import iso
        t = self.db.add_task("A", "data"); self.db.set_task(t, status="done")
        t2 = self.db.add_task("B", "data"); self.db.set_task(t2, status="failed")
        self.db.add_cost("data", t, "gpt-6-luna", 10, 10, 0, 0.02)
        self.db.add_objective("Objectif")
        self.db.add_approval("ventes", None, "send_email", {"to": "a@b.fr", "subject": "s", "body": "b"}, "r")
        _, d, _ = self.req("GET", "/api/insights?days=7")
        self.assertEqual(len(d["days"]), 7)
        self.assertEqual(d["done"][-1], 1)
        self.assertEqual(d["success_rate"][-1], 50)
        self.assertEqual(d["verified_rate"][-1], 0)
        self.assertEqual(d["evaluated"][-1], 1)
        self.assertEqual(d["commercial"]["contacted"], 0)
        self.assertAlmostEqual(d["cost"][-1], 0.02)
        self.assertEqual({p["stage"]: p["value"] for p in d["pipeline"]}["Emails préparés"], 1)
        self.assertTrue(any("Revue de l'objectif" in s["title"] for s in d["schedule"]))
        _, d30, _ = self.req("GET", "/api/insights?days=30")
        self.assertEqual(len(d30["days"]), 30)

    def test_integrations_voice_default_and_no_secret(self):
        import json
        from unittest.mock import patch
        with patch.dict(os.environ, {"ELEVENLABS_API_KEY": "secret-elevenlabs-test"}, clear=True):
            code, rows, _ = self.req("GET", "/api/integrations")
        self.assertEqual(code, 200)
        by = {i.get("id"): i for i in rows}
        self.assertTrue(by["elevenlabs"]["ok"])
        self.assertTrue(by["elevenlabs"]["default"])
        self.assertFalse(by["openai-tts"]["ok"])
        self.assertNotIn("secret-elevenlabs-test", json.dumps(rows))
        with patch.dict(os.environ, {}, clear=True):
            code, rows, _ = self.req("GET", "/api/integrations")
        self.assertFalse(next(i for i in rows if i.get("id") == "elevenlabs")["ok"])

    def test_integrations(self):
        os.environ["BRAVE_API_KEY"] = "x"
        _, lst, _ = self.req("GET", "/api/integrations")
        by = {i["name"]: i["ok"] for i in lst}
        self.assertTrue(by["Brave Search"])
        self.assertFalse(by["Stripe"])


if __name__ == "__main__":
    unittest.main()


class AccessTest(ServerBase):
    """Accès protégé par clé secrète et cookie de session (audit SEC-04)."""

    def test_local_program_without_key_cannot_read_or_act(self):
        aid = self.db.add_approval("ventes", None, "decision", {"question": "On y va ?"}, "r")
        st, body, _ = self.req("GET", "/api/approvals", session=False)
        self.assertEqual(st, 401); self.assertIn("lien", body["error"])
        st, _, _ = self.req("POST", f"/api/approvals/{aid}", {"decision": "approve"}, {"X-AI-Studio": "1"}, session=False)
        self.assertEqual(st, 401)                                    # l'en-tête seul ne suffit plus
        self.assertEqual(self.db.approval(aid)["status"], "pending")

    def test_dashboard_page_requires_session(self):
        st, body, _ = self.req("GET", "/", session=False)
        self.assertEqual(st, 401)
        self.assertIn("Accès protégé", body); self.assertNotIn("renderApprovals", body)
        st, body, _ = self.req("GET", "/")
        self.assertEqual(st, 200); self.assertIn("renderApprovals", body)

    def test_access_link_sets_cookie_and_hides_key(self):
        from ai_studio import auth
        from urllib.parse import urlsplit
        master = auth.get_key(self.cfg)
        st, _, _ = self.req("GET", "/?cle=mauvaise-cle", session=False)
        self.assertEqual(st, 403)
        self.assertEqual(self.req("GET", f"/?cle={master}", session=False)[0], 403)
        # Ni l'ancien cookie, ni un maître placé dans le nouveau cookie.
        for name in (auth.COOKIE, auth.cookie_name(self.port)):
            self.assertEqual(self.req("GET", "/api/status", session=False,
                             headers={"Cookie": f"{name}={master}"})[0], 401)
        link = urlsplit(auth.login_url(self.cfg, f"http://127.0.0.1:{self.port}"))
        self.assertNotIn(master, link.query)
        target = link.path + "?" + link.query
        st, _, response = self.req("GET", target, session=False)
        self.assertEqual((st, response.getheader("Location")), (303, "/"))
        cookie = response.getheader("Set-Cookie")
        for flag in ("HttpOnly", "SameSite=Strict", "Path=/", "Max-Age=28800"):
            self.assertIn(flag, cookie)
        value = cookie.split(";")[0]
        self.assertTrue(value.startswith(auth.cookie_name(self.port) + "="))
        self.assertNotIn(master, cookie)
        self.assertEqual(self.req("GET", "/api/status", headers={"Cookie": value}, session=False)[0], 200)
        self.assertEqual(self.req("GET", target, session=False)[0], 403)
        self.assertEqual(self.req("GET", "/api/status", headers={"Cookie": f"{auth.cookie_name(self.port)}=devine"}, session=False)[0], 401)
        self.assertEqual(self.req("GET", "/index.html", session=False)[0], 401)
        self.assertEqual(self.req("GET", "/studio/../index.html", session=False)[0], 401)

    def test_owner_session_rotation_expiry_and_revoke(self):
        from ai_studio import auth
        from urllib.parse import urlsplit
        session = self.srv.owner_session
        base = f"http://127.0.0.1:{self.port}"
        old = self.owner_cookie()
        old_token = old.split("=", 1)[1]
        new_link = urlsplit(auth.login_url(self.cfg, base))
        self.assertTrue(session.valid(old_token))  # émettre n'est pas encore connecter
        st, _, response = self.req("GET", new_link.path + "?" + new_link.query, session=False)
        self.assertEqual(st, 303)
        new = response.getheader("Set-Cookie").split(";")[0]
        token = new.split("=", 1)[1]
        self.assertNotEqual(new, old)
        self.assertFalse(auth.valid(self.cfg, old_token))
        self.assertEqual(self.req("GET", "/api/status", session=False, headers={"Cookie": old})[0], 401)
        wrong = f"{auth.cookie_name(self.port + 1)}={token}"
        self.assertEqual(self.req("GET", "/api/status", session=False, headers={"Cookie": wrong})[0], 401)
        self.assertFalse(auth.browser_valid(self.cfg, token, self.port + 1))
        self.assertEqual(self.req("POST", "/session/revoke", session=False,
                         headers={"Cookie": new, "X-AI-Studio": "1"})[0], 403)
        self.assertEqual(self.req("POST", "/session/revoke", session=False,
                         headers={"Cookie": new, "X-AI-Studio": "1", "Origin": base})[0], 204)
        self.assertFalse(auth.valid(self.cfg, token))
        fresh = login_test_cookie(self.cfg, self.port)
        with unittest.mock.patch("ai_studio.auth.time.monotonic", return_value=session.expiry):
            self.assertEqual(self.req("GET", "/api/status", session=False,
                             headers={"Cookie": fresh})[0], 401)
        pending = urlsplit(auth.login_url(self.cfg, base))
        with unittest.mock.patch("ai_studio.auth.time.monotonic", return_value=session.bootstrap_until):
            self.assertEqual(self.req("GET", pending.path + "?" + pending.query, session=False)[0], 403)
        self.srv.shutdown()
        self.srv.server_close()
        self.assertFalse(auth.valid(self.cfg, fresh.split("=", 1)[1]))
        self.assertTrue(auth.local_valid(self.cfg, auth.get_key(self.cfg)))

    def test_owner_cli_challenge_one_use_and_origin(self):
        from ai_studio import auth
        from urllib.parse import urlsplit
        import subprocess
        import sys
        base = f"http://127.0.0.1:{self.port}"
        master = auth.get_key(self.cfg)
        st, data, _ = self.req("GET", "/session/challenge", session=False)
        self.assertEqual(st, 200)
        nonce = data["challenge"]
        proof = auth.bootstrap_proof(self.cfg, self.port, nonce)
        headers = {"Authorization": f"CommandHQ {nonce}.{proof}"}
        self.assertEqual(self.req("POST", "/session/bootstrap", session=False,
                         headers={**headers, "Origin": base})[0], 403)
        self.assertEqual(self.req("POST", "/session/bootstrap", session=False,
                         headers={"Authorization": "Bearer " + master})[0], 403)
        self.assertEqual(self.req("POST", "/session/bootstrap", session=False,
                         headers=headers)[0], 200)
        self.assertEqual(self.req("POST", "/session/bootstrap", session=False,
                         headers=headers)[0], 403)
        # Le CLI externe ne partage pas le registre en mémoire du serveur.
        result = subprocess.run([sys.executable, "-c",
            "from pathlib import Path; from ai_studio.config import load_config; "
            "from ai_studio.auth import login_url; import sys; "
            "print(login_url(load_config(Path(sys.argv[1])),sys.argv[2]))",
            str(self.cfg.root), base], capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, "CLI propriétaire refusé")
        self.assertNotIn(master, result.stdout + result.stderr)
        link = urlsplit(result.stdout.strip())
        self.assertEqual(link.netloc, urlsplit(base).netloc)
        self.assertEqual(self.req("GET", link.path + "?" + link.query, session=False)[0], 303)
        self.assertEqual(master, auth.get_key(self.cfg))

    def test_creative_keys_cannot_reuse_master_or_browser_credentials(self):
        import base64
        from ai_studio import auth
        from ai_studio.studio.creative_evidence import _key
        from ai_studio.studio.models import StudioError
        master = auth.get_key(self.cfg)
        token = self.owner_cookie().split("=", 1)[1]
        self.assertNotEqual(master, token)
        def decode(value):
            return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
        for key in (decode(master), decode(token)):
            with self.assertRaises(StudioError):
                _key(key, token, self.cfg)
        with self.assertRaises(StudioError):
            _key(decode(token), master, self.cfg)
        self.assertEqual(_key(b"x"*32, token, self.cfg), b"x"*32)

    def test_cross_site_post_refused_even_with_cookie(self):
        aid = self.db.add_approval("ventes", None, "decision", {"question": "On y va ?"}, "r")
        body = {"decision": "approve", "note": "oui"}
        self.assertEqual(self.req("POST", f"/api/approvals/{aid}", body, {"X-AI-Studio": "1", "Origin": "http://evil.example"})[0], 403)
        self.assertEqual(self.req("POST", f"/api/approvals/{aid}", body, {"X-AI-Studio": "1", "Sec-Fetch-Site": "cross-site"})[0], 403)
        self.assertEqual(self.req("POST", f"/api/approvals/{aid}", body)[0], 403)        # sans l'en-tête de la page
        self.assertEqual(self.db.approval(aid)["status"], "pending")
        st, _, _ = self.req("POST", f"/api/approvals/{aid}", body,
                            {"X-AI-Studio": "1", "Origin": f"http://127.0.0.1:{self.port}", "Sec-Fetch-Site": "same-origin"})
        self.assertEqual(st, 200)

    def test_key_is_stable_private_and_out_of_agents_reach(self):
        from ai_studio import auth
        from ai_studio.agents import ROLES
        from ai_studio.tools import ToolContext, run_tool
        k = auth.get_key(self.cfg)
        self.assertEqual(auth.get_key(self.cfg), k)                     # même clé d'un démarrage à l'autre
        self.assertGreaterEqual(len(k), 40)
        p = auth.key_path(self.cfg)
        self.assertNotIn(self.cfg.workspace.resolve(), p.resolve().parents)
        if os.name == "posix":
            self.assertEqual(p.stat().st_mode & 0o077, 0)              # lisible par le seul compte utilisateur
        tid = self.db.add_task("t", "securite")
        ctx = ToolContext(self.cfg, self.db, "securite", self.db.task(tid), list(ROLES))
        self.assertIn("hors de l'espace de travail", run_tool("read_file", ctx, {"path": "../cle-tableau-de-bord.txt"}))


class LegalBlockApiTest(ServerBase):
    def test_blocked_request_needs_explicit_override_from_dashboard(self):
        aid = self.db.add_approval("ventes", None, "decision", {"question": "Publier ?"}, "r")
        self.db.set_approval(aid, legal_block=1, review="⛔ Risque juridique — promesse de résultat")
        st, body, _ = self.post(f"/api/approvals/{aid}", {"decision": "approve", "note": "ok"})
        self.assertEqual(st, 400); self.assertIn("dérogation", body["error"])
        self.assertEqual(self.db.approval(aid)["status"], "pending")
        st, body, _ = self.post(f"/api/approvals/{aid}", {"decision": "approve", "note": "ok", "override_legal": True})
        self.assertEqual(st, 200)
        self.assertTrue(self.db.one("SELECT 1 FROM events WHERE kind='derogation'"))
        st, rows, _ = self.req("GET", "/api/approvals")
        self.assertEqual(rows, [])

class IsolatedOwnerGuardTest(ServerBase):
    def isolated(self):
        from ai_studio import missions
        oid=self.db.add_objective("Objectif isolé fictif")
        missions.assign_pm(self.db,"objectif",oid)
        tid=self.db.add_task("Document fictif","atelier",objective_id=oid,
                             created_by="chef_projet",execution_scope="isolated_document")
        return oid,tid

    def test_direct_objective_done_refuses_isolated_even_if_task_marked_done(self):
        oid,tid=self.isolated()
        for status in ("pending","done"):
            self.db.set_task(tid,status=status,outcome="completed" if status=="done" else None)
            before=dict(self.db.task(tid))
            st,body,_=self.post(f"/api/objectives/{oid}",{"status":"done"})
            self.assertEqual(st,409)
            self.assertIn("clôture",body["error"])
            self.assertEqual(self.db.one("SELECT status FROM objectives WHERE id=?",(oid,))[0],"active")
            self.assertEqual(dict(self.db.task(tid)),before)

    def test_legacy_objective_done_and_isolated_pause_remain_available(self):
        legacy=self.db.add_objective("Objectif historique")
        task=self.db.add_task("Historique","atelier",objective_id=legacy)
        self.assertEqual(self.post(f"/api/objectives/{legacy}",{"status":"done"})[0],200)
        self.assertEqual(self.db.one("SELECT status FROM objectives WHERE id=?",(legacy,))[0],"done")
        self.assertEqual(self.db.task(task)["status"],"blocked")
        oid,tid=self.isolated()
        self.assertEqual(self.post(f"/api/objectives/{oid}",{"status":"paused"})[0],200)
        self.assertEqual(self.db.one("SELECT status FROM objectives WHERE id=?",(oid,))[0],"paused")
        self.assertEqual(self.db.task(tid)["status"],"blocked")

    def test_isolated_retry_preserves_attempt_result_and_uncertain_operation(self):
        oid,tid=self.isolated()
        self.db.run("INSERT INTO budget_operations(reservation_id,agent,task_id,model,reserved_usd,state,updated_at) "
                    "VALUES (99,'atelier',?,'fictif',0.01,'uncertain','2026-01-01')",(tid,))
        for status in ("failed","blocked"):
            self.db.set_task(tid,status=status,attempts=2,result="Preuve à conserver")
            before=dict(self.db.task(tid))
            st,body,_=self.post(f"/api/tasks/{tid}/retry",{})
            self.assertEqual(st,409)
            self.assertIn("reprise contrôlée",body["error"])
            self.assertEqual(dict(self.db.task(tid)),before)
            self.assertEqual(self.db.one("SELECT state FROM budget_operations WHERE reservation_id=99")[0],"uncertain")

    def test_legacy_retry_still_resets_attempt(self):
        tid=self.db.add_task("Historique","atelier")
        self.db.set_task(tid,status="failed",attempts=2)
        self.assertEqual(self.post(f"/api/tasks/{tid}/retry",{})[0],200)
        self.assertEqual(self.db.task(tid)["status"],"pending")
        self.assertEqual(self.db.task(tid)["attempts"],0)

class ParallelIncidentOwnerTest(ServerBase):
    def incident(self):
        from ai_studio import missions
        from ai_studio.parallel_incident import begin_batch
        oid=self.db.add_objective("Incident documentaire fictif")
        missions.assign_pm(self.db,"objectif",oid)
        ids=[self.db.add_task("Document fictif",agent,objective_id=oid,
                              created_by="chef_projet",execution_scope="isolated_document")
             for agent in ("atelier","recherche")]
        begin_batch(self.db,[self.db.task(tid) for tid in ids])
        return ids

    def inspect(self):
        st,data,_=self.req("GET","/api/parallel-incident")
        self.assertEqual(st,200)
        return data

    def resolve(self,digest,**changes):
        body={"confirm":True,"digest":digest,"note":"Examen fictif des deux tâches et des coûts."}
        body.update(changes)
        return self.req("POST","/api/parallel-incident/resolve",body,
                        {"X-AI-Studio":"1","Origin":f"http://127.0.0.1:{self.port}"})

    def test_owner_resolution_quarantines_pending_and_records_receipt(self):
        from ai_studio.parallel_incident import KEY
        a,b=self.incident()
        self.db.set_task(a,status="blocked",attempts=1,result="Brouillon à conserver")
        snapshot=self.inspect()
        self.assertTrue(snapshot["can_resolve"])
        self.assertEqual(self.resolve(snapshot["digest"])[0],200)
        self.assertIsNone(self.db.kv_get(KEY))
        self.assertEqual(self.db.task(a)["result"],"Brouillon à conserver")
        self.assertEqual(self.db.task(a)["attempts"],1)
        self.assertEqual(self.db.task(b)["status"],"blocked")
        self.assertEqual(self.db.task(b)["attempts"],0)
        self.assertTrue(self.db.kv_get("parallel_document_batch:v1:resolution:"+snapshot["batch_id"]))
        self.assertFalse(self.inspect()["blocked"])
        self.assertEqual(self.resolve(snapshot["digest"])[0],409)

    def test_resolution_requires_session_origin_confirmation_and_current_digest(self):
        from ai_studio.parallel_incident import KEY
        a,b=self.incident()
        snapshot=self.inspect()
        self.assertEqual(self.req("GET","/api/parallel-incident",session=False)[0],401)
        self.assertEqual(self.post("/api/parallel-incident/resolve",{"confirm":True,"digest":snapshot["digest"],
                                                                   "note":"Examen fictif complet."})[0],403)
        self.assertEqual(self.resolve(snapshot["digest"],confirm=False)[0],409)
        self.db.set_task(a,result="État changé")
        self.assertEqual(self.resolve(snapshot["digest"])[0],409)
        self.assertTrue(self.db.kv_get(KEY))

    def test_finance_and_running_task_refuse_resolution(self):
        from ai_studio.parallel_incident import KEY
        a,b=self.incident()
        self.db.run("INSERT INTO budget_operations(reservation_id,agent,task_id,model,reserved_usd,state,updated_at) "
                    "VALUES (99,'atelier',?,'fictif',0.01,'uncertain','2026-01-01')",(a,))
        snapshot=self.inspect()
        self.assertFalse(snapshot["can_resolve"])
        self.assertEqual(self.resolve(snapshot["digest"])[0],409)
        self.db.run("UPDATE budget_operations SET state='released' WHERE reservation_id=99")
        self.db.set_task(a,status="running",attempts=1)
        snapshot=self.inspect()
        self.assertFalse(snapshot["can_resolve"])
        self.assertEqual(self.resolve(snapshot["digest"])[0],409)
        self.assertTrue(self.db.kv_get(KEY))

    def test_missing_success_proof_or_malformed_marker_refuses_resolution(self):
        from ai_studio.parallel_incident import KEY
        a,b=self.incident()
        self.db.set_task(a,status="done",outcome="completed",attempts=1)
        snapshot=self.inspect()
        self.assertFalse(snapshot["can_resolve"])
        self.assertEqual(self.resolve(snapshot["digest"])[0],409)
        self.db.kv_set(KEY,"{}")
        self.assertEqual(self.req("GET","/api/parallel-incident")[0],409)
        self.assertEqual(self.resolve(snapshot["digest"])[0],409)
        self.assertEqual(self.db.kv_get(KEY),"{}")

    def test_active_scheduler_refuses_owner_resolution(self):
        from ai_studio.process_lock import scheduler_gate
        self.incident()
        snapshot=self.inspect()
        with scheduler_gate(self.cfg.db_path):
            self.assertEqual(self.resolve(snapshot["digest"])[0],409)
        self.assertTrue(self.inspect()["blocked"])

    def test_receipt_write_failure_keeps_marker_and_pending_tasks(self):
        from ai_studio.parallel_incident import KEY
        a,b=self.incident()
        snapshot=self.inspect()
        self.db.run("CREATE TRIGGER fictive_resolution_failure BEFORE INSERT ON kv "
                    "WHEN NEW.k LIKE 'parallel_document_batch:v1:resolution:%' "
                    "BEGIN SELECT RAISE(ABORT,'fictif'); END")
        self.assertEqual(self.resolve(snapshot["digest"])[0],500)
        self.assertTrue(self.db.kv_get(KEY))
        for tid in (a,b):
            self.assertEqual(self.db.task(tid)["status"],"pending")
