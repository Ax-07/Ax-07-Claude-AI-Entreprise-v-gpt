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
