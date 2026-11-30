import hashlib
import json
import os
import queue
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.request
from http.cookiejar import CookieJar
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit

from ai_studio.distribution_runtime import prepare_home, _regular, instance_lock, InstanceBusy
from ai_studio.distribution_desktop import DesktopLifecycle, STATE_FILE, ReopenChannel, REOPEN_FILE
from ai_studio.distribution_setup import SetupState, SETUP_FILE, SETUP_REQUEST


class DesktopLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="Command HQ cycle é ")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve() / "Données fictives"
        self.cmd = [sys.executable, "-m", "ai_studio.distribution_runtime", "--data-dir",
                    str(self.root), "--no-browser"]
        self.processes = []
        self.addCleanup(self.stop_children)

    def stop_children(self):
        for p in self.processes:
            if p.poll() is None:
                p.kill()
            p.communicate(timeout=15)

    def launch(self):
        p = subprocess.Popen(self.cmd + ["--ci-browser-pipe"], stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
                             env={**os.environ, "OPENAI_API_KEY": "fixture-not-used"})
        self.processes.append(p)
        lines = queue.Queue()
        threading.Thread(target=lambda: lines.put(p.stdout.readline()), daemon=True).start()
        url = urlsplit(lines.get(timeout=30).strip())
        self.assertTrue(url.scheme == "http" and url.hostname == "127.0.0.1" and bool(url.fragment))
        origin = "http://" + url.netloc
        client = urllib.request.build_opener(urllib.request.ProxyHandler({}),
                                             urllib.request.HTTPCookieProcessor(CookieJar()))
        payload = json.dumps({"token": url.fragment}).encode()
        with client.open(urllib.request.Request(origin + "/session", data=payload,
                         headers={"Origin": origin, "X-CommandHQ-Bootstrap": "1",
                                  "Content-Type": "application/json"}), timeout=10) as response:
            self.assertEqual(response.status, 204)
        return p, origin, client

    def stop(self, p, origin, client):
        with client.open(urllib.request.Request(origin + "/api/distribution/stop", data=b"",
                         headers={"Origin": origin, "X-CommandHQ-Control": "stop"}), timeout=10) as response:
            self.assertEqual(response.status, 202)
        self.assertEqual(p.wait(timeout=20), 0)
        self.assertEqual(self.state()["state"], "stopped")

    def state(self):
        return json.loads((self.root / STATE_FILE).read_bytes())

    def status(self, origin, client):
        with client.open(origin + "/api/distribution/lifecycle", timeout=10) as response:
            return json.load(response)

    def refused(self, client, origin, headers, code):
        with self.assertRaises(HTTPError) as error:
            client.open(urllib.request.Request(origin + "/api/distribution/stop", data=b"", headers=headers), timeout=10)
        self.assertEqual(error.exception.code, code)
        error.exception.close()

    def test_interprocess_stop_and_single_instance(self):
        p, origin, client = self.launch()
        self.assertFalse(self.status(origin, client)["recovered"])
        self.assertEqual(self.state(), {"version": 1, "state": "running"})
        duplicate = subprocess.run(self.cmd, capture_output=True, timeout=30)
        self.assertNotEqual(duplicate.returncode, 0)
        fresh = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        self.refused(fresh, origin, {"Origin": origin, "X-CommandHQ-Control": "stop"}, 403)
        self.refused(client, origin, {"Origin": "http://example.invalid", "X-CommandHQ-Control": "stop"}, 403)
        self.refused(client, origin, {"Origin": origin}, 403)
        self.assertIsNone(p.poll())
        self.stop(p, origin, client)
        p2, origin2, client2 = self.launch()
        self.assertFalse(self.status(origin2, client2)["recovered"])
        self.stop(p2, origin2, client2)

    def test_abrupt_exit_recovery_preserves_fixture(self):
        p, _, _ = self.launch()
        files = [self.root / "data/studio.db", self.root / "data/studio.db.development.sha256"]
        before = [hashlib.sha256(f.read_bytes()).hexdigest() for f in files]
        p.kill()
        p.wait(timeout=15)
        self.assertEqual(self.state()["state"], "running")
        p2, origin, client = self.launch()
        self.assertTrue(self.status(origin, client)["recovered"])
        self.stop(p2, origin, client)
        self.assertEqual(before, [hashlib.sha256(f.read_bytes()).hexdigest() for f in files])

    def test_reopen_active_instance_rotates_session(self):
        p, origin, old_client = self.launch()
        # The real second process signals the existing primary; no URL or
        # credential is returned to the secondary process.
        requested = subprocess.run(self.cmd[:-1], capture_output=True, timeout=30)
        self.assertEqual(requested.returncode, 0)
        self.assertIn(b"reopen requested", requested.stdout)
        self.assertNotIn(b"http://", requested.stdout)
        lines = queue.Queue()
        threading.Thread(target=lambda: lines.put(p.stdout.readline()), daemon=True).start()
        url = urlsplit(lines.get(timeout=15).strip())
        self.assertEqual("http://" + url.netloc, origin)
        self.assertEqual(url.path, "/connect")
        self.assertTrue(url.fragment)
        fresh = urllib.request.build_opener(urllib.request.ProxyHandler({}),
                                             urllib.request.HTTPCookieProcessor(CookieJar()))
        with fresh.open(origin + "/connect", timeout=10) as response:
            self.assertIn(b"Connexion locale", response.read())
        payload = json.dumps({"token": url.fragment}).encode()
        hdr = {"Origin": origin, "X-CommandHQ-Bootstrap": "1", "Content-Type": "application/json"}
        with fresh.open(urllib.request.Request(origin + "/session", data=payload, headers=hdr), timeout=10) as response:
            self.assertEqual(response.status, 204)
        with self.assertRaises(HTTPError) as error:
            old_client.open(origin + "/api/status", timeout=10)
        self.assertEqual(error.exception.code, 401)
        error.exception.close()
        with self.assertRaises(HTTPError) as error:
            fresh.open(urllib.request.Request(origin + "/session", data=payload, headers=hdr), timeout=10)
        self.assertEqual(error.exception.code, 403)
        error.exception.close()
        self.assertEqual((self.root / REOPEN_FILE).read_bytes(), b"\0" + b"1")
        self.assertIsNone(p.poll())
        self.stop(p, origin, fresh)

    def test_reopen_channel_stale_and_invalid_signal(self):
        root = prepare_home(self.root)
        channel = ReopenChannel(root, instance_lock, InstanceBusy)
        self.assertFalse(channel.request())
        channel.reset(True)
        self.assertTrue(channel.request())
        self.assertTrue(channel.request())
        self.assertTrue(channel.consume())
        self.assertFalse(channel.consume())
        self.assertTrue(channel.request())
        channel.reset(True)
        self.assertFalse(channel.consume())
        channel.reset(False)
        self.assertFalse(channel.request())
        path = root / REOPEN_FILE
        path.write_bytes(b"\0X")
        with self.assertRaises(ValueError):
            channel.reset(True)
        self.assertEqual(path.read_bytes(), b"\0X")

    def test_unknown_lifecycle_record_refused_without_overwrite(self):
        root = prepare_home(self.root)
        path = root / STATE_FILE
        path.write_bytes(b'{"version":99,"state":"running"}')
        before = path.read_bytes()
        with self.assertRaises(ValueError):
            DesktopLifecycle(root, _regular)
        self.assertEqual(path.read_bytes(), before)

    def setup_headers(self, origin):
        return {"Origin": origin, "Content-Type": "application/json",
                "X-CommandHQ-Control": "setup-confirm"}

    def setup_status(self, client, origin):
        with client.open(origin + "/api/distribution/setup", timeout=10) as response:
            return json.load(response)

    def test_setup_first_run_persistence_and_idempotence(self):
        p, origin, client = self.launch()
        with client.open(origin + "/setup", timeout=10) as response:
            self.assertIn("Assistant de première configuration", response.read().decode("utf-8"))
        self.assertFalse(self.setup_status(client, origin)["completed"])
        files = [self.root / "data/studio.db", self.root / "data/studio.db.development.sha256"]
        before = [hashlib.sha256(f.read_bytes()).hexdigest() for f in files]
        request = urllib.request.Request(origin + "/api/distribution/setup", data=SETUP_REQUEST,
                                         headers=self.setup_headers(origin))
        with client.open(request, timeout=10) as response:
            self.assertTrue(json.load(response)["completed"])
        marker = self.root / SETUP_FILE
        content, stamp = marker.read_bytes(), marker.stat().st_mtime_ns
        self.assertEqual(json.loads(content), {"version": 1, "profile": "development-read-only", "completed": True})
        with client.open(request, timeout=10) as response:
            self.assertTrue(json.load(response)["completed"])
        self.assertEqual(marker.read_bytes(), content)
        self.assertEqual(marker.stat().st_mtime_ns, stamp)
        self.stop(p, origin, client)
        p2, origin2, client2 = self.launch()
        self.assertTrue(self.setup_status(client2, origin2)["completed"])
        with client2.open(origin2 + "/api/status", timeout=10) as response:
            status = json.load(response)
        self.assertEqual(status["provider"], "disabled")
        self.assertEqual(status["budget"]["day_limit"], 0)
        self.assertEqual(before, [hashlib.sha256(f.read_bytes()).hexdigest() for f in files])
        self.stop(p2, origin2, client2)

    def test_setup_refuses_unauthorized_and_unrecognized_requests(self):
        p, origin, client = self.launch()
        fresh = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        headers = self.setup_headers(origin)
        for opener, route, payload, hdr, code in (
                (fresh, "/setup", None, {}, 401),
                (fresh, "/api/distribution/setup", None, {}, 401),
                (fresh, "/api/distribution/setup", SETUP_REQUEST, headers, 403),
                (client, "/api/distribution/setup", SETUP_REQUEST, {**headers, "Origin": "http://example.invalid"}, 403),
                (client, "/api/distribution/setup", SETUP_REQUEST, {**headers, "X-CommandHQ-Control": "stop"}, 403),
                (client, "/api/distribution/setup", SETUP_REQUEST, {**headers, "Content-Type": "text/plain"}, 400),
                (client, "/api/distribution/setup", SETUP_REQUEST.replace(b"true", b"null"), headers, 400),
                (client, "/api/distribution/setup", b"{}", headers, 400),
                (client, "/api/distribution/setup?extra=1", SETUP_REQUEST, headers, 403),
                (client, "/api/config", b"{}", headers, 403)):
            with self.subTest(route=route, code=code), self.assertRaises(HTTPError) as error:
                opener.open(urllib.request.Request(origin + route, data=payload, headers=hdr), timeout=10)
            self.assertEqual(error.exception.code, code)
            error.exception.close()
        self.assertFalse((self.root / SETUP_FILE).exists())
        self.assertFalse(self.setup_status(client, origin)["completed"])
        self.stop(p, origin, client)

    def test_setup_unknown_record_preserved(self):
        root = prepare_home(self.root)
        marker = root / SETUP_FILE
        marker.write_bytes(b'{"version":99}')
        p, origin, client = self.launch()
        for request in (urllib.request.Request(origin + "/api/distribution/setup"),
                        urllib.request.Request(origin + "/api/distribution/setup", data=SETUP_REQUEST,
                                               headers=self.setup_headers(origin))):
            with self.assertRaises(HTTPError) as error:
                client.open(request, timeout=10)
            self.assertEqual(error.exception.code, 409)
            error.exception.close()
        self.assertEqual(marker.read_bytes(), b'{"version":99}')
        self.stop(p, origin, client)

    def test_setup_concurrent_confirmation_and_link_refusal(self):
        from concurrent.futures import ThreadPoolExecutor
        root = prepare_home(self.root)
        setup = SetupState(root, _regular)
        with ThreadPoolExecutor(max_workers=8) as pool:
            self.assertTrue(all(result["completed"] for result in pool.map(lambda _: setup.confirm(), range(16))))
        marker = root / SETUP_FILE
        self.assertEqual(len(list(root.glob(".setup-state-*.tmp"))), 0)
        self.assertTrue(SetupState(root, _regular).status()["completed"])
        other = root / "setup-hardlink-fixture"
        os.link(marker, other)
        before = other.read_bytes()
        with self.assertRaises(ValueError):
            setup.confirm()
        self.assertEqual(other.read_bytes(), before)

    def test_setup_read_only_visit_and_profile_isolation(self):
        p, origin, client = self.launch()
        files = [self.root / "data/studio.db", self.root / "data/studio.db.development.sha256"]
        before = [hashlib.sha256(f.read_bytes()).hexdigest() for f in files]
        for route in ("/desktop", "/setup", "/desktop"):
            with client.open(origin + route, timeout=10) as response:
                self.assertEqual(response.status, 200)
                page = response.read()
                if route == "/desktop":
                    self.assertIn(b'id="setup-notice"', page)
                    self.assertIn(b"refreshSetup()", page)
        self.assertFalse(self.setup_status(client, origin)["completed"])
        self.assertFalse((self.root / SETUP_FILE).exists())
        self.assertEqual(before, [hashlib.sha256(f.read_bytes()).hexdigest() for f in files])
        request = urllib.request.Request(origin + "/api/distribution/setup", data=SETUP_REQUEST,
                                         headers=self.setup_headers(origin))
        with client.open(request, timeout=10) as response:
            self.assertTrue(json.load(response)["completed"])
        self.stop(p, origin, client)
        self.assertEqual(before, [hashlib.sha256(f.read_bytes()).hexdigest() for f in files])
        first = self.root
        first_record = (first / SETUP_FILE).read_bytes()
        self.root = first.parent / "Autre profil fictif"
        self.cmd[4] = str(self.root)
        p2, origin2, client2 = self.launch()
        self.assertFalse(self.setup_status(client2, origin2)["completed"])
        self.assertFalse((self.root / SETUP_FILE).exists())
        self.assertEqual((first / SETUP_FILE).read_bytes(), first_record)
        self.stop(p2, origin2, client2)

    def test_licence_expiry_export_and_operations_remain_closed(self):
        from ai_studio.distribution_license import LICENSE_FILE
        from distribution.packaging.license_fixture import ACTIVE, EXPIRED, FUTURE
        p, origin, client = self.launch()
        files = [self.root / "data/studio.db", self.root / "data/studio.db.development.sha256"]
        before = [hashlib.sha256(f.read_bytes()).hexdigest() for f in files]
        def get(route):
            with client.open(origin + route, timeout=10) as response:
                return json.load(response)
        baseline = get("/api/distribution/export")
        self.assertEqual(baseline["kind"], "development-dashboard-export")
        self.assertEqual(baseline["tasks"], get("/api/tasks?limit=200"))
        self.assertEqual(baseline["objectives"], get("/api/objectives"))
        self.assertEqual(get("/api/distribution/license")["state"], "missing")
        path = self.root / LICENSE_FILE
        self.assertFalse(path.exists())
        for raw, state in ((ACTIVE, "active_fixture"), (EXPIRED, "expired"),
                           (FUTURE, "not_yet_valid"), (b"tampered", "invalid")):
            path.write_bytes(raw)  # Test fixture only; no import/activation API.
            stamp = path.stat().st_mtime_ns
            result = get("/api/distribution/license")
            self.assertEqual(result["state"], state)
            self.assertEqual(result["effective_modules"], [])
            self.assertIs(result["commercial_activation"], False)
            self.assertIs(result["authorizations_granted"], False)
            self.assertEqual(get("/api/distribution/export"), baseline)
            self.assertEqual(get("/api/status")["provider"], "disabled")
            self.assertEqual(get("/api/status")["budget"]["day_limit"], 0)
            for route in ("/api/chat", "/api/local-ai", "/api/distribution/license",
                          "/api/distribution/export", "/api/license/activate"):
                with self.assertRaises(HTTPError) as error:
                    client.open(urllib.request.Request(origin + route, data=b"{}",
                                headers={"Origin": origin, "Content-Type": "application/json"}), timeout=10)
                self.assertEqual(error.exception.code, 403)
                error.exception.close()
            self.assertEqual(path.read_bytes(), raw)
            self.assertEqual(path.stat().st_mtime_ns, stamp)
        fresh = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        for route in ("/api/distribution/license", "/api/distribution/export"):
            with self.assertRaises(HTTPError) as error:
                fresh.open(origin + route, timeout=10)
            self.assertEqual(error.exception.code, 401)
            error.exception.close()
            with self.assertRaises(HTTPError) as error:
                client.open(origin + route + "?path=arbitrary", timeout=10)
            self.assertEqual(error.exception.code, 403)
            error.exception.close()
        self.assertEqual(before, [hashlib.sha256(f.read_bytes()).hexdigest() for f in files])
        self.assertFalse((self.root / "config.json").exists())
        self.assertFalse((self.root / ".env").exists())
        self.stop(p, origin, client)

    def test_offline_licence_cli_existing_profile_only(self):
        from ai_studio.distribution_license import LICENSE_FILE
        from distribution.packaging.license_fixture import ACTIVE, EXPIRED

        def invoke(action, *extra, candidate=b"", ok=True):
            result = subprocess.run(self.cmd + ["--license-action", action, *extra],
                                    input=candidate, capture_output=True, timeout=30)
            if ok:
                self.assertEqual(result.returncode, 0)
                return json.loads(result.stdout)
            self.assertNotEqual(result.returncode, 0)

        invoke("inspect", ok=False)
        self.assertFalse(self.root.exists())
        p, origin, client = self.launch()
        invoke("inspect", ok=False)
        self.assertIsNone(p.poll())
        self.stop(p, origin, client)
        data = [self.root / "data/studio.db", self.root / "data/studio.db.development.sha256"]
        before = [hashlib.sha256(f.read_bytes()).hexdigest() for f in data]
        path = self.root / LICENSE_FILE
        self.assertEqual(invoke("inspect")["record_sha256"], "absent")
        invoke("install", "--license-expect", "absent", candidate=EXPIRED, ok=False)
        self.assertFalse(path.exists())
        invoke("install", "--license-expect", "absent", "--license-confirm", candidate=b"bad", ok=False)
        result = invoke("install", "--license-expect", "absent", "--license-confirm", candidate=EXPIRED)
        self.assertEqual(result["state"], "expired")
        expired_digest = result["record_sha256"]
        invoke("install", "--license-expect", "absent", "--license-confirm", candidate=ACTIVE, ok=False)
        self.assertEqual(path.read_bytes(), EXPIRED)
        p2, origin2, client2 = self.launch()
        with client2.open(origin2 + "/api/distribution/export", timeout=10) as response:
            exported = json.load(response)
        invoke("remove", "--license-expect", expired_digest, "--license-confirm", ok=False)
        self.assertEqual(path.read_bytes(), EXPIRED)
        self.stop(p2, origin2, client2)
        renewed = invoke("install", "--license-expect", expired_digest, "--license-confirm", candidate=ACTIVE)
        self.assertEqual(renewed["state"], "active_fixture")
        self.assertEqual(renewed["effective_modules"], [])
        self.assertIs(renewed["authorizations_granted"], False)
        self.assertEqual(invoke("remove", "--license-expect", renewed["record_sha256"],
                                "--license-confirm")["state"], "missing")
        self.assertFalse(path.exists())
        p3, origin3, client3 = self.launch()
        with client3.open(origin3 + "/api/distribution/export", timeout=10) as response:
            self.assertEqual(json.load(response), exported)
        self.stop(p3, origin3, client3)
        self.assertEqual(before, [hashlib.sha256(f.read_bytes()).hexdigest() for f in data])

    def test_support_projection_strict_allowlist(self):
        from ai_studio.distribution_support import support_report
        sentinel = "secret-not-for-report"
        result = support_report({"state": sentinel, "recovered": sentinel, "path": sentinel},
                                {"completed": sentinel, "token": sentinel},
                                {"state": sentinel, "license_id": sentinel})
        self.assertEqual(result["lifecycle"], "unavailable")
        self.assertEqual(result["setup"], "unavailable")
        self.assertEqual(result["licence"], "unavailable")
        self.assertFalse(result["recovered"])
        self.assertNotIn(sentinel, json.dumps(result))
        self.assertEqual(set(result), {"version", "kind", "mode", "lifecycle", "recovered",
                                      "setup", "licence", "external_operations_enabled",
                                      "authorizations_granted", "commercial_activation",
                                      "transmission_enabled", "contains_business_data"})
        for key in ("external_operations_enabled", "authorizations_granted",
                    "commercial_activation", "transmission_enabled", "contains_business_data"):
            self.assertIs(result[key], False)

    def test_support_local_authenticated_read_only_and_unknown_records(self):
        p, origin, client = self.launch()
        fresh = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        for path in ("/support", "/api/distribution/support"):
            with self.assertRaises(HTTPError) as err:
                fresh.open(origin + path, timeout=10)
            self.assertEqual(err.exception.code, 401)
            err.exception.close()
            with self.assertRaises(HTTPError) as err:
                client.open(origin + path + "?unknown=secret-not-for-report", timeout=10)
            self.assertEqual(err.exception.code, 403)
            err.exception.close()
            with self.assertRaises(HTTPError) as err:
                client.open(urllib.request.Request(origin + path, data=b"{}"), timeout=10)
            self.assertEqual(err.exception.code, 403)
            err.exception.close()
        db = [self.root / "data/studio.db", self.root / "data/studio.db.development.sha256"]
        before = [hashlib.sha256(f.read_bytes()).hexdigest() for f in db]
        with client.open(origin + "/support", timeout=10) as response:
            self.assertIn(b'id="support-preview"', response.read())
        def report():
            with client.open(origin + "/api/distribution/support", timeout=10) as response:
                return json.load(response)
        value = report()
        self.assertEqual((value["setup"], value["licence"]), ("pending", "missing"))
        self.assertFalse((self.root / SETUP_FILE).exists())
        sentinel = b"secret-not-for-report"
        unknown = self.root / SETUP_FILE
        unknown.write_bytes(sentinel)
        try:
            value = report()
            self.assertEqual(value["setup"], "unavailable")
            self.assertNotIn(sentinel.decode(), json.dumps(value))
            self.assertEqual(unknown.read_bytes(), sentinel)
            self.assertEqual(before, [hashlib.sha256(f.read_bytes()).hexdigest() for f in db])
        finally:
            # Only the test's own deliberately injected fixture is removed.
            unknown.unlink()
        self.stop(p, origin, client)


    def test_support_diagnostic_projection_no_raw_inventory(self):
        from ai_studio.distribution_support import support_diagnostic
        sentinel = "secret-not-for-report"
        result = support_diagnostic({"ffmpeg_present": True, "ffprobe_present": False,
                                     "path": sentinel, "runtime_versions": {"python": sentinel},
                                     "encoders": {"hardware_execution_verified": True},
                                     "memory_bytes": 123456789})
        self.assertEqual(result, {"version": 1, "kind": "development-support-diagnostic",
                                  "ffmpeg": "present", "ffprobe": "missing",
                                  "encoder_execution": "not-tested", "hardware_compatibility": "not-assessed",
                                  "network_used": False, "authorizations_granted": False,
                                  "commercial_activation": False})
        self.assertEqual(support_diagnostic(None)["ffmpeg"], "unavailable")
        self.assertEqual(support_diagnostic({"ffprobe_present": sentinel})["ffprobe"], "unavailable")
        self.assertEqual(support_diagnostic({"ffmpeg_present": 1})["ffmpeg"], "unavailable")
        self.assertNotIn(sentinel, json.dumps(result))

    def test_support_diagnostic_authenticated_and_read_only(self):
        p, origin, client = self.launch()
        path = "/api/distribution/support/diagnostic"
        fresh = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        for opener, request, status in (
            (fresh, urllib.request.Request(origin + path), 401),
            (client, urllib.request.Request(origin + path + "?probe=1"), 403),
            (client, urllib.request.Request(origin + path, data=b"{}"), 403),
        ):
            with self.assertRaises(HTTPError) as err:
                opener.open(request, timeout=10)
            self.assertEqual(err.exception.code, status)
            err.exception.close()
        db = [self.root / "data/studio.db", self.root / "data/studio.db.development.sha256"]
        before = [f.read_bytes() for f in db]
        with client.open(origin + "/api/distribution/diagnostic", timeout=10) as response:
            diagnostic = json.load(response)
        with client.open(origin + path, timeout=10) as response:
            result = json.load(response)
        from ai_studio.distribution_support import support_diagnostic
        self.assertEqual(result, support_diagnostic(diagnostic))
        self.assertEqual(before, [f.read_bytes() for f in db])
        self.assertFalse((self.root / SETUP_FILE).exists())
        self.stop(p, origin, client)
