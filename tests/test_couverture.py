"""Mesure de couverture de la CI (outils/couverture.py), sans dépendance."""
import json
import os
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from outils import couverture  # noqa: E402


class Couverture(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.summary = self.dir / "resume.md"

    def write(self, name, data):
        path = self.dir / name
        path.write_text(json.dumps(data), encoding="utf-8")
        return str(path)

    def test_lignes_executables_y_compris_fonctions_imbriquees(self):
        src = self.dir / "m.py"
        src.write_text("x = 1\n\ndef f():\n    def g():\n        return 2\n    return g()\n", encoding="utf-8")
        self.assertEqual(couverture.executable_lines(src), {1, 3, 4, 5, 6})
        bad = self.dir / "bad.py"
        bad.write_text("def (:\n", encoding="utf-8")
        self.assertEqual(couverture.executable_lines(bad), set())

    def test_zones_du_plan_d_audit(self):
        self.assertEqual(couverture.zone("business/invoices.py"), "business/")
        self.assertEqual(couverture.zone("tools/core.py"), "Outils des agents (tools/)")
        self.assertEqual(couverture.zone("server.py"), "Socle")

    def test_rapport_fusionne_et_seuil(self):
        exe = sorted(couverture.executable_lines(couverture.PACKAGE / "business" / "receipts.py"))
        a = self.write("a.json", {"business/receipts.py": exe[:3]})
        b = self.write("b.json", {"business/receipts.py": exe[2:5], "inconnu.py": [1]})
        with unittest.mock.patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": str(self.summary)}), \
                unittest.mock.patch("builtins.print"):
            self.assertEqual(couverture.report([a, b], minimum=0), 0)
            self.assertEqual(couverture.report([a, b], minimum=99.9), 1)
        text = self.summary.read_text(encoding="utf-8")
        self.assertIn("| business/ | 5 |", text)
        self.assertIn("| **Total** | **5** |", text)

    def test_mesure_en_processus(self):
        mesure = couverture.start()
        if not hasattr(sys, "monitoring"):
            self.assertIsNone(mesure)             # Python 3.10 et 3.11 : rien n'est mesuré
            return
        try:
            from ai_studio.business import receipts
            receipts.csv_text([])
        finally:
            couverture.save(mesure, self.dir / "m.json")
        data = json.loads((self.dir / "m.json").read_text(encoding="utf-8"))
        self.assertTrue(data["business/receipts.py"])
        self.assertTrue(all(not k.startswith("/") for k in data))
