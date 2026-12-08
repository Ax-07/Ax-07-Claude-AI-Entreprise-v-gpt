"""Le fichier généré doit conserver toutes les fonctions du fichier source."""
import json
import unittest
from pathlib import Path


class DashboardBuildTest(unittest.TestCase):
    def test_generated_dashboard_matches_source(self):
        root = Path(__file__).resolve().parents[2]
        source = (root / "outils/tableau/index_source.html").read_text(encoding="utf-8")
        icons = json.loads((root / "outils/tableau/icons.json").read_text(encoding="utf-8"))
        generated = (root / "ai_studio/web/index.html").read_text(encoding="utf-8")
        self.assertEqual(generated, source.replace("__ICONS__", json.dumps(icons, ensure_ascii=False)))
        for marker in ("legal_block", "uncertain", "youtube_upload", "Centre de décisions"):
            self.assertIn(marker, generated)
