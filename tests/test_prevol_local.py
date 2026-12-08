"""Prévol : les erreurs de configuration sont visibles sans effet ni secret."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from outils.local.prevol_local import inspect_profile


class LocalPreflightTest(unittest.TestCase):
    def test_explicit_profile_no_writes_or_secret_leak(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {}, clear=True):
            root = Path(tmp)
            cfg = root / "config.json"
            env = root / ".env"
            cfg.write_text(json.dumps({"provider": "openai"}), encoding="utf-8")
            env.write_text("OPENAI_API_KEY=sentinelle-confidentielle\n", encoding="utf-8")
            before = {p.name: p.read_bytes() for p in root.iterdir()}
            result = inspect_profile(root)
            self.assertTrue(all(result.values()), result)
            self.assertNotIn("sentinelle-confidentielle", repr(result))
            self.assertNotIn("OPENAI_API_KEY", os.environ)
            self.assertEqual(before, {p.name: p.read_bytes() for p in root.iterdir()})
            # Une clé vide héritée garde la priorité du chargeur natif.
            with patch.dict(os.environ, {"OPENAI_API_KEY": ""}):
                self.assertFalse(inspect_profile(root)["Clé du fournisseur résolu présente (non validée)"])

    def test_invalid_missing_or_unpriced_configuration_is_not_ready(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {}, clear=True):
            root = Path(tmp)
            cfg = root / "config.json"
            self.assertFalse(any(inspect_profile(root).values()))
            for config in (
                {"config_version": 999},
                {"provider": "inconnu"},
                {"provider": "openai"},
                {"provider": "openai", "models": {"openai": {"default": "sans-tarif"}}},
                {"provider": "openai", "budget": {"daily_usd": -1}},
            ):
                with self.subTest(config=config):
                    cfg.write_text(json.dumps(config), encoding="utf-8")
                    self.assertFalse(all(inspect_profile(root).values()))
            cfg.write_text("{", encoding="utf-8")
            self.assertFalse(any(inspect_profile(root).values()))
            self.assertEqual(list(root.iterdir()), [cfg])


if __name__ == "__main__":
    unittest.main()
