"""Ligne de commande du montage (`python -m ai_studio.studio`) : archives, file d'export, erreurs."""
import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from ai_studio.config import load_config
from ai_studio.db import DB
from ai_studio.studio import __main__ as cli
from ai_studio.studio import media
from ai_studio.studio.repository import EMPTY_LICENSE, Store
from ai_studio.studio.templates.repository import Catalog


def silence(seconds=1):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000)
        w.writeframes(b"\0\0" * 8000 * seconds)
    return buf.getvalue()


class StudioCliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.cfg = load_config(self.root)
        DB(self.cfg.db_path).conn.close()
        self.data = Path(self.cfg.data_dir)

    def run_cli(self, *args):
        """Exécute la commande ; renvoie (code de sortie, sortie standard décodée, erreurs)."""
        out, err = io.StringIO(), io.StringIO()
        code = 0
        argv = ["ai_studio.studio", "--data-dir", str(self.data), *map(str, args)]
        with mock.patch.object(sys, "argv", argv), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            try:
                cli.main()
            except SystemExit as exit_:
                code = exit_.code or 0
        text = out.getvalue().strip()
        return code, (json.loads(text) if text else None), err.getvalue()

    def project_with_audio(self):
        store = Store(self.cfg)
        raw = silence()
        asset = media.import_stream(self.cfg, store, io.BytesIO(raw), "silence.wav", len(raw))
        store.set_license(asset["id"], {**EMPTY_LICENSE, "status": "owned"}, EMPTY_LICENSE)
        project = store.create("Projet de la ligne de commande")
        doc = dict(project["document"], asset_ids=[asset["id"]], tracks=[{
            "id": "1" * 32, "type": "audio", "name": "Audio 1", "locked": False, "muted": False, "hidden": False,
            "clips": [{"id": "2" * 32, "asset_id": asset["id"], "start": 0, "source_in": 0,
                       "duration": asset["duration_ticks"]}]}])
        return store, store.change(project["id"], project["revision"], "save", doc)

    def test_liste_vide_puis_projet(self):
        self.assertEqual(self.run_cli("list")[:2], (0, []))
        _, saved = self.project_with_audio()
        code, result, _ = self.run_cli("list")
        self.assertEqual(code, 0)
        self.assertEqual(result, [{"id": saved["id"], "name": "Projet de la ligne de commande",
                                   "revision": saved["revision"]}])

    def test_export_import_et_sauvegarde_restauree_ailleurs(self):
        _, saved = self.project_with_audio()
        archive = self.root / "projet.zip"
        code, result, err = self.run_cli("export", saved["id"], archive)
        self.assertEqual(code, 0, err)
        self.assertTrue(archive.is_file())
        self.assertTrue(result)
        code, imported, err = self.run_cli("import", archive)
        self.assertEqual(code, 0, err)
        self.assertNotEqual(imported["project"]["id"], saved["id"])
        self.assertEqual(imported["license_conflicts"], [])
        self.assertEqual(len(self.run_cli("list")[1]), 2)

        backup = self.root / "sauvegarde.zip"
        self.assertEqual(self.run_cli("backup", backup)[0], 0)
        destination = self.root / "restauration"
        code, _, err = self.run_cli("restore", backup, destination)
        self.assertEqual(code, 0, err)
        restored = Store(SimpleNamespace(data_dir=destination, get=lambda *keys, default=None: default))
        self.assertEqual(sorted(p["revision"] for p in restored.list()), [1, saved["revision"]])
        # Restaurer deux fois vers la même destination est refusé : aucun fichier actif écrasé.
        code, _, err = self.run_cli("restore", backup, destination)
        self.assertEqual(code, 1)
        self.assertIn("destination", err.lower())

    def test_modele_exporte_puis_importe(self):
        store, saved = self.project_with_audio()
        template = Catalog(store).capture(saved["id"], saved["revision"], "Modèle CLI", "autre")
        archive = self.root / "modele.zip"
        code, _, err = self.run_cli("template-export", template["template_id"], archive)
        self.assertEqual(code, 0, err)
        code, result, err = self.run_cli("template-import", archive)
        self.assertEqual(code, 0, err)
        self.assertTrue(result)
        self.assertEqual(len(Catalog(Store(self.cfg)).list()), 2)

    def test_file_d_export_par_la_ligne_de_commande(self):
        _, saved = self.project_with_audio()
        code, job, err = self.run_cli("render-enqueue", saved["id"], saved["revision"], "draft")
        self.assertEqual(code, 0, err)
        self.assertEqual(job["status"], "queued")
        self.assertEqual([j["id"] for j in self.run_cli("render-list")[1]], [job["id"]])
        self.assertEqual(self.run_cli("render-status", job["id"])[1]["id"], job["id"])
        code, cancelled, err = self.run_cli("render-cancel", job["id"])
        self.assertEqual(code, 0, err)
        self.assertEqual(cancelled["status"], "cancelled")
        self.assertEqual(self.run_cli("render-recover", "--confirmed-stopped")[1], {"interrupted": 0})
        # Plus rien en file : render-next ne rend rien et sort sans erreur.
        self.assertEqual(self.run_cli("render-next")[:2], (0, None))

    def test_render_next_en_echec_sort_en_erreur(self):
        _, saved = self.project_with_audio()
        self.run_cli("render-enqueue", saved["id"], saved["revision"], "draft")
        failed = {"id": "a" * 32, "status": "failed"}
        with mock.patch("ai_studio.studio.render.worker.run_one", return_value=failed):
            code, result, _ = self.run_cli("render-next")
        self.assertEqual((code, result), (1, failed))

    def test_recover_et_erreurs_lisibles(self):
        self.assertEqual(self.run_cli("recover")[:2], (0, "Temporaires récupérés en quarantaine"))
        code, _, err = self.run_cli("export", "f" * 32, self.root / "absent.zip")
        self.assertEqual(code, 1)
        self.assertTrue(err.startswith("Studio : "), err)
        code, _, err = self.run_cli("render-status", "f" * 32)
        self.assertEqual(code, 1)
        self.assertTrue(err.startswith("Studio : "), err)

    def test_repertoire_data_absent(self):
        shutil.rmtree(self.data)
        code, _, err = self.run_cli("list")
        self.assertEqual(code, 1)
        self.assertIn("Studio : ", err)

    def test_precontrole_natif(self):
        code, _, err = self.run_cli("native-inspect-exports")
        self.assertEqual(code, 1)
        self.assertIn("Store Studio absent", err)
        _, saved = self.project_with_audio()
        code, report, err = self.run_cli("native-inspect-exports")
        self.assertEqual(code, 0, err)
        self.assertEqual(report["version"], 1)
        job = self.run_cli("render-enqueue", saved["id"], saved["revision"], "draft")[1]
        code, _, err = self.run_cli("native-inspect-exports")
        self.assertEqual(code, 1)
        self.assertIn("non terminal", err)
        self.run_cli("render-cancel", job["id"])
        code, report, err = self.run_cli("native-inspect-exports")
        self.assertEqual(code, 0, err)
        self.assertEqual(report["jobs"], 1)

    def test_binaires_passes_a_la_configuration(self):
        seen = {}

        def fake_execute(cfg, args, parser):
            seen["ffmpeg"] = cfg.get("video", "ffmpeg")
            seen["font"] = cfg.get("video", "font", default="aucune")

        with mock.patch.object(cli, "execute", side_effect=fake_execute):
            out = io.StringIO()
            argv = ["ai_studio.studio", "--data-dir", str(self.data), "--ffmpeg", "/opt/ffmpeg", "list"]
            with mock.patch.object(sys, "argv", argv), contextlib.redirect_stdout(out):
                cli.main()
        self.assertEqual(seen, {"ffmpeg": str(Path("/opt/ffmpeg")), "font": "aucune"})


if __name__ == "__main__":
    unittest.main()
