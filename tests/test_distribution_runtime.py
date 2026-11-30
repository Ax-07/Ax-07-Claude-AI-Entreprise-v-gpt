import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from ai_studio import distribution_runtime as dist


class DistributionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="Command HQ é ")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.program = self.base / "programme"
        self.program.mkdir()
        self.home = self.base / "Données entreprise"

    def test_isolated_and_repeatable(self):
        self.assertEqual(dist.prepare_home(self.home, self.program), self.home)
        self.assertEqual(dist.prepare_home(self.home, self.program), self.home)
        self.assertFalse((self.program / "data").exists())

    def test_existing_company_preserved(self):
        self.home.mkdir()
        existing = self.home / "config.json"
        existing.write_text("original")
        with self.assertRaises(ValueError):
            dist.prepare_home(self.home, self.program)
        self.assertEqual(existing.read_text(), "original")

    def test_overlap_refused(self):
        for p in (self.program, self.program / "data", self.base):
            with self.assertRaises(ValueError):
                dist.prepare_home(p, self.program)

    def test_relative_refused(self):
        with self.assertRaises(ValueError):
            dist.prepare_home(Path("relative"), self.program)

    def test_bad_marker_refused(self):
        self.home.mkdir()
        (self.home / dist.MARKER).write_text("wrong")
        with self.assertRaises(ValueError):
            dist.prepare_home(self.home, self.program)

    def test_lock(self):
        root = dist.prepare_home(self.home, self.program)
        with dist.instance_lock(root):
            with self.assertRaises(OSError):
                with dist.instance_lock(root):
                    self.fail("duplicate instance")
        with dist.instance_lock(root):
            pass

    def test_diagnostics_no_secret_no_gpu(self):
        root = dist.prepare_home(self.home, self.program)
        with patch.dict(os.environ, {"OPENAI_API_KEY": "secret-fixture"}):
            with patch("shutil.which", return_value=None):
                out = dist.diagnostics(root)
        self.assertFalse(out["gpu_required"])
        self.assertFalse(out["ffmpeg_present"])
        self.assertNotIn("secret-fixture", json.dumps(out))

    def test_real_loopback_dashboard(self):
        root = dist.prepare_home(self.home, self.program)
        with patch.dict(os.environ, {"OPENAI_API_KEY": "fake-secret"}):
            dist.smoke(root)
        self.assertTrue((root / "data/studio.db").is_file())
        self.assertFalse((self.program / "data").exists())


if __name__ == "__main__":
    unittest.main()
