import unittest
from copy import deepcopy
from ai_studio.studio.models import TICKS,StudioError
from ai_studio.studio.render.automation_blocks import blocks
from ai_studio.studio.render.automation import video_tables,table_expression

def fixture():
    step=TICKS//25
    c={"id":"top","kind":"video","width":320,"height":180,"start":100,"duration":600,
       "source_in":17,"native_rotation":True,"effects":{"rotation":45,"video_in":20*step,"video_out":20*step},
       "automation":{"x":{"interpolation":"linear","points":[{"offset":0,"value":-20000},{"offset":599*step,"value":20000}]}}}
    return {"width":320,"height":180,"fps_num":25,"fps_den":1,"total":900,
            "dynamic":True,"automation_preview":True,"clips":[c]}

class BlocksTest(unittest.TestCase):
    def test_long_contiguous_blocks_and_source_offsets(self):
        layout=fixture()
        before=deepcopy(layout)
        b=list(blocks(layout))
        self.assertEqual(sum(v["count"] for v in b),900)
        self.assertEqual([v["start"] for v in b],[sum(v["count"] for v in b[:i]) for i in range(len(b))])
        seen=0
        for v in b:
            for src in v["inputs"]:
                self.assertEqual(src["source_in"],17+seen)
                self.assertLessEqual(src["count"],120)
                seen+=src["count"]
        self.assertEqual(seen,600)
        self.assertEqual(layout,before)
        for block in b:
            a=max(block["start"],100)
            z=min(block["start"]+block["count"],700)
            self.assertEqual(sum(v["count"] for v in block["inputs"]),max(0,z-a))
        # Explicit empty-block fixture, independently of partition choices.
        empty=list(blocks(layout,max_frames=50))
        self.assertEqual(empty[0]["inputs"],[])
        self.assertEqual(empty[-1]["inputs"],[])
    def test_exact_original_time_at_boundary(self):
        layout=fixture()
        layout["clips"][0]["effects"].pop("rotation")
        b=list(blocks(layout,max_frames=200))
        rows=video_tables(layout,layout["clips"][0])
        graph=";".join(b[1]["filters"])
        alpha=table_expression([v[4] for v in rows[100:300]],"N")
        self.assertIn("alpha(X,Y)*("+alpha+")/1000000",graph)
        x=table_expression([v[0] for v in rows[100:300]],"round(t*FPS)").replace("FPS","(25/1)")
        self.assertIn("overlay=x='"+x+"'",graph)
    def test_reject_long_or_invalid(self):
        layout=fixture()
        layout["total"]=15001
        with self.assertRaises(StudioError):list(blocks(layout))
        layout=fixture()
        layout["clips"][0]["automation"]["volume"]=layout["clips"][0]["automation"]["x"]
        with self.assertRaises(StudioError):list(blocks(layout))

    def test_rotation_canvas_independent_of_partition(self):
        import re
        layout=fixture()
        sizes=set()
        for limit in (47,100,360):
            for block in blocks(layout,max_frames=limit):
                graph=";".join(block["filters"])
                sizes.update(re.findall(r"pad=(\d+):(\d+):",graph))
        self.assertEqual(len(sizes),1)
        w,h=next(iter(sizes))
        self.assertEqual(w,h)
        self.assertEqual(int(w)%4,0)
