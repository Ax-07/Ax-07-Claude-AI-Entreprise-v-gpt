"""Rendu automatique des exports du montage (lot 7) : fil du moteur, plafond, arrêt propre, récupération manuelle."""
import io
import shutil
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest import mock

from ai_studio.config import load_config
from ai_studio.studio.models import Conflict, StudioError
from ai_studio.studio.render import auto, worker


def silence(seconds=2):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000)
        w.writeframes(b"\0\0" * 8000 * seconds)
    return buf.getvalue()


class AutoRenderTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cfg = load_config(Path(self.tmp.name))
        self.logs = []
        self.auto = auto.AutoRender(self.cfg, lambda kind, text: self.logs.append((kind, text)))

    def queue_project(self, profile="draft"):
        from ai_studio.studio import media
        from ai_studio.studio.render.jobs import Queue
        from ai_studio.studio.repository import EMPTY_LICENSE, Store
        store = Store(self.cfg)
        raw = silence()
        asset = media.import_stream(self.cfg, store, io.BytesIO(raw), "silence.wav", len(raw))
        store.set_license(asset["id"], {**EMPTY_LICENSE, "status": "owned"}, EMPTY_LICENSE)
        project = store.create("Export automatique fictif")
        doc = dict(project["document"], asset_ids=[asset["id"]], tracks=[{
            "id": "1" * 32, "type": "audio", "name": "Audio 1", "locked": False, "muted": False, "hidden": False,
            "clips": [{"id": "2" * 32, "asset_id": asset["id"], "start": 0, "source_in": 0,
                       "duration": asset["duration_ticks"]}]}])
        saved = store.change(project["id"], project["revision"], "save", doc)
        return store, Queue(store).enqueue(project["id"], saved["revision"], profile)

    def test_sans_file_rien_n_est_ouvert_ni_cree(self):
        self.assertIsNone(self.auto.step())
        self.assertFalse((Path(self.cfg.data_dir) / "studio-arrangement").exists())
        self.assertEqual(self.logs, [])

    def test_desactive_par_configuration(self):
        self.cfg.data["studio"]["auto_render"] = False
        self.assertIsNone(self.auto.start())
        self.assertFalse(auto.settings(self.cfg)["enabled"])

    def test_export_en_file_rendu_et_journalise(self):
        self.queue_project()
        done = {"id": "a" * 32, "profile": "draft", "status": "succeeded", "result": {"filename": "x/result.mp4"}}
        with mock.patch.object(worker, "run_one", return_value=done) as run:
            self.assertEqual(self.auto.step(), done)
        self.assertIs(run.call_args.kwargs["should_stop"].__self__, self.auto.stop_event)
        self.assertEqual(self.logs, [("export", "Export du montage aaaaaaaa (draft) rendu : exports/x/result.mp4")])

    def test_plafond_quotidien_signale_une_fois(self):
        self.queue_project()
        self.cfg.data["studio"]["auto_render_max_per_day"] = 1
        with mock.patch.object(auto, "started_today", return_value=1), mock.patch.object(worker, "run_one") as run:
            self.assertIsNone(self.auto.step())
            self.assertIsNone(self.auto.step())
        run.assert_not_called()
        self.assertEqual(len(self.logs), 1)
        self.assertIn("plafond de 1 export", self.logs[0][1])

    def test_export_interrompu_brutalement_jamais_repris_en_silence(self):
        self.queue_project()
        with mock.patch.object(worker, "run_one",
                               side_effect=Conflict("Export interrompu possible : vérifier les processus avant récupération")):
            self.assertIsNone(self.auto.step())
            self.assertIsNone(self.auto.step())
        self.assertEqual(self.logs, [("export", auto.RECOVER_HINT)])

    def test_arret_du_moteur_interrompt_le_processus(self):
        """Le rendu en cours s'arrête dès la demande : processus arrêté et confirmé, motif clair."""
        class FakeQueue:
            def progress(self, jid, value):
                return False
        folder = Path(self.tmp.name) / "job"
        folder.mkdir()
        job = {"id": "b" * 32, "plan": {"duration_ticks": 240000}}
        calls = []
        def should_stop():
            calls.append(1)
            return len(calls) > 2
        with self.assertRaises(StudioError) as err:
            worker.run_process(FakeQueue(), job, [sys.executable, "-c", "import time; time.sleep(60)"], folder, should_stop)
        self.assertEqual(str(err.exception), worker.STOPPED)

    def test_stop_termine_le_fil(self):
        self.cfg.data["studio"]["render_poll_seconds"] = 60
        self.assertIsNotNone(self.auto.start())
        self.assertTrue(self.auto.stop(timeout=10))

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg absent")
    def test_rendu_reel_de_bout_en_bout(self):
        store, job = self.queue_project()
        done = self.auto.step()
        self.assertEqual(done["status"], "succeeded", done)
        self.assertTrue((store.root / "exports" / done["result"]["filename"]).is_file())
        self.assertIsNone(self.auto.step())  # file vide


if __name__ == "__main__":
    unittest.main()
