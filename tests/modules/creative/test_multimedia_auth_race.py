"""Cold-start dashboard session race: no actual provider calls or secret output."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from ai_studio import auth


class SessionPublicationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.cfg = SimpleNamespace(data_dir=Path(self.temp.name))

    def test_simultaneous_first_key_all_read_winner(self):
        barrier = threading.Barrier(6, timeout=10)
        original = auth.secrets.token_urlsafe

        def generate(*args):
            key = original(*args)
            barrier.wait()
            return key

        # Force every caller to observe the missing key before any publication.
        with patch.object(auth.secrets, "token_urlsafe", side_effect=generate):
            with ThreadPoolExecutor(max_workers=6) as pool:
                keys = list(pool.map(lambda _: auth.get_key(self.cfg), range(6)))
        self.assertEqual(len(set(keys)), 1)
        self.assertTrue(all(auth.valid(self.cfg, key) for key in keys))
        self.assertTrue(auth.get_key(self.cfg) == keys[0])
        self.assertEqual(list(self.cfg.data_dir.glob(".session-init-*")), [])

    def test_separate_processes_use_same_published_key(self):
        script = """import hashlib,sys
from pathlib import Path
from types import SimpleNamespace
from ai_studio.auth import get_key
print(hashlib.sha256(get_key(SimpleNamespace(data_dir=Path(sys.argv[1]))).encode()).hexdigest())
"""
        def run(_):
            result = subprocess.run([sys.executable, "-c", script, str(self.cfg.data_dir)],
                                    capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0)
            return result.stdout.strip()
        with ThreadPoolExecutor(max_workers=4) as pool:
            digests = list(pool.map(run, range(4)))
        self.assertEqual(len(set(digests)), 1)
        self.assertTrue(digests[0] == hashlib.sha256(auth.get_key(self.cfg).encode()).hexdigest())

    def test_existing_key_never_replaced(self):
        key = auth.get_key(self.cfg)
        with patch.object(auth.secrets, "token_urlsafe", side_effect=AssertionError("unexpected rotation")):
            self.assertTrue(auth.get_key(self.cfg) == key)
            self.assertTrue(auth.valid(self.cfg, key))
        self.assertFalse(auth.valid(self.cfg, "invalid"))

    def test_damaged_key_preserved_and_auth_fails_closed(self):
        path = auth.key_path(self.cfg)
        path.write_bytes(b"partial")
        with self.assertRaises(OSError):
            auth.get_key(self.cfg)
        self.assertFalse(auth.valid(self.cfg, "partial"))
        self.assertEqual(path.read_bytes(), b"partial")

    def test_publication_failure_never_uses_unpublished_key(self):
        with patch.object(auth.os, "link", side_effect=OSError("unsupported filesystem")):
            with self.assertRaises(OSError):
                auth.get_key(self.cfg)
        self.assertFalse(auth.key_path(self.cfg).exists())
        self.assertEqual(list(self.cfg.data_dir.glob(".session-init-*")), [])
        self.assertTrue(auth.valid(self.cfg, auth.get_key(self.cfg)))


if __name__ == "__main__":
    unittest.main()
