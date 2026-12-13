"""Candidate dynamic FFmpeg compiler, without production jobs."""
import unittest
from copy import deepcopy
from ai_studio.studio.models import StudioError,TICKS
from ai_studio.studio.render.automation import table_expression,video_tables,visual_filters


def fixture():
    step=TICKS//25
    def curve(a,b):
        return {"interpolation":"linear","points":[{"offset":0,"value":a},{"offset":10*step,"value":b}]}
    clip={"id":"top","kind":"video","width":320,"height":180,"start":10,"duration":20,
          "source_in":5,"native_rotation":True,"automation":{
          "x":curve(-20000,20000),"scale":curve(40000,60000),"opacity":curve(25000,75000)}}
    return {"width":320,"height":180,"fps_num":25,"fps_den":1,"total":50,
            "dynamic":True,"automation_preview":True,"clips":[clip]}


class DynamicAutomationExportTest(unittest.TestCase):
    def test_numeric_tables(self):
        self.assertEqual(table_expression([2,4],"n"),"if(lt(n,1),2,4)")
        self.assertEqual(table_expression([7]*360,"N"),"7")
        for values,var in (([],"n"),([True],"n"),([1]*361,"n"),([1],"t;evil")):
            with self.assertRaises(StudioError):
                table_expression(values,var)

    def test_geometry_and_alpha(self):
        layout=fixture()
        rows=video_tables(layout,layout["clips"][0])
        self.assertEqual(len(rows),20)
        self.assertEqual(rows[0],(32,54,128,72,250000))
        self.assertEqual(rows[5],(80,45,160,90,500000))
        self.assertEqual(rows[10],(128,36,192,108,750000))
        self.assertEqual(rows[-1],rows[10])

    def test_graph_gate_and_immutability(self):
        layout=fixture()
        before=deepcopy(layout)
        graph=";".join(visual_filters(layout))
        self.assertEqual(layout,before)
        self.assertIn("trim=start_frame=5:end_frame=25",graph)
        self.assertIn("alpha(X,Y)*",graph)
        self.assertIn("eval=frame",graph)
        self.assertIn("round(t*(25/1))",graph)
        self.assertTrue(graph.endswith("[vout]"))
        for change in ({"automation_preview":False},{"total":361},{"fps_den":0}):
            with self.assertRaises(StudioError):
                visual_filters({**layout,**change})
        for effects in ({"rotation":360},{"scale":0}):
            bad=deepcopy(layout)
            bad["clips"][0]["effects"]=effects
            with self.assertRaises(StudioError):
                visual_filters(bad)
        bad=deepcopy(layout)
        bad["clips"][0]["automation"]["volume"]=bad["clips"][0]["automation"]["x"]
        with self.assertRaises(StudioError):
            visual_filters(bad)

    def test_rotated_graph_bounded_and_centered(self):
        layout=fixture()
        clip=layout["clips"][0]
        clip["effects"]={"rotation":45}
        before=deepcopy(layout)
        graph=";".join(visual_filters(layout))
        self.assertEqual(layout,before)
        self.assertIn("split=20",graph)
        self.assertIn("rotate=45*PI/180:ow=iw:oh=ih:c=black@0",graph)
        self.assertIn("concat=n=20:v=1:a=0",graph)
        self.assertIn("color=black@0",graph)
        clip["native_rotation"]=False
        with self.assertRaises(StudioError):
            visual_filters(layout)
        clip["native_rotation"]=True
        clip["duration"]=121
        layout["total"]=150
        with self.assertRaises(StudioError):
            visual_filters(layout)
