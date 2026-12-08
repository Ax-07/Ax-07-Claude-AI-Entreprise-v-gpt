"""Mesure de couverture de la CI (outils/ci/couverture.py), sans dépendance."""
import json
import os
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from outils.ci import couverture  # noqa: E402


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

    def test_seuil_par_zone(self):
        exe = sorted(couverture.executable_lines(couverture.PACKAGE / "business" / "receipts.py"))
        a = self.write("a.json", {"business/receipts.py": exe})
        with unittest.mock.patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": ""}), \
                unittest.mock.patch("builtins.print") as printed:
            self.assertEqual(couverture.report([a], zones={"business/": 1}), 0)
            self.assertEqual(couverture.report([a], zones={"studio/": 1}), 1)
        self.assertIn("Couverture de studio/ 0.0 % sous le seuil de 1 %.", printed.call_args.args[0])
        self.assertEqual(couverture.zone_minimum("studio/=70"), ("studio/", 70.0))
        for bad in ("studio=70", "70", "inconnue/=5"):
            with self.assertRaises(couverture.argparse.ArgumentTypeError):
                couverture.zone_minimum(bad)
        with unittest.mock.patch("builtins.print"):
            self.assertEqual(couverture.main([a, "--minimum-zone", "business/=0.1"]), 0)
            self.assertEqual(couverture.main([a, "--minimum-zone", "business/=100"]), 1)


class CouvertureRecette(unittest.TestCase):
    """outils/ci/couverture_recette.py : la recette garde son code de sortie, la mesure est toujours écrite."""

    def setUp(self):
        from outils.ci import couverture_recette
        self.wrapper = couverture_recette
        self.dir = Path(tempfile.mkdtemp())

    def run_wrapper(self, effect):
        path = self.dir / "r.json"
        saved = []
        with unittest.mock.patch("runpy.run_module", side_effect=effect) as run, \
                unittest.mock.patch.object(couverture, "start", return_value="mesure"), \
                unittest.mock.patch.object(couverture, "save", side_effect=lambda m, p: saved.append((m, p))), \
                unittest.mock.patch.object(sys, "argv", list(sys.argv)), \
                unittest.mock.patch("sys.stderr"):
            code = self.wrapper.main([str(path), "outils.recettes.recette_fictive", "--option"])
            argv = list(sys.argv)
        self.assertEqual(saved, [("mesure", str(path))])
        run.assert_called_once_with("outils.recettes.recette_fictive", run_name="__main__", alter_sys=True)
        return code, argv

    def test_codes_de_sortie_conserves(self):
        code, argv = self.run_wrapper(lambda *a, **k: None)
        self.assertEqual((code, argv), (0, ["outils.recettes.recette_fictive", "--option"]))
        self.assertEqual(self.run_wrapper(SystemExit(0))[0], 0)
        self.assertEqual(self.run_wrapper(SystemExit(None))[0], 0)
        self.assertEqual(self.run_wrapper(SystemExit(79))[0], 79)
        self.assertEqual(self.run_wrapper(SystemExit("Recette incomplète"))[0], 1)
        with self.assertRaises(RuntimeError):
            self.run_wrapper(RuntimeError("panne"))

    def test_usage_refuse_hors_recette(self):
        with unittest.mock.patch("sys.stderr"):
            self.assertEqual(self.wrapper.main([]), 2)
            self.assertEqual(self.wrapper.main(["m.json", "ai_studio.server"]), 2)
