"""Adaptation de snapshots et invalidation de révision sans MLT/Qt."""
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location("studio_native_editor", Path(__file__).resolve().parents[3] / "outils/parcours/studio_native_editor.py")
poc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(poc)


class EditorPlanTest(unittest.TestCase):
    def setUp(self):
        self.doc, self.assets = poc.editor["fixture"]()
        self.model = poc.editor["Timeline"](self.doc, self.assets)

    def test_initial_order_and_positions(self):
        p = poc.plan(self.doc)
        self.assertEqual(p["video"], [[("base-proxy.mp4", 0, 0, 180)], [("overlay-proxy.mp4", 60, 0, 60)]])
        self.assertEqual(p["audio"][1], [("b.wav", 60, 0, 60)])

    def test_move_trim_split_and_undo(self):
        cid = self.doc["tracks"][0]["clips"][0]["id"]
        self.model.move([cid], 2*poc.TICKS, magnet=False)
        self.model.trim(cid, "left", 5*poc.TICKS, magnet=False)
        self.model.split(cid, 5*poc.TICKS+15*poc.FRAME)
        self.assertEqual(poc.plan(self.model.document)["video"][1],
                         [("overlay-proxy.mp4", 150, 30, 15), ("overlay-proxy.mp4", 165, 45, 15)])
        self.model.undo()
        self.assertEqual(poc.plan(self.model.document)["video"][1], [("overlay-proxy.mp4", 150, 30, 30)])

    def test_delete_and_hidden(self):
        self.model.delete([self.doc["tracks"][0]["clips"][0]["id"]])
        self.assertEqual(poc.plan(self.model.document)["video"][1], [])
        self.doc["tracks"][2]["muted"] = True
        self.assertEqual(poc.plan(self.doc)["audio"][1], [])

    def test_reject_unknown_asset_and_schema(self):
        self.doc["tracks"][0]["clips"][0]["asset_id"] = "f"*32
        with self.assertRaises(ValueError):
            poc.plan(self.doc)

    def test_revision_and_clock(self):
        self.assertNotEqual(poc.cache_key(1, 20), poc.cache_key(2, 20))
        self.assertFalse(poc.accept_result(2, 1))
        self.assertTrue(poc.accept_result(2, 2))
        self.assertEqual(poc.clock_frame(30, 100000), 33)
        self.assertEqual(poc.clock_frame(350, 1000000), 359)


    def test_scrub_candidate_tracks_latest_position_in_both_directions(self):
        self.assertEqual(poc.scrub_candidate(90, 2, [10, 85, 92]), 92)
        self.assertEqual(poc.scrub_candidate(30, 92, [10, 30, 85]), 30)
        self.assertIsNone(poc.scrub_candidate(30, 30, [25, 32]))
        self.assertIsNone(poc.scrub_candidate(30, 29, [32, 90]))
        self.assertEqual(poc.scrub_candidate(30, None, [90]), 90)
        self.assertIsNone(poc.scrub_candidate(30, None, []))
