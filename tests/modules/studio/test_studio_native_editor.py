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


    def test_dynamic_tracks_and_mute_hide(self):
        top = self.doc["tracks"][0]["id"]
        a2 = self.doc["tracks"][2]["id"]
        self.model.toggle_track(top, "hidden")
        self.model.toggle_track(a2, "muted")
        self.assertEqual(poc.plan(self.model.document)["video"][1], [])
        self.assertEqual(poc.plan(self.model.document)["audio"][1], [])
        v = self.model.add_track("video")
        a = self.model.add_track("audio")
        self.assertEqual(len(poc.plan(self.model.document)["video"]), 3)
        self.assertEqual(len(poc.plan(self.model.document)["audio"]), 3)
        self.model.remove_track(v)
        self.model.remove_track(a)
        self.assertEqual(len(poc.plan(self.model.document)["video"]), 2)

    def test_empty_timeline_plan(self):
        for track in self.doc["tracks"]:
            self.model.delete([c["id"] for c in track["clips"]])
            self.model.remove_track(track["id"])
        self.assertEqual(poc.plan(self.model.document), {"video": [], "audio": []})


    def test_video_order_changes_plan(self):
        top = self.doc["tracks"][0]["id"]
        self.model.reorder_track(top, 1)
        self.assertEqual(poc.plan(self.model.document)["video"],
                         [[("overlay-proxy.mp4", 60, 0, 60)], [("base-proxy.mp4", 0, 0, 180)]])


    def test_overwrite_plan_preserves_residual_source_offsets(self):
        top, base = self.doc["tracks"][:2]
        self.model.move([top["clips"][0]["id"]], 0, base["id"], magnet=False, overwrite=True)
        self.assertEqual(poc.plan(self.model.document)["video"],
                         [[("base-proxy.mp4", 0, 0, 60), ("overlay-proxy.mp4", 60, 0, 60),
                           ("base-proxy.mp4", 120, 120, 60)], []])


    def test_transform_is_independent_of_track_and_order(self):
        top, base = self.doc["tracks"][:2]
        cid = top["clips"][0]["id"]
        initial = poc.visual_layers(self.doc)[1][1]
        self.model.move([cid], 0, base["id"], magnet=False, overwrite=True)
        layers = poc.visual_layers(self.model.document)
        self.assertEqual(layers[1][1], initial)
        self.assertEqual(poc.rect_for(initial), "581 57 336 188 1.000000")
        self.assertEqual(poc.rect_for(dict(scale=100, x=0, y=0, opacity=0)), "0 0 960 540 0.000000")

    def test_transform_plan_and_revision(self):
        cid = self.doc["tracks"][0]["clips"][0]["id"]
        self.model.transform(cid, dict(scale=50, x=0, y=0, opacity=50))
        self.assertEqual(poc.rect_for(poc.visual_layers(self.model.document)[1][1]), "240 135 480 270 0.500000")
        self.model.undo()
        self.assertEqual(self.model.document, self.doc)


    def test_transient_identity_never_crosses_gesture_or_revision(self):
        a = (1, 2, "clip", 90, 50, 0, 0, 100)
        self.assertTrue(poc.transient_matches(a, a))
        self.assertFalse(poc.transient_matches(None, a))
        self.assertFalse(poc.transient_matches((2, *a[1:]), a))
        self.assertFalse(poc.transient_matches((a[0], 3, *a[2:]), a))
        self.assertFalse(poc.transient_matches((*a[:-1], 0), a))

    def test_visual_entries_keep_clip_identity(self):
        cid = self.doc["tracks"][0]["clips"][0]["id"]
        self.assertEqual(poc.visual_entries(self.doc)[1][0], cid)
        new = self.model.split(cid, 3*poc.TICKS)
        self.assertEqual([entry[0] for entry in poc.visual_entries(self.model.document)][1:], [cid, new])


    def test_rotation_geometry_fits_portrait_without_stretch(self):
        for rotation in (90, 270):
            self.assertEqual(poc.fitted_rect(dict(scale=100, x=0, y=0, opacity=100, rotation=rotation)),
                             (329, 0, 302, 540))
        self.assertEqual(poc.fitted_rect(dict(scale=100, x=0, y=0, opacity=100, rotation=180)),
                         (0, 0, 960, 540))
        self.assertEqual(poc.fitted_rect(dict(scale=50, x=10, y=-10, opacity=100, rotation=90)),
                         (501, 81, 150, 270))

    def test_rotated_layer_keeps_angle_after_direct_transform(self):
        cid = self.doc["tracks"][0]["clips"][0]["id"]
        self.model.transform(cid, dict(scale=50,x=0,y=0,opacity=100,rotation=90))
        self.model.transform(cid, dict(scale=60,x=10,y=0,opacity=100))
        self.assertEqual(poc.visual_entries(self.model.document)[1][2]["rotation"], 90)


    def test_fade_envelope(self):
        for pos,expected in ((0,0),(15,.5),(30,1),(45,.5),(59,1/30),(60,0)):
            self.assertAlmostEqual(poc.fade_factor(pos,60,30,30),expected)
        self.assertEqual(poc.fade_factor(0,60,0,0),1)
        self.assertEqual(poc.rect_for(dict(scale=100,x=0,y=0,opacity=50),.5),"0 0 960 540 0.250000")

    def test_audio_fade_pcm_source_offset(self):
        import tempfile
        import wave
        from array import array
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            count = poc.SAMPLES*3
            with wave.open(str(folder/"a.wav"),"wb") as w:
                w.setnchannels(2)
                w.setsampwidth(2)
                w.setframerate(poc.RATE)
                w.writeframes(array("h",[1000, -1000]*poc.SAMPLES+[2000,-2000]*(count-poc.SAMPLES)).tobytes())
            seg = poc.faded_audio_segment(folder,("a.wav",10,1,2),{"audio_in":poc.FRAME,"audio_out":poc.FRAME})
            self.assertEqual(seg[1:],(10,0,2))
            with wave.open(str(folder/seg[0]),"rb") as w:
                data = array("h",w.readframes(w.getnframes()))
            self.assertEqual(len(data),4*poc.SAMPLES)
            self.assertEqual(data[:2],array("h",[0,0]))
            self.assertEqual(data[poc.SAMPLES:poc.SAMPLES+2],array("h",[1000,-1000]))
            self.assertEqual(data[2*poc.SAMPLES:2*poc.SAMPLES+2],array("h",[2000,-2000]))


    def test_v3_plan_and_visual_evaluation(self):
        model = poc.editor["Timeline"](self.doc,self.assets,automation_enabled=True)
        cid=self.doc["tracks"][0]["clips"][0]["id"]
        model.set_envelope(cid,"opacity",{"interpolation":"linear","points":[
            {"offset":0,"value":0},{"offset":2*poc.TICKS,"value":100000}]})
        self.assertEqual(poc.plan(model.document),poc.plan(self.doc))
        clip=model.document["tracks"][0]["clips"][0]
        self.assertEqual(poc.visual_at(clip,90)["opacity"],50)
        self.assertEqual(poc.visual_at(clip,90)["scale"],35)

    def test_sample_values_linear_and_hold(self):
        curve={"interpolation":"linear","points":[{"offset":5,"value":0},{"offset":15,"value":100000}]}
        self.assertEqual(list(poc.sample_values(curve,5,100)),[0,0,50,100,100])
        self.assertEqual(list(poc.sample_values({**curve,"interpolation":"hold"},5,100)),[0,0,0,100,100])
        self.assertEqual(list(poc.sample_values(None,2,-6)),[-6,-6])


    def test_bezier_pcm_matches_contract(self):
        fx={"interpolation":"bezier","points":[
            {"offset":0,"value":0,"in_value":0,"out_value":0},
            {"offset":20,"value":100000,"in_value":100000,"out_value":100000}]}
        samples=list(poc.sample_values(fx,6,0))
        for i,v in enumerate(samples):
            self.assertAlmostEqual(v,float(poc.ac.evaluate(fx,i*5)/poc.ac.UNIT))


    def test_mixed_pcm_matches_contract(self):
        fx={"interpolation":"mixed","points":[
            {"offset":i*20,"value":v,"in_value":v,"out_value":v,"segment":mode}
            for i,(v,mode) in enumerate(((0,"linear"),(60000,"hold"),(20000,"bezier"),(100000,"linear")))]}
        for i,v in enumerate(poc.sample_values(fx,15,0)):
            self.assertAlmostEqual(v,float(poc.ac.evaluate(fx,i*5)/poc.ac.UNIT))


    def test_free_bezier_pcm_matches_contract(self):
        fx={"interpolation":"bezier","points":[
            {"offset":0,"value":0,"in_value":0,"out_value":0,"out_time":0},
            {"offset":80,"value":100000,"in_value":100000,"out_value":100000,
             "in_time":poc.ac.HANDLE_UNIT//2}]}
        samples=list(poc.sample_values(fx,17,0))
        self.assertAlmostEqual(samples[5],50)
        for i,v in enumerate(samples):
            self.assertAlmostEqual(v,float(poc.ac.evaluate(fx,i*5)/poc.ac.UNIT))
