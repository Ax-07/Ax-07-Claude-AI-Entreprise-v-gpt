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
