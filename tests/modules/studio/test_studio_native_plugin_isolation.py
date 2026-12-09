"""Tests du démarrage isolé, sans dépendance Qt, MLT ni FFmpeg."""
import contextlib
import importlib.util
import io
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[3] / "outils/parcours/studio_native_poc.py"
spec = importlib.util.spec_from_file_location("studio_native_poc", SCRIPT)
poc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(poc)


class NativePluginIsolationTest(unittest.TestCase):
    def assert_isolated(self):
        names = os.environ["MLT_REPOSITORY_DENY"].split(":")
        self.assertIn("libmltladspa", names)
        self.assertEqual(names.count("libmltladspa"), 1)
        directories = {os.environ[key] for key in ("VST_PATH", "LADSPA_PATH", "LV2_PATH")}
        self.assertEqual(len(directories), 1)
        directory = Path(directories.pop())
        self.assertTrue(directory.is_dir())
        self.assertEqual(list(directory.iterdir()), [])

    def test_existing_denials_preserved_and_paths_replaced(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, {
            "MLT_REPOSITORY_DENY": "libmltfoo:libmltladspa",
            "VST_PATH": "user-vst", "LADSPA_PATH": "user-ladspa", "LV2_PATH": "user-lv2"
        }):
            poc.isolate_audio_plugins(Path(temp))
            self.assert_isolated()
            self.assertIn("libmltfoo", os.environ["MLT_REPOSITORY_DENY"].split(":"))

    def test_all_modes_isolate_before_mlt_import_and_construction(self):
        import builtins
        original_import = builtins.__import__
        fake = types.ModuleType("mlt7")

        def checked_import(name, *args, **kwargs):
            if name == "mlt7":
                self.assert_isolated()
                return fake
            return original_import(name, *args, **kwargs)

        for flags in ([], ["--check"], ["--smoke"]):
            with self.subTest(flags=flags), patch.dict(os.environ, {
                "MLT_REPOSITORY_DENY": "", "VST_PATH": "user-vst"
            }), patch.object(sys, "argv", ["studio_native_poc.py", *flags]), \
                 patch.object(builtins, "__import__", side_effect=checked_import), \
                 patch.object(poc, "fixtures", return_value=[]), \
                 patch.object(poc, "Montage") as montage, \
                 patch.object(poc, "gui", return_value=0) as gui, \
                 contextlib.redirect_stdout(io.StringIO()):
                def create(*args):
                    self.assert_isolated()
                    return montage.return_value
                montage.side_effect = create
                montage.return_value.verify.return_value = {"status": "ok"}
                self.assertEqual(poc.main(), 0)
                montage.assert_called_once()
                if flags == ["--check"]:
                    montage.return_value.verify.assert_called_once()
                    gui.assert_not_called()
                else:
                    gui.assert_called_once()
