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
        self.assertEqual(longest_gap(layout),50)
        fresh={k:v for k,v in layout.items() if k not in ("dynamic","clips")}
        proxies["a"]["width"]=180
        self.assertFalse(prepare_layout(fresh,snapshot,proxies,None,10**20))
        self.assertNotIn("dynamic",fresh)
