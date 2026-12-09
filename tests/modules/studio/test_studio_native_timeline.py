"""Contrats d'édition du lot 04A, sans Qt ni MLT."""
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location("native_timeline", Path(__file__).resolve().parents[3] / "outils/parcours/studio_native_timeline.py")
poc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(poc)


class TimelineTest(unittest.TestCase):
    def setUp(self):
        doc, self.assets = poc.fixture()
        self.model = poc.Timeline(doc, self.assets)
        self.doc = doc
        self.top, self.base, self.a2, self.a1 = doc["tracks"]
        self.cid = self.top["clips"][0]["id"]

    def test_move_history_and_cache_revision(self):
        self.model.move([self.cid], poc.TICKS, magnet=False)
        self.assertEqual(self.model.document["tracks"][0]["clips"][0]["start"], 3*poc.TICKS)
        self.assertEqual(self.model.cache_identity, 1)
        self.model.undo()
        self.assertEqual(self.model.document, self.doc)
        self.assertEqual(self.model.cache_identity, 2)
        self.model.redo()
        self.assertEqual(self.model.cache_identity, 3)
        self.model.undo()
        self.model.delete([self.cid])
        self.assertFalse(self.model.can_redo)

    def test_invalid_move_is_atomic(self):
        for dest in (self.base["id"], self.a1["id"]):
            with self.assertRaises(ValueError):
                self.model.move([self.cid], 0, dest)
            self.assertEqual(self.model.document, self.doc)
            self.assertEqual(self.model.revision, 0)
            self.assertFalse(self.model.can_undo)

    def test_trim_split_source_mapping(self):
        self.model.trim(self.cid, "left", 3*poc.TICKS, magnet=False)
        c = self.model.document["tracks"][0]["clips"][0]
        self.assertEqual((c["start"], c["source_in"], c["duration"]), (3*poc.TICKS, poc.TICKS, poc.TICKS))
        new = self.model.split(self.cid, 3*poc.TICKS+poc.FRAME)
        right = next(c for c in self.model.document["tracks"][0]["clips"] if c["id"] == new)
        self.assertEqual(right["source_in"], poc.TICKS+poc.FRAME)
        poc.validate(self.model.document, self.assets)

    def test_trim_rejects_source_overrun(self):
        with self.assertRaises(ValueError):
            self.model.trim(self.cid, "right", 10*poc.TICKS, magnet=False)
        self.assertEqual(self.model.document, self.doc)

    def test_group_move_preserves_offsets(self):
        other = self.a2["clips"][0]["id"]
        self.model.move([self.cid, other], poc.TICKS, magnet=False)
        self.assertEqual([self.model.document["tracks"][i]["clips"][0]["start"] for i in (0, 2)], [3*poc.TICKS]*2)

    def test_snap_and_noop(self):
        self.assertEqual(self.model.snap(6*poc.TICKS+poc.FRAME), 6*poc.TICKS)
        self.assertFalse(self.model.move([self.cid], 0, magnet=False))
        self.assertEqual(self.model.revision, 0)

    def test_locked_and_archived(self):
        self.doc["tracks"][0]["locked"] = True
        model = poc.Timeline(self.doc, self.assets)
        with self.assertRaises(ValueError):
            model.delete([self.cid])
        self.doc["tracks"][0]["locked"] = False
        self.doc["archived"] = True
        model = poc.Timeline(self.doc, self.assets)
        with self.assertRaises(ValueError):
            model.delete([self.cid])

    def test_snapshot_isolated(self):
        snapshot = self.model.document
        snapshot["tracks"].clear()
        self.assertEqual(self.model.document, self.doc)

    def test_move_to_compatible_empty_track(self):
        self.model.delete([self.base["clips"][0]["id"]])
        self.model.move([self.cid], 0, self.base["id"], magnet=False)
        doc = self.model.document
        self.assertEqual(doc["tracks"][0]["clips"], [])
        self.assertEqual(doc["tracks"][1]["clips"][0]["id"], self.cid)
        poc.validate(doc, self.assets)


    def test_drag_report_empty_and_summary(self):
        self.assertIsNone(poc.gesture_report([]))
        self.assertEqual(poc.gesture_report([2, 1, 3]),
                         {"count": 3, "median_ms": 2, "max_ms": 3})

    def test_trim_noop_does_not_create_history(self):
        self.assertFalse(self.model.trim(self.cid, "left", 2*poc.TICKS, magnet=False))
        self.assertFalse(self.model.trim(self.cid, "right", 4*poc.TICKS, magnet=False))
        self.assertEqual(self.model.revision, 0)


    def test_track_lifecycle_and_history(self):
        tid = self.model.add_track("video")
        self.assertEqual(self.model.document["tracks"][0]["id"], tid)
        self.model.rename_track(tid, "Plans de coupe")
        self.model.reorder_track(tid, 1)
        self.assertEqual(self.model.document["tracks"][1]["id"], tid)
        self.model.remove_track(tid)
        self.assertEqual(self.model.document, self.doc)
        self.model.undo()
        self.assertEqual(self.model.document["tracks"][1]["name"], "Plans de coupe")

    def test_track_safety(self):
        tid = self.top["id"]
        with self.assertRaises(ValueError):
            self.model.remove_track(tid)
        with self.assertRaises(ValueError):
            self.model.toggle_track(tid, "muted")
        self.model.toggle_track(tid, "locked")
        with self.assertRaises(ValueError):
            self.model.move([self.cid], poc.TICKS)
        with self.assertRaises(ValueError):
            self.model.reorder_track(tid, 1)
        with self.assertRaises(ValueError):
            self.model.rename_track(tid, "Interdit")
        self.model.toggle_track(tid, "hidden")
        self.model.toggle_track(tid, "locked")
        self.assertTrue(self.model.document["tracks"][0]["hidden"])

    def test_track_limit_and_wrong_type_reorder(self):
        for _ in range(4):
            self.model.add_track("audio")
        before = self.model.document
        with self.assertRaises(ValueError):
            self.model.add_track("video")
        with self.assertRaises(ValueError):
            self.model.reorder_track(self.base["id"], 1)
        self.assertEqual(self.model.document, before)


    def test_move_vertical_and_horizontal_is_one_revision(self):
        cid = self.cid
        dest = self.base["id"]
        self.model.move([cid], 5*poc.TICKS, dest, magnet=False)
        doc = self.model.document
        self.assertEqual(self.model.revision, 1)
        self.assertEqual(doc["tracks"][0]["clips"], [])
        clip = next(c for c in doc["tracks"][1]["clips"] if c["id"] == cid)
        self.assertEqual((clip["start"], clip["source_in"], clip["duration"]),
                         (7*poc.TICKS, 0, 2*poc.TICKS))
        self.model.undo()
        self.assertEqual(self.model.document, self.doc)

    def test_drop_locked_destination_rejected(self):
        dest = self.model.add_track("video")
        self.model.toggle_track(dest, "locked")
        before = self.model.document
        with self.assertRaises(ValueError):
            self.model.move([self.cid], 0, dest, magnet=False)
        self.assertEqual(self.model.document, before)

    def test_group_vertical_rejected_atomically(self):
        dest = self.model.add_track("video")
        before = self.model.document
        with self.assertRaises(ValueError):
            self.model.move([self.cid, self.a2["clips"][0]["id"]], 0, dest)
        self.assertEqual(self.model.document, before)


    def test_overwrite_splits_and_preserves_source_and_history(self):
        cid = self.cid
        base = self.base["clips"][0]
        self.model.move([cid], 0, self.base["id"], magnet=False, overwrite=True)
        doc = self.model.document
        left, inserted, right = doc["tracks"][1]["clips"]
        self.assertEqual((left["id"], left["start"], left["duration"]), (base["id"], 0, 2*poc.TICKS))
        self.assertEqual(inserted["id"], cid)
        self.assertEqual((right["start"], right["source_in"], right["duration"]),
                         (4*poc.TICKS, 4*poc.TICKS, 2*poc.TICKS))
        self.assertNotEqual(right["id"], base["id"])
        self.assertEqual(doc["tracks"][0]["clips"], [])
        self.assertEqual(doc["tracks"][2:], self.doc["tracks"][2:])
        self.assertEqual(self.model.revision, 1)
        self.model.undo()
        self.assertEqual(self.model.document, self.doc)
        self.model.redo()
        self.assertEqual(self.model.document, doc)

    def test_overwrite_interval_all_boundary_cases(self):
        c = {"id": "a"*32, "asset_id": "b"*32, "start": 10, "source_in": 20, "duration": 10}
        cut = self.model.overwrite_interval
        self.assertEqual(cut([c], 0, 10), [c])
        self.assertEqual(cut([c], 20, 30), [c])
        self.assertEqual(cut([c], 10, 20), [])
        self.assertEqual(cut([c], 5, 15), [{**c, "start": 15, "source_in": 25, "duration": 5}])
        self.assertEqual(cut([c], 15, 25), [{**c, "duration": 5}])
        self.assertEqual(cut([c], 5, 25), [])
        self.assertEqual(c["duration"], 10)

    def test_overwrite_multiple_targets_and_same_track(self):
        self.model.split(self.base["clips"][0]["id"], 3*poc.TICKS)
        self.model.move([self.cid], 0, self.base["id"], magnet=False, overwrite=True)
        clips = self.model.document["tracks"][1]["clips"]
        self.assertEqual([(c["start"], c["duration"]) for c in clips],
                         [(0, 2*poc.TICKS), (2*poc.TICKS, 2*poc.TICKS), (4*poc.TICKS, 2*poc.TICKS)])
        self.model.move([self.cid], poc.TICKS, magnet=False, overwrite=True)
        clips = self.model.document["tracks"][1]["clips"]
        self.assertEqual([(c["start"], c["duration"]) for c in clips],
                         [(0, 2*poc.TICKS), (3*poc.TICKS, 2*poc.TICKS), (5*poc.TICKS, poc.TICKS)])
        self.assertEqual(clips[-1]["source_in"], 5*poc.TICKS)

    def test_overwrite_safety_and_group_rejection(self):
        self.model.toggle_track(self.base["id"], "locked")
        before = self.model.document
        rev = self.model.revision
        for ids, target in (([self.cid], self.base["id"]),
                            ([self.cid], self.a1["id"]),
                            ([self.cid, self.a2["clips"][0]["id"]], None)):
            with self.assertRaises(ValueError):
                self.model.move(ids, 0, target, magnet=False, overwrite=True)
            self.assertEqual(self.model.document, before)
            self.assertEqual(self.model.revision, rev)


    def test_transform_survives_split_move_overwrite_and_undo(self):
        effects = dict(scale=50, x=12, y=-8, opacity=75)
        self.model.transform(self.cid, effects)
        right = self.model.split(self.cid, 3*poc.TICKS)
        self.model.move([right], 0, self.base["id"], magnet=False, overwrite=True)
        doc = self.model.document
        self.assertEqual(doc["tracks"][0]["clips"][0]["effects"], effects)
        moved = next(c for c in doc["tracks"][1]["clips"] if c["id"] == right)
        self.assertEqual(moved["effects"], effects)
        self.model.undo()
        self.assertTrue(all(c["effects"] == effects for c in self.model.document["tracks"][0]["clips"]))

    def test_transform_validation_and_lock(self):
        before = self.model.document
        with self.assertRaises(ValueError):
            self.model.transform(self.cid, dict(scale=201, x=0, y=0, opacity=100))
        with self.assertRaises(ValueError):
            self.model.transform(self.a2["clips"][0]["id"], poc.TRANSFORM_DEFAULTS)
        self.assertEqual(self.model.document, before)
        self.model.toggle_track(self.top["id"], "locked")
        with self.assertRaises(ValueError):
            self.model.transform(self.cid, poc.TRANSFORM_DEFAULTS)


    def test_copy_snapshot_and_paste_preserve_properties_without_new_asset(self):
        snapshot = self.model.copy_clips([self.cid])
        self.model.transform(self.cid, dict(scale=50, x=0, y=0, opacity=100))
        copies = self.model.paste_clips(snapshot, 4*poc.TICKS)
        doc = self.model.document
        self.assertEqual(doc["asset_ids"], self.doc["asset_ids"])
        original, copied = doc["tracks"][0]["clips"]
        self.assertEqual(copied["id"], copies[0])
        self.assertNotEqual(copied["id"], original["id"])
        self.assertEqual(copied["effects"], self.top["clips"][0]["effects"])
        self.assertEqual(copied["source_in"], original["source_in"])
        self.assertEqual(copied["duration"], original["duration"])
        self.assertEqual(copied["start"], 4*poc.TICKS)

    def test_duplicate_group_relative_offsets_and_history(self):
        aud = self.a2["clips"][0]["id"]
        ids = self.model.duplicate_clips([self.cid, aud])
        doc = self.model.document
        copies = [c for t in doc["tracks"] for c in t["clips"] if c["id"] in ids]
        self.assertEqual(len(copies), 2)
        self.assertTrue(all(c["start"] == 4*poc.TICKS for c in copies))
        self.assertEqual(self.model.revision, 1)
        self.model.undo()
        self.assertEqual(self.model.document, self.doc)
        self.model.redo()
        self.assertEqual(self.model.document, doc)

    def test_cut_snapshot_and_paste_other_track(self):
        snapshot = self.model.copy_clips([self.cid])
        self.model.delete([self.cid])
        self.model.paste_clips(snapshot, 2*poc.TICKS, self.base["id"], overwrite=True)
        doc = self.model.document
        self.assertEqual(doc["tracks"][0]["clips"], [])
        self.assertEqual([c["start"] for c in doc["tracks"][1]["clips"]], [0,2*poc.TICKS,4*poc.TICKS])
        self.assertEqual(doc["tracks"][1]["clips"][1]["effects"], self.top["clips"][0]["effects"])

    def test_copy_protects_original_and_rejects_collision(self):
        copied = self.model.copy_clips([self.cid])
        for pos, target, overwrite, protect in (
            (2*poc.TICKS, None, True, [self.cid]),
            (2*poc.TICKS, self.base["id"], False, []),
            (2*poc.TICKS, self.a1["id"], True, []),
            (11*poc.TICKS, None, True, [])):
            with self.assertRaises(ValueError):
                self.model.paste_clips(copied, pos, target, overwrite=overwrite, protect_ids=protect)
            self.assertEqual(self.model.document, self.doc)
            self.assertEqual(self.model.revision, 0)

    def test_paste_properties_only_and_reset(self):
        copied = self.model.copy_clips([self.cid])
        dest = self.base["clips"][0]["id"]
        self.model.paste_properties(copied, [dest])
        result = self.model.document["tracks"][1]["clips"][0]
        self.assertEqual(result, {**self.base["clips"][0], "effects": self.top["clips"][0]["effects"]})
        self.model.paste_properties(self.model.copy_clips([dest]), [self.cid])
        self.model.undo()  # last operation no-op, undo the property paste
        self.assertEqual(self.model.document, self.doc)

    def test_paste_locked_or_missing_track_is_atomic(self):
        copied = self.model.copy_clips([self.cid])
        self.model.toggle_track(self.top["id"], "locked")
        before = self.model.document
        for target in (None, "f"*32):
            with self.assertRaises(ValueError):
                self.model.paste_clips(copied, 4*poc.TICKS, target, overwrite=True)
            self.assertEqual(self.model.document, before)

    def test_copy_group_different_tracks_rejects_single_destination(self):
        copied = self.model.copy_clips([self.cid, self.a2["clips"][0]["id"]])
        with self.assertRaises(ValueError):
            self.model.paste_clips(copied, 4*poc.TICKS, self.base["id"], overwrite=True)
        self.assertEqual(self.model.document, self.doc)


    def test_paste_group_preserves_different_offsets(self):
        aid = self.a2["clips"][0]["id"]
        self.model.move([aid], poc.TICKS, magnet=False)
        copied = self.model.copy_clips([self.cid, aid])
        result = self.model.paste_clips(copied, 6*poc.TICKS)
        clips = {c["id"]: c for track in self.model.document["tracks"] for c in track["clips"]}
        self.assertEqual([clips[cid]["start"] for cid in result], [6*poc.TICKS, 7*poc.TICKS])


    def test_rotation_validation_and_clip_copies(self):
        fx = dict(scale=50, x=0, y=0, opacity=100, rotation=90)
        self.model.transform(self.cid, fx)
        before = self.model.document
        with self.assertRaises(ValueError):
            self.model.transform(self.cid, {**fx, "rotation": 45})
        self.assertEqual(self.model.document, before)
        new = self.model.duplicate_clips([self.cid])[0]
        self.assertEqual(next(c for c in self.model.document["tracks"][0]["clips"] if c["id"] == new)["effects"]["rotation"], 90)
        self.model.transform(new, dict(scale=60, x=10, y=0, opacity=100))
        self.assertEqual(next(c for c in self.model.document["tracks"][0]["clips"] if c["id"] == new)["effects"]["rotation"], 90)
        self.model.transform(new, poc.VISUAL_DEFAULTS)
        self.assertNotIn("effects", next(c for c in self.model.document["tracks"][0]["clips"] if c["id"] == new))


    def test_fades_validate_and_transform_preserves(self):
        self.model.set_fades(self.cid,poc.TICKS,poc.TICKS)
        self.model.transform(self.cid,dict(scale=50,x=0,y=0,opacity=100))
        fx = self.model.document["tracks"][0]["clips"][0]["effects"]
        self.assertEqual((fx["video_in"],fx["video_out"]),(poc.TICKS,poc.TICKS))
        before = self.model.document
        for a,b in ((poc.TICKS,2*poc.TICKS),(1,0),(-poc.FRAME,0)):
            with self.assertRaises(ValueError):
                self.model.set_fades(self.cid,a,b)
            self.assertEqual(self.model.document,before)

    def test_fades_split_preserves_outer_edges(self):
        self.model.set_fades(self.cid,poc.TICKS,poc.TICKS)
        before = self.model.document
        self.model.split(self.cid,3*poc.TICKS)
        left,right = self.model.document["tracks"][0]["clips"]
        self.assertEqual(left["effects"]["video_in"],poc.TICKS)
        self.assertNotIn("video_out",left["effects"])
        self.assertEqual(right["effects"]["video_out"],poc.TICKS)
        self.assertNotIn("video_in",right["effects"])
        self.model.undo()
        self.assertEqual(self.model.document,before)

    def test_audio_fade_trim_and_overwrite(self):
        aid = self.a1["clips"][0]["id"]
        self.model.set_fades(aid,2*poc.TICKS,2*poc.TICKS)
        self.model.trim(aid,"right",3*poc.TICKS,magnet=False)
        fx = self.model.document["tracks"][3]["clips"][0]["effects"]
        self.assertEqual(fx["audio_in"]+fx["audio_out"],3*poc.TICKS)
        self.model.undo()
        self.model.move([self.a2["clips"][0]["id"]],0,self.a1["id"],magnet=False,overwrite=True)
        left,_,right = self.model.document["tracks"][3]["clips"]
        self.assertEqual(left["effects"],{"audio_in":2*poc.TICKS})
        self.assertEqual(right["effects"],{"audio_out":2*poc.TICKS})

    def test_fades_copy_and_lock(self):
        self.model.set_fades(self.cid,poc.FRAME,2*poc.FRAME)
        cid = self.model.duplicate_clips([self.cid])[0]
        self.assertEqual(next(c for c in self.model.document["tracks"][0]["clips"] if c["id"]==cid)["effects"]["video_out"],2*poc.FRAME)
        self.model.toggle_track(self.top["id"],"locked")
        before = self.model.document
        with self.assertRaises(ValueError):
            self.model.set_fades(cid,0,0)
        self.assertEqual(self.model.document,before)


    def test_automation_opt_in_and_history(self):
        curve = {"interpolation":"linear","points":[{"offset":0,"value":0},{"offset":2*poc.TICKS,"value":100000}]}
        with self.assertRaises(ValueError):
            self.model.set_envelope(self.cid,"opacity",curve)
        model = poc.Timeline(self.doc,self.assets,automation_enabled=True)
        model.set_envelope(self.cid,"opacity",curve)
        snapshot = model.document
        self.assertEqual(snapshot["schema_version"],3)
        with self.assertRaises(ValueError):
            poc.Timeline(snapshot,self.assets)
        model.undo()
        self.assertEqual(model.document,self.doc)
        model.redo()
        self.assertEqual(model.document,snapshot)

    def test_automation_move_split_duplicate_and_trim(self):
        model = poc.Timeline(self.doc,self.assets,automation_enabled=True)
        curve = {"interpolation":"linear","points":[{"offset":0,"value":0},{"offset":2*poc.TICKS,"value":100000}]}
        model.set_envelope(self.cid,"opacity",curve)
        model.move([self.cid],poc.TICKS,magnet=False)
        new = model.duplicate_clips([self.cid])[0]
        self.assertEqual(model.document["tracks"][0]["clips"][1]["automation"]["opacity"],curve)
        model.delete([new])
        right = model.split(self.cid,4*poc.TICKS)
        left,right_clip = model.document["tracks"][0]["clips"]
        self.assertEqual(right_clip["id"],right)
        self.assertEqual(poc.ac.effective_value(left,"opacity",poc.TICKS),50)
        self.assertEqual(poc.ac.effective_value(right_clip,"opacity",0),50)
        model.trim(right,"left",4*poc.TICKS+poc.TICKS//2,magnet=False)
        self.assertEqual(poc.ac.effective_value(model.document["tracks"][0]["clips"][1],"opacity",0),75)

    def test_automation_overwrite_preserves_boundaries_and_schema(self):
        model = poc.Timeline(self.doc,self.assets,automation_enabled=True)
        bid=self.base["clips"][0]["id"]
        curve={"interpolation":"linear","points":[{"offset":0,"value":0},{"offset":6*poc.TICKS,"value":60000}]}
        model.set_envelope(bid,"opacity",curve)
        model.move([self.cid],0,self.base["id"],magnet=False,overwrite=True)
        left,_,right=model.document["tracks"][1]["clips"]
        self.assertEqual(poc.ac.effective_value(left,"opacity",2*poc.TICKS),20)
        self.assertEqual(poc.ac.effective_value(right,"opacity",0),40)
        model.transform(self.cid,dict(scale=50,x=0,y=0,opacity=100))
        self.assertEqual(model.document["schema_version"],3)

    def test_automation_lock_and_frame_alignment(self):
        model=poc.Timeline(self.doc,self.assets,automation_enabled=True)
        bad={"interpolation":"linear","points":[{"offset":1,"value":0}]}
        with self.assertRaises(ValueError):
            model.set_envelope(self.cid,"opacity",bad)
        model.toggle_track(self.top["id"],"locked")
        before=model.document
        with self.assertRaises(ValueError):
            model.set_envelope(self.cid,"opacity",{"interpolation":"linear","points":[{"offset":0,"value":0}]})
        self.assertEqual(model.document,before)


    def test_monitor_move_preserves_other_automation(self):
        model = poc.Timeline(self.doc,self.assets,automation_enabled=True)
        curve = {"interpolation":"linear","points":[{"offset":0,"value":25000},{"offset":2*poc.TICKS,"value":90000}]}
        model.set_envelope(self.cid,"opacity",curve)
        before = model.document
        revision = model.revision
        model.monitor_transform(self.cid,3*poc.TICKS,{"x":0,"y":10})
        clip = model.document["tracks"][0]["clips"][0]
        self.assertEqual(clip["automation"],{"opacity":curve})
        self.assertEqual(clip["effects"].get("x",0),0)
        self.assertEqual(clip["effects"]["y"],10)
        self.assertEqual(model.revision,revision+1)
        model.undo()
        self.assertEqual(model.document,before)

    def test_monitor_automated_axes_keyframe_and_resize_atomic(self):
        model = poc.Timeline(self.doc,self.assets,automation_enabled=True)
        curve = {"interpolation":"linear","points":[{"offset":0,"value":0},{"offset":2*poc.TICKS,"value":40000}]}
        model.set_envelope(self.cid,"x",curve)
        model.set_envelope(self.cid,"scale",{"interpolation":"linear","points":[{"offset":0,"value":35000},{"offset":2*poc.TICKS,"value":65000}]})
        before = model.document
        rev = model.revision
        model.monitor_transform(self.cid,3*poc.TICKS,{"x":10,"y":0})
        c = model.document["tracks"][0]["clips"][0]
        self.assertEqual(c["automation"]["x"]["points"][1],{"offset":poc.TICKS,"value":10000})
        self.assertEqual(c["automation"]["scale"],before["tracks"][0]["clips"][0]["automation"]["scale"])
        self.assertEqual(model.revision,rev+1)
        model.monitor_transform(self.cid,3*poc.TICKS,{"x":15})
        c = model.document["tracks"][0]["clips"][0]
        self.assertEqual(len(c["automation"]["x"]["points"]),3)
        self.assertEqual(c["automation"]["x"]["points"][1]["value"],15000)
        model.monitor_transform(self.cid,3*poc.TICKS,{"scale":80})
        self.assertEqual(poc.ac.effective_value(model.document["tracks"][0]["clips"][0],"scale",poc.TICKS),80)

    def test_monitor_bezier_and_rejected_edit(self):
        model = poc.Timeline(self.doc,self.assets,automation_enabled=True)
        curve = {"interpolation":"bezier","points":[
            {"offset":0,"value":0,"in_value":0,"out_value":10000,"out_time":2500000000},
            {"offset":2*poc.TICKS,"value":40000,"in_value":30000,"out_value":40000,"in_time":500000000}]}
        model.set_envelope(self.cid,"x",curve)
        model.monitor_transform(self.cid,3*poc.TICKS,{"x":10})
        pts = model.document["tracks"][0]["clips"][0]["automation"]["x"]["points"]
        self.assertEqual(pts[0],curve["points"][0])
        self.assertEqual(pts[2],curve["points"][1])
        self.assertEqual(pts[1]["in_time"],500000000)
        before = model.document
        rev = model.revision
        for changes in ({"x":12,"y":101},{"opacity":10}):
            with self.assertRaises(ValueError):
                model.monitor_transform(self.cid,3*poc.TICKS,changes)
            self.assertEqual(model.document,before)
            self.assertEqual(model.revision,rev)
        with self.assertRaises(ValueError):
            model.monitor_transform(self.cid,5*poc.TICKS,{"x":0})
        model.toggle_track(self.top["id"],"locked")
        with self.assertRaises(ValueError):
            model.monitor_transform(self.cid,3*poc.TICKS,{"x":0})
