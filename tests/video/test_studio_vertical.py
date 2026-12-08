"""Format vertical (9:16) et carré de bout en bout : profils de rendu, puis vrai rendu FFmpeg en 9:16."""
import io
import json
import shutil
import struct
import subprocess
import tempfile
import unittest
import zlib
from pathlib import Path

from ai_studio.config import load_config
from ai_studio.studio.render.profiles import profile


def png(width, height, rgb=(30, 60, 200)):
    raw = b"".join(b"\0" + bytes(rgb) * width for _ in range(height))
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


class VerticalTest(unittest.TestCase):
    def test_profils_suivent_l_orientation(self):
        vertical = {"width": 1080, "height": 1920, "fps_num": 30, "fps_den": 1}
        square = {"width": 1080, "height": 1080, "fps_num": 30, "fps_den": 1}
        dims = lambda s, p: (profile(p, s)["width"], profile(p, s)["height"])
        self.assertEqual([dims(vertical, p) for p in ("draft", "standard", "high", "uhd")],
                         [(480, 852), (720, 1280), (1080, 1920), (1080, 1920)])   # jamais d'agrandissement
        self.assertEqual([dims(square, p) for p in ("draft", "standard", "high")], [(480, 480), (720, 720), (1080, 1080)])

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg absent")
    def test_rendu_reel_vertical(self):
        from ai_studio.studio import media
        from ai_studio.studio.render.auto import AutoRender
        from ai_studio.studio.render.jobs import Queue
        from ai_studio.studio.repository import EMPTY_LICENSE, Store
        with tempfile.TemporaryDirectory() as tmp:
            cfg = load_config(Path(tmp))
            store = Store(cfg)
            raw = png(64, 64)
            asset = media.import_stream(cfg, store, io.BytesIO(raw), "carre.png", len(raw))
            store.set_license(asset["id"], {**EMPTY_LICENSE, "status": "owned"}, EMPTY_LICENSE)
            project = store.create("Short fictif", "9:16")
            self.assertEqual((project["document"]["settings"]["width"], project["document"]["settings"]["height"]), (1080, 1920))
            doc = dict(project["document"], asset_ids=[asset["id"]], tracks=[{
                "id": "1" * 32, "type": "video", "name": "Vidéo 1", "locked": False, "muted": False, "hidden": False,
                "clips": [{"id": "2" * 32, "asset_id": asset["id"], "start": 0, "source_in": 0, "duration": 240000}]}])
            saved = store.change(project["id"], project["revision"], "save", doc)
            Queue(store).enqueue(project["id"], saved["revision"], "draft")
            done = AutoRender(cfg).step()
            self.assertEqual(done["status"], "succeeded", done)
            out = store.root / "exports" / done["result"]["filename"]
            probe = json.loads(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                               "stream=width,height", "-of", "json", str(out)],
                                              capture_output=True, text=True, check=True).stdout)["streams"][0]
            self.assertEqual((probe["width"], probe["height"]), (480, 852))


if __name__ == "__main__":
    unittest.main()
