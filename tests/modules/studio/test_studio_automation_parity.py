"""Recette pure : scénarios, frontières et seuils de comparaison."""
import runpy
from pathlib import Path
import unittest

poc=runpy.run_path(str(Path(__file__).resolve().parents[3]/"outils/parcours/studio_automation_parity.py"))


class ParityTest(unittest.TestCase):
    def test_scenarios_valid_and_boundaries(self):
        scenarios=dict(poc["scenarios"]())
        self.assertEqual(len(scenarios),3)
        for doc in scenarios.values():
            poc["native"]["plan"](doc)
        doc=scenarios["mixed_rotated_split"]
        self.assertEqual([c["effects"]["rotation"] for c in sorted(doc["tracks"][0]["clips"],key=lambda c:c["start"])],[90,270,180])
        self.assertEqual(max(c["start"]+c["duration"] for t in doc["tracks"] for c in t["clips"])//poc["FRAME"],331)
        self.assertEqual(doc["tracks"][0]["clips"][1]["source_in"],33*poc["FRAME"])
        positions=poc["positions_for"](doc,331)
        self.assertTrue({90,91,92,242,243,244,330}<=set(positions))
        self.assertTrue(scenarios["hidden_muted"]["tracks"][0]["hidden"])
        self.assertTrue(scenarios["hidden_muted"]["tracks"][2]["muted"])

    def test_metrics_and_regression_gate(self):
        a=bytes(16*12*3)
        b=bytes([10])*len(a)
        m=poc["frame_metrics"](a,b,16,12,1)
        self.assertEqual(m,{"rgb_mae":10,"max_tile_mae":10,"large_error_fraction":0})
        poc["assert_video"](m,0)
        b=bytearray(a)
        for y in range(2):
            for x in range(2):
                k=(y*16+x)*3
                b[k:k+3]=bytes([255])*3
        m=poc["frame_metrics"](a,b,16,12,1)
        self.assertLess(m["rgb_mae"],12)
        self.assertEqual(m["max_tile_mae"],255)
        with self.assertRaises(RuntimeError):
            poc["assert_video"](m,0)
