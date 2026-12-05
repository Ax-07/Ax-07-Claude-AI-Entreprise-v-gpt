import io
import sqlite3
from contextlib import closing
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from ai_studio.studio.models import Conflict, StudioError
from ai_studio.studio.repository import Store
from ai_studio.studio import media


class ProjectsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cfg = SimpleNamespace(data_dir=Path(self.tmp.name))
        self.store = Store(self.cfg)

    def test_history_and_reopen(self):
        p = self.store.create("Démo", "9:16")
        pid = p["id"]
        p["document"]["name"] = "Montage"
        p = self.store.change(pid, 1, "save", p["document"])
        p = self.store.change(pid, 2, "undo")
        self.assertEqual(p["document"]["name"], "Démo")
        p = self.store.change(pid, 3, "redo")
        self.assertEqual(p["document"]["name"], "Montage")
        p["document"]["archived"] = True
        p = self.store.change(pid, 4, "save", p["document"])
        s = Store(self.cfg)
        self.assertEqual(s.get(pid), p)
        self.assertEqual(len(s.history(pid)), 5)
        copy = s.duplicate(pid, "Copie", 5)
        self.assertNotEqual(copy["id"], pid)
        self.assertFalse(copy["document"]["archived"])
        self.assertTrue(s.get(pid)["document"]["archived"])
        self.assertEqual(s.change(pid, 5, "restore", 1)["document"]["name"], "Démo")

    def test_undo_branch_and_stale_write(self):
        p = self.store.create("A")
        pid = p["id"]
        for n, name in ((1, "B"), (2, "C")):
            p["document"]["name"] = name
            p = self.store.change(pid, n, "save", p["document"])
        p = self.store.change(pid, 3, "undo")
        p = self.store.change(pid, 4, "undo")
        p = self.store.change(pid, 5, "redo")
        self.assertEqual(p["document"]["name"], "B")
        p["document"]["name"] = "D"
        p = self.store.change(pid, 6, "save", p["document"])
        self.assertFalse(p["can_redo"])
        with self.assertRaises(Conflict):
            self.store.change(pid, 6, "save", p["document"])
        self.assertEqual(len(self.store.history(pid)), 7)

    def test_concurrent_edit_only_one_wins(self):
        p = self.store.create("A")
        def attempt(name):
            doc = {**p["document"], "name": name}
            try:
                Store(self.cfg).change(p["id"], 1, "save", doc)
                return True
            except Conflict:
                return False
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(attempt, ["B", "C"])), [False, True])
        self.assertEqual(self.store.get(p["id"])["revision"], 2)

    def test_invalid_document_does_not_create_revision(self):
        p = self.store.create("A")
        p["document"]["asset_ids"] = ["0"*32]
        with self.assertRaises(StudioError):
            self.store.change(p["id"], 1, "save", p["document"])
        self.assertEqual(self.store.get(p["id"])["revision"], 1)
        p["document"]["asset_ids"] = []
        p["document"]["shell"] = "anything"
        with self.assertRaises(StudioError):
            self.store.change(p["id"], 1, "save", p["document"])

    def test_abrupt_process_exit_rolls_back(self):
        p = self.store.create("A")
        code = ("import sqlite3,sys,os;"
                "c=sqlite3.connect(sys.argv[1]);c.execute('BEGIN IMMEDIATE');"
                "c.execute('UPDATE studio_projects SET head=999');os._exit(17)")
        result = subprocess.run([sys.executable, "-c", code, str(self.store.path)], check=False)
        self.assertEqual(result.returncode, 17)
        self.assertEqual(Store(self.cfg).get(p["id"]), p)

    def test_unknown_schema_refused(self):
        self.store.create("A")
        with closing(sqlite3.connect(self.store.path)) as conn, conn:
            conn.execute("PRAGMA user_version=99")
        with self.assertRaises(StudioError):
            self.store.list()

    def test_import_dedup_and_recovery_simulated_probe(self):
        original = self.cfg.data_dir / "original.wav"
        original.write_bytes(b"fake bytes")
        with patch.object(media, "probe", return_value=("audio", 240000, None, None, "pcm_s16le")):
            def upload():
                with original.open("rb") as f:
                    return media.import_stream(self.cfg, self.store, f, original.name, original.stat().st_size)
            with patch.object(media, "sync_dir", side_effect=OSError("interruption")):
                with self.assertRaises(OSError):
                    upload()
            self.assertEqual(self.store.media_list(), [])
            a = upload()
            self.assertEqual(upload()["id"], a["id"])
            self.assertEqual(original.read_bytes(), b"fake bytes")
            self.assertEqual(len(list(self.store.blobs.iterdir())), 1)
            self.assertFalse(list(self.store.staging.iterdir()))
            p = self.store.create("A")
            p["document"]["asset_ids"] = [a["id"]]
            p["document"]["tracks"] = [{"id":"1"*32,"type":"audio","name":"Son","locked":False,
                                       "muted":False,"hidden":False,"clips":[{"id":"2"*32,"asset_id":a["id"],
                                       "start":0,"source_in":0,"duration":240000}]}]
            p = self.store.change(p["id"], 1, "save", p["document"])
            p["document"]["tracks"][0]["clips"][0]["duration"] += 1
            with self.assertRaises(StudioError):
                self.store.change(p["id"], 2, "save", p["document"])

    def test_reject_paths_size_interruption_and_formats(self):
        with patch.object(media, "probe") as probe:
            for name, size, data in (("../x.wav",1,b"x"),("a\\\\x.wav",1,b"x"),
                                     ("x.m3u8",1,b"x"),("x.wav",media.MAX_BYTES+1,b"x"),
                                     ("x.wav",5,b"x"),("x.wav",-1,b"x")):
                with self.subTest(name=name,size=size), self.assertRaises(StudioError):
                    media.import_stream(self.cfg,self.store,io.BytesIO(data),name,size)
            probe.assert_not_called()
        self.assertFalse(list(self.store.staging.iterdir()))

    def test_storage_symlink_rejected(self):
        target = self.cfg.data_dir / "outside"
        target.mkdir()
        alias = self.store.root / "alias"
        try:
            alias.symlink_to(target, target_is_directory=True)
        except OSError:
            self.skipTest("Création de symlink non autorisée sur cette machine")
        from ai_studio.studio.security import checked
        with self.assertRaises(StudioError):
            checked(alias, "dir")


