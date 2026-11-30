import json
import shutil
import os
import tempfile
import subprocess
import sys
import time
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
        self.home.mkdir(mode=0o700)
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
        self.home.mkdir(mode=0o700)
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

    def test_environment_allowlist(self):
        clean = dist.isolated_environment({"PATH": "fixture-path", "OPENAI_API_KEY": "fake",
            "AI_STUDIO_HOME": "unsafe", "BROWSER": "unsafe", "HTTPS_PROXY": "unsafe",
            "RANDOM_PROVIDER_TOKEN": "fake", "PYTHONPATH": "unsafe"})
        self.assertEqual(clean, {"PATH": "fixture-path"})

    def test_session_one_use_and_expiry(self):
        sess = dist.Session()
        key = sess.bootstrap
        self.assertFalse(sess.valid(sess.token))
        self.assertFalse(sess.exchange("bad"))
        self.assertTrue(sess.exchange(key))
        self.assertFalse(sess.exchange(key))
        self.assertTrue(sess.valid(sess.token))
        sess.expiry = time.monotonic() - 1
        self.assertFalse(sess.valid(sess.token))
        second = dist.Session()
        second.started -= 121
        self.assertFalse(second.exchange(second.bootstrap))

    def test_symlink_or_junction_refused(self):
        root = dist.prepare_home(self.home, self.program)
        target = self.base / "outside"
        target.mkdir()
        (target / "sentinel").write_text("unchanged")
        link = root / "junction"
        if os.name == "nt":
            result = subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J", str(link), str(target)],
                                    capture_output=True, timeout=15)
            self.assertEqual(result.returncode, 0)
        else:
            link.symlink_to(target, target_is_directory=True)
        try:
            with self.assertRaises(ValueError):
                dist.prepare_home(root, self.program)
        finally:
            if os.name == "nt":
                link.rmdir()
            else:
                link.unlink()
        self.assertEqual((target / "sentinel").read_text(), "unchanged")

    def test_hardlink_refused(self):
        root = dist.prepare_home(self.home, self.program)
        target = self.base / "outside.txt"
        target.write_text("unchanged")
        os.link(target, root / "alias.txt")
        with self.assertRaises(ValueError):
            dist.prepare_home(root, self.program)

    def test_lock_cross_process_and_crash(self):
        root = dist.prepare_home(self.home, self.program)
        code = ("from ai_studio.distribution_runtime import instance_lock; "
                "from pathlib import Path; import sys,time; "
                "lock=instance_lock(Path(sys.argv[1])); lock.__enter__(); "
                "print('LOCKED',flush=True); time.sleep(60)")
        proc = subprocess.Popen([sys.executable, "-c", code, str(root)],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            # Competing source process attempts actual OS lock; no unbounded pipe read.
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                if (root / "instance.lock").exists() and (root / "instance.lock").stat().st_size:
                    break
                if proc.poll() is not None:
                    self.fail("Lock holder exited")
                time.sleep(.05)
            else:
                self.fail("Lock holder timeout")
            with self.assertRaises(OSError):
                with dist.instance_lock(root):
                    self.fail("Cross-process duplicate")
        finally:
            proc.kill()
            proc.communicate(timeout=10)
        with dist.instance_lock(root):
            pass

    def test_existing_env_not_loaded(self):
        root = dist.prepare_home(self.home, self.program)
        (root / ".env").write_text("OPENAI_API_KEY=fake-disk-secret")
        old = os.environ.get("OPENAI_API_KEY")
        dist.smoke(root)
        self.assertEqual(os.environ.get("OPENAI_API_KEY"), old)
        self.assertFalse((root / "data/cle-tableau-de-bord.txt").exists())

    @unittest.skipUnless(os.name == "nt", "Windows native ACL")
    def test_windows_acl_refuses_broad_grant(self):
        root = dist.prepare_home(self.home, self.program)
        f = root / "fictif.txt"
        f.write_text("unchanged")
        tool = Path(os.environ["SystemRoot"]) / "System32" / "icacls.exe"
        result = subprocess.run([str(tool), str(f), "/grant", "*S-1-5-32-545:(R)"],
                                capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0)
        with self.assertRaises(ValueError):
            dist.prepare_home(root, self.program)
        self.assertEqual(f.read_text(), "unchanged")

    @unittest.skipUnless(os.name == "nt", "Windows aliases")
    def test_windows_unsafe_aliases(self):
        for suffix in ("x:stream", "NUL.txt", "trailing.", "trailing "):
            with self.assertRaises(ValueError):
                dist._check_path(self.base / suffix)

    def test_encoder_diagnostic_explicit_only(self):
        root = dist.prepare_home(self.home, self.program)
        binary = self.base / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")
        binary.write_bytes(b"fixture")
        with patch.object(dist.subprocess, "run") as call:
            self.assertEqual(dist.diagnostics(root)["encoders"]["status"], "not-probed")
            call.assert_not_called()
            call.return_value.stdout = b" V..... libx264 fixture\n V..... h264_nvenc fixture\n A..... aac fixture\n"
            result = dist.probe_encoders(binary)
            self.assertEqual(result["encoders"], ["aac", "h264_nvenc", "libx264"])
            self.assertFalse(result["hardware_execution_verified"])
            self.assertEqual(call.call_args.args[0], [str(binary), "-hide_banner", "-encoders"])
        with self.assertRaises(ValueError):
            dist.probe_encoders(Path("ffmpeg"))

    def test_windows_lexical_device_aliases(self):
        from pathlib import PureWindowsPath
        for name in ("CON .txt", "NUL .txt", "CONIN$", "CONOUT$", "COM1 .txt",
                     "LPT¹.txt", "a:stream", "a*file", "trailing.", "trailing "):
            with self.subTest(name=name), self.assertRaises(ValueError):
                dist.validate_windows_path(PureWindowsPath("C:/données") / name)
        for name in ("C:relative", "//server/share/data", "//?/C:/data"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                dist.validate_windows_path(name)
        dist.validate_windows_path("C:/Données entreprise/fichier.txt")

    @unittest.skipUnless(os.name == "nt", "Windows native ACL")
    def test_acl_root_unprotected_refused_without_repair(self):
        root = dist.prepare_home(self.home, self.program)
        marker = root / dist.MARKER
        saved = marker.read_bytes()
        tool = Path(os.environ["SystemRoot"]) / "System32" / "icacls.exe"
        result = subprocess.run([str(tool), str(root), "/inheritance:e"],
                                capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0)
        with self.assertRaises(ValueError):
            dist.prepare_home(root, self.program)
        self.assertEqual(marker.read_bytes(), saved)

    def test_encoder_diagnostic_real_when_available(self):
        path = shutil.which("ffmpeg")
        if not path:
            if os.environ.get("COMMANDHQ_REQUIRE_FFMPEG") == "1":
                self.fail("FFmpeg missing on prepared CI runner")
            self.skipTest("No existing FFmpeg; no automatic download")
        binary = Path(path).resolve()
        result = dist.probe_encoders(binary)
        self.assertEqual(result["status"], "reported-by-explicit-binary")
        self.assertIn("aac", result["encoders"])
        self.assertFalse(result["hardware_execution_verified"])
        print("COMMANDHQ REAL FFMPEG ENCODERS OK", ",".join(result["encoders"]))


if __name__ == "__main__":
    unittest.main()
