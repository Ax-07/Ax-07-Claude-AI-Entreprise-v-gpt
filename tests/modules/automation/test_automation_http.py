"""Real loopback HTTP tests; no AI, paid API, credentials or effect adapters."""
import http.client
from concurrent.futures import ThreadPoolExecutor
from test_server import ServerBase
from test_automation import document
from ai_studio.auth import COOKIE, get_key
from ai_studio.automation.engine import Engine
from ai_studio.automation.http_api import storage

ROOT = "/api/automation"

class AutomationHttpTest(ServerBase):
    def mutation(self, path, body, headers=None, session=True):
        h = {"X-AI-Studio": "1", "Origin": f"http://127.0.0.1:{self.port}"}
        h.update(headers or {})
        return self.req("POST", ROOT + path, body, h, session=session)

    def raw(self, path, raw, extra=None):
        h = {"Host": f"127.0.0.1:{self.port}", "Cookie": f"{COOKIE}={get_key(self.cfg)}",
             "Content-Type": "application/json", "X-AI-Studio": "1",
             "Origin": f"http://127.0.0.1:{self.port}"}
        h.update(extra or {})
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            c.request("POST", ROOT + path, body=raw, headers=h)
            response = c.getresponse()
            response.read()
            return response.status
        finally:
            c.close()

    def create(self):
        st, data, _ = self.mutation("/workflows", {"document": document()})
        self.assertEqual(st, 200, data)
        return data

    def test_owner_session_and_strict_csrf(self):
        self.assertEqual(self.req("GET", ROOT, session=False)[0], 401)
        self.assertEqual(self.mutation("/workflows", {"document": document()}, session=False)[0], 401)
        self.assertEqual(self.req("POST", ROOT + "/workflows", {"document": document()}, {"X-AI-Studio": "1"})[0], 403)
        self.assertEqual(self.mutation("/workflows", {"document": document()}, {"Origin": "http://evil.example"})[0], 403)
        self.assertEqual(self.mutation("/workflows", {"document": document()}, {"X-AI-Studio": "0"})[0], 403)
        self.assertEqual(self.mutation("/workflows", {"document": document()}, {"Sec-Fetch-Site": "cross-site"})[0], 403)
        self.assertEqual(self.req("GET", ROOT, host="evil.example")[0], 403)
        self.assertEqual(self.req("GET", ROOT, headers={"Sec-Fetch-Site": "cross-site"})[0], 403)
        self.assertEqual(self.req("GET", ROOT)[1]["workflows"]["items"], [])

    def test_strict_json_and_validation(self):
        for raw in (b'{"document":{},"document":{}}', b'{"document":NaN}', b'{"document":1.0}',
                    b'{"document":{},"extra":1}', b'[]', b'\xff'):
            with self.subTest(raw=raw):
                self.assertEqual(self.raw("/validate", raw), 400)
        self.assertEqual(self.raw("/validate", b'{}', {"Content-Type": "text/plain"}), 415)
        self.assertEqual(self.raw("/validate", b" " * 100513), 413)
        self.assertEqual(self.raw("/validate", b'{}', {"Transfer-Encoding": "chunked"}), 400)
        d = document()
        d["enabled"] = True
        self.assertEqual(self.mutation("/workflows", {"document": d})[0], 400)
        result = self.mutation("/validate", {"document": document()})
        self.assertEqual(result[0], 200)
        self.assertTrue(result[1]["valid"])
        self.assertIn("agent.request", result[1]["required_permissions"])

    def test_catalogue_and_immutable_history(self):
        st, meta, _ = self.req("GET", ROOT)
        self.assertEqual(st, 200)
        self.assertEqual(len(meta["blocks"]), 9)
        self.assertFalse(meta["exchange_enabled"])
        item = self.create()
        wid = item["workflow_id"]
        path = "/workflows/" + wid
        d = document()
        d["name"] = "Version deux"
        st, saved, _ = self.mutation(path + "/save", {"document": d, "expected_version": 1})
        self.assertEqual(st, 200)
        self.assertEqual(saved["version"], 2)
        self.assertEqual(self.mutation(path + "/save", {"document": d, "expected_version": 1})[0], 409)
        self.assertEqual(self.req("GET", ROOT + path + "/versions/1")[1]["document"], document())
        self.assertEqual([x["version"] for x in self.req("GET", ROOT + path + "/history")[1]["items"]], [2, 1])
        self.assertEqual(self.mutation(path + "/duplicate", {"name": "Copie", "expected_version": 1})[0], 409)
        st, dup, _ = self.mutation(path + "/duplicate", {"name": "Copie", "expected_version": 2})
        self.assertEqual(st, 200)
        self.assertNotEqual(dup["workflow_id"], wid)
        self.assertEqual(dup["version"], 1)
        self.assertFalse(dup["document"]["enabled"])
        self.assertEqual(self.req("GET", ROOT + "?offset=50")[1]["workflows"]["items"], [])

    def test_concurrent_cas(self):
        wid = self.create()["workflow_id"]
        def save(i):
            d = document()
            d["name"] = "Concurrent " + str(i)
            return self.mutation("/workflows/" + wid + "/save", {"document": d, "expected_version": 1})[0]
        with ThreadPoolExecutor(max_workers=4) as pool:
            result = list(pool.map(save, range(4)))
        self.assertEqual(result.count(200), 1)
        self.assertEqual(result.count(409), 3)
        self.assertEqual(len(self.req("GET", ROOT + "/workflows/" + wid + "/history")[1]["items"]), 2)

    def test_exchange_disabled_default_and_explicit_local_opt_in(self):
        wid = self.create()["workflow_id"]
        path = "/workflows/" + wid + "/export"
        payload = {"exchange_version": 1, "document": document()}
        self.assertEqual(self.mutation(path, {"version": 1})[0], 403)
        self.assertEqual(self.mutation("/import", payload)[0], 403)
        self.cfg.data["automation"] = {"exchange_enabled": "true"}
        self.assertEqual(self.mutation(path, {"version": 1})[0], 403)
        self.cfg.data["automation"] = {"exchange_enabled": True}
        st, exported, _ = self.mutation(path, {"version": 1})
        self.assertEqual(st, 200)
        self.assertEqual(set(exported), {"exchange_version", "document"})
        exported["document"]["enabled"] = True
        st, imported, _ = self.mutation("/import", exported)
        self.assertEqual(st, 200)
        self.assertFalse(imported["document"]["enabled"])
        self.assertNotEqual(imported["workflow_id"], wid)
        exported["document"]["permissions"] = ["admin"]
        self.assertEqual(self.mutation("/import", exported)[0], 400)

    def test_simulation_is_explicit_and_versioned(self):
        wid = self.create()["workflow_id"]
        path = "/workflows/" + wid + "/simulate"
        body = {"mode": "simulation", "version": 1, "request_key": "request"}
        for bad in (dict(body, mode="real"), dict(body, mode="live")):
            self.assertEqual(self.mutation(path, bad)[0], 403)
        self.assertEqual(self.mutation(path, dict(body, fixture_approval=True))[0], 400)
        st, run, _ = self.mutation(path, body)
        self.assertEqual(st, 200, run)
        rid = run["id"]
        self.assertEqual(self.mutation(path, body)[1]["id"], rid)
        self.assertEqual(self.mutation(path, dict(body, request_key="another"))[0], 409)
        rp = "/runs/" + rid
        def control(action):
            snapshot=self.req("GET",ROOT+rp)[1]
            return self.mutation(rp+"/"+action,{"expected_event":snapshot["event_revision"]})[1]["state"]
        self.assertEqual(control("advance"),"running")
        self.assertEqual(control("pause"),"paused")
        self.assertEqual(control("advance"),"paused")
        self.assertEqual(control("resume"),"queued")
        self.assertEqual(control("advance"),"running")
        self.assertEqual(control("advance"),"succeeded")
        result = self.req("GET", ROOT + rp)[1]
        self.assertEqual(result["simulated_cost_microusd"], 0)
        self.assertFalse(result["mock_guarded"])
        self.assertEqual(result["steps"][-1]["output"], {})
        self.assertEqual(self.req("GET", ROOT + "/workflows/" + wid + "/runs")[1]["items"][0]["id"], rid)

    def test_guarded_fixture_runs_not_exposed_and_no_real_routes(self):
        wid = self.create()["workflow_id"]
        engine = Engine(storage(self.cfg))
        rid = engine.start(wid, version=1, request_key="guarded", mode="simulation",
                           mock_scope={"actor": "operator", "activity": "a", "team": "t", "agent": "recherche"})
        self.assertEqual(self.req("GET", ROOT + "/runs/" + rid)[0], 404)
        for action in ("advance", "pause", "resume", "cancel"):
            self.assertEqual(self.mutation("/runs/" + rid + "/" + action, {})[0], 404)
        self.assertEqual(self.req("GET", ROOT + "/workflows/" + wid + "/runs")[1]["items"], [])
        for route in ("/configure", "/claim", "/approve", "/activate", "/governance"):
            self.assertEqual(self.mutation(route, {})[0], 404)
        self.assertEqual(engine.get(rid)["state"], "queued")

    def test_bad_ids_and_pagination(self):
        wid = self.create()["workflow_id"]
        for path in ("/workflows/invalid", "/runs/invalid", "/workflows/" + wid + "/versions/0"):
            self.assertIn(self.req("GET", ROOT + path)[0], (400, 404))
        self.assertEqual(self.req("GET", ROOT + "?offset=-1")[0], 400)
        self.assertEqual(self.req("GET", ROOT + "?offset=0&offset=1")[0], 400)
        self.assertEqual(self.mutation("/workflows/" + wid + "/save", {"document": document(), "expected_version": True})[0], 400)


    def test_rejected_post_body_is_discarded_without_effect(self):
        # The Windows 3.11 failure was a reset before the 401 status was read.
        # Exercise larger validly framed bodies and exact denial, not a retry.
        payload={"document":document()}
        payload["document"]["description"]="é"*2000
        for _ in range(8):
            self.assertEqual(self.mutation("/workflows",payload,session=False)[0],401)
            self.assertEqual(self.mutation("/workflows",payload,{"Origin":"http://evil.example"})[0],403)
        self.assertEqual(self.req("GET",ROOT)[1]["workflows"]["items"],[])
        self.assertEqual(self.mutation("/workflows",payload)[0],200)

    def test_rejected_body_discard_bounds(self):
        import io
        from email.message import Message
        from types import SimpleNamespace
        from unittest.mock import Mock, patch
        from ai_studio.automation.http_api import discard_rejected_body, MAX_REQUEST

        def handler(length, raw=b"{}"):
            headers=Message()
            if length is not None:
                headers["Content-Length"]=length
            connection=Mock()
            connection.gettimeout.return_value=None
            return SimpleNamespace(headers=headers,rfile=io.BufferedReader(io.BytesIO(raw)),connection=connection)

        h=handler("2",b"{}next")
        discard_rejected_body(h)
        self.assertEqual(h.rfile.read(),b"next")
        self.assertTrue(h._automation_body_consumed)
        h.connection.settimeout.assert_called_with(None)
        for size in (None,"bad","-1",str(MAX_REQUEST+1),"9999999999999"):
            h=handler(size)
            discard_rejected_body(h)
            self.assertEqual(h.rfile.read(),b"{}")
            h.connection.settimeout.assert_not_called()
        h=handler("2")
        h.headers["Transfer-Encoding"]="chunked"
        discard_rejected_body(h)
        self.assertEqual(h.rfile.read(),b"{}")
        h=handler("2")
        h.headers["Content-Length"]="2"
        discard_rejected_body(h)
        self.assertEqual(h.rfile.read(),b"{}")
        h=handler("2")
        h._automation_body_consumed=True
        discard_rejected_body(h)
        self.assertEqual(h.rfile.read(),b"{}")
        h=handler("2")
        with patch("ai_studio.automation.http_api.time.monotonic",side_effect=[0,2]):
            discard_rejected_body(h)
        self.assertEqual(h.rfile.read(),b"{}")
