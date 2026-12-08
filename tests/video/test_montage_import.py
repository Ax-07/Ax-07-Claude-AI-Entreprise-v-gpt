"""Montage : ajouter une vidéo de l'agent ou une image validée à la médiathèque (08/12/2026)."""
import hashlib
from unittest import mock

from test_server import ServerBase

from ai_studio.db import iso
from ai_studio.studio import media
from ai_studio.studio.media import import_agent_video
from ai_studio.studio.models import StudioError
from ai_studio.studio.repository import EMPTY_LICENSE, Store

FAKE_VIDEO = b"\x00\x00\x00\x18ftypmp42 video fictive de l'agent"


def fake_probe(cfg, path, suffix):
    return ("video", 2 * 240000, 1080, 1920, "h264") if suffix == ".mp4" else ("image", 0, 64, 64, "png")


class MontageImportTest(ServerBase):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.object(media, "probe", side_effect=fake_probe)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.store = Store(self.cfg)

    def agent_video(self, status="proposed", data=FAKE_VIDEO, slug="pourquoi-un-devis"):
        vid = self.db.run("INSERT INTO videos(channel, slug, title, status, created_at, updated_at) "
                          "VALUES ('promo-fr', ?, 'Titre fictif', ?, ?, ?)", (slug, status, iso(), iso()))
        folder = self.cfg.data_dir / "videos" / str(vid)
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / "video.mp4"
        path.write_bytes(data)
        self.db.run("UPDATE videos SET file=?, sha256=? WHERE id=?", (str(path), hashlib.sha256(data).hexdigest(), vid))
        return vid, path

    def test_video_de_l_agent_ajoutee_sans_droit_et_sans_doublon(self):
        vid, _ = self.agent_video()
        asset = import_agent_video(self.cfg, self.store, self.db, vid)
        self.assertEqual(asset["filename"], f"agent-{vid}-pourquoi-un-devis.mp4")
        self.assertEqual(asset["kind"], "video")
        self.assertEqual(asset["license"], EMPTY_LICENSE)
        self.assertEqual(import_agent_video(self.cfg, self.store, self.db, vid)["id"], asset["id"])
        self.assertEqual([a["id"] for a in self.store.media_list()], [asset["id"]])

    def test_video_publiee_ou_refusee_reste_utilisable(self):
        for status in ("published", "rejected", "rendered"):
            with self.subTest(status=status):
                vid, _ = self.agent_video(status=status, data=FAKE_VIDEO + status.encode(), slug="s-" + status)
                self.assertTrue(import_agent_video(self.cfg, self.store, self.db, vid)["id"])

    def test_refus_video_non_rendue_modifiee_ou_hors_dossier(self):
        for status in ("rendering", "failed"):
            vid, _ = self.agent_video(status=status, data=FAKE_VIDEO + status.encode())
            with self.subTest(status=status), self.assertRaisesRegex(StudioError, "pas encore rendue"):
                import_agent_video(self.cfg, self.store, self.db, vid)
        vid, path = self.agent_video(data=FAKE_VIDEO + b"x")
        path.write_bytes(FAKE_VIDEO + b"modifiee")
        with self.assertRaisesRegex(StudioError, "a changé"):
            import_agent_video(self.cfg, self.store, self.db, vid)
        outside = self.cfg.data_dir / "ailleurs.mp4"
        outside.write_bytes(FAKE_VIDEO)
        vid, _ = self.agent_video(data=FAKE_VIDEO + b"y")
        self.db.run("UPDATE videos SET file=?, sha256=? WHERE id=?",
                    (str(outside), hashlib.sha256(FAKE_VIDEO).hexdigest(), vid))
        with self.assertRaisesRegex(StudioError, "hors du dossier"):
            import_agent_video(self.cfg, self.store, self.db, vid)
        for bad in (0, -1, "1", 10**6):
            with self.subTest(bad=bad), self.assertRaises(StudioError):
                import_agent_video(self.cfg, self.store, self.db, bad)
        self.assertEqual(self.store.media_list(), [])

    def test_routes_du_montage(self):
        vid, _ = self.agent_video()
        origin = {"X-AI-Studio": "1", "Origin": f"http://127.0.0.1:{self.port}"}
        url = "/api/studio-edit/assets/agent-video"
        self.assertEqual(self.req("POST", url, {"id": vid}, origin, session=False)[0], 401)
        self.assertEqual(self.req("POST", url, {"id": vid}, {"X-AI-Studio": "1"})[0], 403)
        self.assertEqual(self.req("POST", url, {"id": vid, "autre": 1}, origin)[0], 400)
        status, asset, _ = self.req("POST", url, {"id": vid}, origin)
        self.assertEqual(status, 200, asset)
        self.assertTrue(asset["filename"].startswith(f"agent-{vid}-"))
        self.assertNotIn(str(self.cfg.data_dir), str(asset))
        status, error, _ = self.req("POST", url, {"id": vid + 99}, origin)
        self.assertEqual(status, 400)
        self.assertIn("introuvable", error["error"])

        # Image validée de l'agent : même médiathèque, route existante.
        image = self.cfg.data_dir / "medias" / "capture.png"
        image.parent.mkdir(parents=True, exist_ok=True)
        image.write_bytes(b"\x89PNG fictive")
        mid = self.db.run("INSERT INTO medias(file, sha256, title, source, status, created_at, updated_at) "
                          "VALUES (?, ?, 'Capture', 'proprietaire', 'approved', ?, ?)",
                          (str(image), hashlib.sha256(image.read_bytes()).hexdigest(), iso(), iso()))
        status, asset, _ = self.req("POST", "/api/studio-edit/assets/legacy", {"id": mid}, origin)
        self.assertEqual(status, 200, asset)
        self.assertEqual(asset["kind"], "image")
        self.assertEqual(len(self.req("GET", "/api/studio-edit/assets")[1]), 2)
