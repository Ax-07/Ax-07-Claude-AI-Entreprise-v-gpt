import unittest
from ai_studio.studio.project_dynamic import rect
from ai_studio.studio.models import TICKS

class DynamicGeometryTest(unittest.TestCase):
    def test_geometry_and_override(self):
        layout={"width":320,"height":180,"fps_num":25,"fps_den":1}
        clip={"width":320,"height":180,"start":10,"duration":20,"effects":{"scale":50,"opacity":50}}
        self.assertEqual(rect(layout,clip,15),"80 45 160 90 0.500000")
        self.assertEqual(rect(layout,clip,15,{"x":30}),"176 45 160 90 0.500000")
        self.assertEqual(rect(layout,clip,15),"80 45 160 90 0.500000")
        clip["effects"]["video_in"]=TICKS//5
        self.assertEqual(rect(layout,clip,10),"80 45 160 90 0.000000")
        self.assertEqual(rect(layout,clip,15),"80 45 160 90 0.500000")

    def test_prepared_rotation_geometry(self):
        layout={"width":320,"height":180,"fps_num":25,"fps_den":1}
        clip={"width":160,"height":90,"start":0,"duration":20,"prepared_rotation":90,"effects":{"rotation":90}}
        self.assertEqual(rect(layout,clip,0),"0 0 320 180 1.000000")
        from ai_studio.studio.models import StudioError
        with self.assertRaises(StudioError):
            rect(layout,clip,0,{"rotation":180})

    def test_select_dynamic_and_preserve_fallback(self):
        from pathlib import Path
        from ai_studio.studio.project_dynamic import prepare_layout
        from ai_studio.studio.project_mlt import longest_gap
        layout={"width":320,"height":180,"fps_num":25,"fps_den":1,"total":50,
                "segments":[{},{}],"visual_layers":[[],[]]}
        base={"id":"base","asset_id":"a","start":0,"source_in":0,"duration":2*TICKS}
        top={"id":"top","asset_id":"b","start":0,"source_in":0,"duration":TICKS,
             "effects":{"scale":50}}
        snapshot={"document":{"tracks":[{"hidden":False,"clips":[base]},{"hidden":False,"clips":[top]}]}}
        proxies={"a":{"kind":"video","path":Path("a.mp4"),"width":320,"height":180,
                      "frames":50,"fps_num":25,"fps_den":1},
                 "b":{"kind":"image","path":Path("b.png"),"width":240,"height":120}}
        self.assertTrue(prepare_layout(layout,snapshot,proxies,None,10**20))
        self.assertEqual([c["id"] for c in layout["clips"]],["base","top"])
        self.assertEqual(layout["clips"][1]["duration"],25)
        self.assertTrue(all(c["native_rotation"] for c in layout["clips"]))
        top["effects"]["rotation"]=90
        self.assertTrue(prepare_layout(layout,snapshot,proxies,None,10**20))
        self.assertEqual(layout["clips"][1]["file"],"b.png")
        self.assertEqual(layout["clips"][1]["width"],240)
        self.assertEqual(longest_gap(layout),50)
        fresh={k:v for k,v in layout.items() if k not in ("dynamic","clips")}
        proxies["a"]["width"]=180
        self.assertFalse(prepare_layout(fresh,snapshot,proxies,None,10**20))
        self.assertNotIn("dynamic",fresh)

    def test_revision_delta_only_affine_properties(self):
        from copy import deepcopy
        from ai_studio.studio.project_dynamic import revision_delta
        clip={"id":"c","asset_id":"a","start":0,"source_in":0,"duration":TICKS}
        before={"id":"p","revision":1,"assets":{"a":{"kind":"image"}},"document":{
            "archived":False,"tracks":[{"hidden":False,"clips":[clip]}]}}
        layout={"dynamic":True,"width":320,"height":180,"clips":[{"id":"c","kind":"image","width":120,"height":120}]}
        after=deepcopy(before)
        after["revision"]=2
        c=after["document"]["tracks"][0]["clips"][0]
        c["effects"]={"x":20}
        self.assertEqual(revision_delta(before,after,layout),{"c":{"x":20,"y":0,"scale":100,"opacity":100}})
        self.assertEqual(revision_delta(after,before,layout),{"c":{"x":0,"y":0,"scale":100,"opacity":100}})
        c["effects"]["rotation"]=90
        self.assertIsNone(revision_delta(before,after,layout))
        layout["clips"][0]["native_rotation"]=True
        self.assertEqual(revision_delta(before,after,layout),{"c":{"x":20,"y":0,"scale":100,"opacity":100,"rotation":90}})
        self.assertEqual(revision_delta(after,before,layout),{"c":{"x":0,"y":0,"scale":100,"opacity":100,"rotation":0}})
        c["effects"].pop("rotation")
        c["start"]=1
        self.assertIsNone(revision_delta(before,after,layout))

    def test_update_is_atomic(self):
        from ai_studio.studio.project_dynamic import DynamicGraph
        from ai_studio.studio.models import StudioError
        graph=DynamicGraph.__new__(DynamicGraph)
        a={"effects":{"rotation":90}}
        b={"effects":{}}
        graph.transforms={"a":(None,a),"b":(None,b)}
        valid={"x":10,"y":0,"scale":100,"opacity":100}
        with self.assertRaises(StudioError):
            graph.apply_updates({"a":valid,"b":{**valid,"scale":0}})
        self.assertEqual(a["effects"],{"rotation":90})
        graph.apply_updates({"a":valid})
        self.assertEqual(a["effects"],{"rotation":90,"x":10})

    def test_native_rotation_is_opt_in(self):
        layout={"width":320,"height":180,"fps_num":25,"fps_den":1}
        clip={"width":160,"height":90,"start":0,"duration":20,"native_rotation":True,"effects":{"scale":50}}
        self.assertEqual(rect(layout,clip,0),"80 45 160 90 1.000000")
        rotated=rect(layout,clip,0,{"rotation":90})
        x,y,w,h,alpha=rotated.split()
        self.assertEqual(int(w),160)
        self.assertEqual(int(h),90)
        for angle in (1,45,90,135,180,270,359):
            self.assertEqual(rect(layout,clip,0,{"rotation":angle}),rect(layout,clip,0))
        self.assertEqual(clip["effects"],{"scale":50})

    def test_native_rotation_updates_atomic(self):
        from ai_studio.studio.project_dynamic import DynamicGraph
        from ai_studio.studio.models import StudioError
        graph=DynamicGraph.__new__(DynamicGraph)
        clip={"native_rotation":True,"effects":{"scale":60}}
        graph.transforms={"c":(None,clip)}
        values={"x":0,"y":0,"scale":60,"opacity":100,"rotation":45}
        graph.apply_updates({"c":values})
        self.assertEqual(clip["effects"],{"scale":60,"rotation":45})
        for bad in (-1,360,True):
            with self.assertRaises(StudioError):
                graph.apply_updates({"c":{**values,"rotation":bad}})
        self.assertEqual(clip["effects"],{"scale":60,"rotation":45})
        graph.apply_updates({"c":{**values,"rotation":0}})
        self.assertEqual(clip["effects"],{"scale":60})

    def test_candidate_animation_frame_geometry(self):
        from ai_studio.studio.project_dynamic import frame_effects, validate_animation_layout
        from ai_studio.studio.models import StudioError
        step=TICKS//25
        def curve(a,b):
            return {"interpolation":"linear","points":[{"offset":0,"value":a},{"offset":10*step,"value":b}]}
        clip={"kind":"image","width":320,"height":180,"start":10,"duration":20,
              "native_rotation":True,"effects":{"x":90,"rotation":45},
              "automation":{"x":curve(-20000,20000),"scale":curve(40000,80000),
                            "opacity":curve(25000,75000)}}
        layout={"width":320,"height":180,"fps_num":25,"fps_den":1,"dynamic":True,
                "automation_preview":True,"clips":[clip]}
        validate_animation_layout(layout)
        self.assertEqual(rect(layout,clip,15),"64 36 192 108 0.500000")
        self.assertEqual(frame_effects(layout,clip,15)["rotation"],45)
        self.assertEqual(rect(layout,clip,15,{"x":10}),"96 36 192 108 0.500000")
        self.assertEqual(rect(layout,clip,15),"64 36 192 108 0.500000")
        self.assertEqual(clip["effects"]["x"],90)
        self.assertEqual(rect(layout,clip,10),"32 54 128 72 0.250000")
        layout.pop("automation_preview")
        with self.assertRaises(StudioError):
            validate_animation_layout(layout)

    def test_candidate_animation_fractional_and_invalid(self):
        from ai_studio.studio.project_dynamic import frame_effects, validate_animation_layout
        from ai_studio.studio.models import StudioError
        clip={"kind":"video","start":0,"duration":10,"automation":{"x":{"interpolation":"linear",
              "points":[{"offset":0,"value":0},{"offset":28800,"value":1000}]}}}
        layout={"fps_num":25,"fps_den":1,"dynamic":True,"automation_preview":True,"clips":[clip]}
        validate_animation_layout(layout)
        self.assertAlmostEqual(float(frame_effects(layout,clip,1)["x"]),1/3)
        clip["automation"]["volume"]=clip["automation"]["x"]
        with self.assertRaises(StudioError):
            validate_animation_layout(layout)
