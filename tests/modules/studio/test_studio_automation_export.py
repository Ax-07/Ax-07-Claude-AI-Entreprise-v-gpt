"""Contrat du compilateur d'export de qualification, sans MLT/Qt."""
import runpy
from pathlib import Path
import unittest
from array import array
import sys

poc=runpy.run_path(str(Path(__file__).resolve().parents[3]/"outils/parcours/studio_automation_export.py"))


class AutomationExportTest(unittest.TestCase):
    def test_numeric_tables_and_rejection(self):
        expr=poc["table_expression"]
        self.assertEqual(expr([2,2,2],"n"),"2")
        self.assertEqual(expr([2,4],"n"),"if(lt(n,1),2,4)")
        for values,var in (([],"n"),([True],"n"),([2],"t;invalid"),([1]*361,"n")):
            with self.assertRaises(ValueError):
                expr(values,var)

    def test_geometry_and_alpha(self):
        doc=poc["demo_document"]()
        rows=poc["video_tables"](doc["tracks"][0]["clips"][0])
        self.assertEqual(len(rows),60)
        self.assertEqual(rows[0],(605,70,288,162,0))
        self.assertEqual(rows[15][4],128)
        self.assertGreater(rows[30][2],rows[0][2])
        self.assertLess(rows[-1][4],rows[30][4])

    def test_audio_control_and_production_gate(self):
        doc=poc["demo_document"]()
        clip=doc["tracks"][2]["clips"][0]
        samples=array("f",poc["audio_control"](clip))
        if sys.byteorder!="little":
            samples.byteswap()
        self.assertEqual(len(samples),2*2*poc["RATE"])
        self.assertEqual(samples[0],0)
        self.assertEqual(samples[1],0)
        self.assertAlmostEqual(samples[2*24000],.5*10**(-4.5/20),places=6)
        self.assertEqual(samples[48000],samples[48001])
        _,assets=poc["editor"]["fixture"]()
        with self.assertRaises(ValueError):
            poc["editor"]["validate"](doc,assets)