class RealProbeTest(unittest.TestCase):
    def test_real_wave_and_invalid_media(self):
        import wave
        from ai_studio.config import load_config
        from ai_studio.video import _which
        with tempfile.TemporaryDirectory() as tmp:
            cfg = load_config(Path(tmp))
            if not _which(cfg, "ffprobe"):
                self.skipTest("FFprobe absent")
            store = Store(cfg)
            raw = io.BytesIO()
            with wave.open(raw, "wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000)
                w.writeframes(b"\x00\x00"*8000)
            data = raw.getvalue()
            a = media.import_stream(cfg, store, io.BytesIO(data), "ton.wav", len(data))
            self.assertEqual(a["kind"], "audio")
            self.assertEqual(a["duration_ticks"], 240000)
            with self.assertRaises(StudioError):
                media.import_stream(cfg, store, io.BytesIO(b"not wav"), "fake.wav", 7)

    def test_real_generated_video(self):
        from ai_studio.config import load_config
        from ai_studio.video import _which
        with tempfile.TemporaryDirectory() as tmp:
            cfg = load_config(Path(tmp))
            ffmpeg = _which(cfg, "ffmpeg")
            if not ffmpeg or not _which(cfg, "ffprobe"):
                self.skipTest("FFmpeg/FFprobe absent")
            path = Path(tmp) / "test.mp4"
            subprocess.run([ffmpeg,"-v","error","-f","lavfi","-i","color=c=blue:s=64x64:d=1",
                            "-c:v","libx264","-pix_fmt","yuv420p",str(path)],check=True,timeout=30)
            store = Store(cfg)
            with path.open("rb") as f:
                a = media.import_stream(cfg,store,f,path.name,path.stat().st_size)
            self.assertEqual((a["kind"],a["width"],a["height"]),("video",64,64))
