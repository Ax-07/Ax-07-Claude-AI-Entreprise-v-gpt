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
