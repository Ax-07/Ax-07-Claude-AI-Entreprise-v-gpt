"""08A.2.3 : grille exacte, plan fermé et contrat des coupes MLT."""
from copy import deepcopy
from pathlib import Path
import unittest
from ai_studio.studio import project_mlt as pm
from ai_studio.studio.models import TICKS, StudioError, new_document


class PlanTest(unittest.TestCase):
    def setUp(self):
        doc=new_document("Montage")
        doc["settings"]["fps_num"]=25
        self.step=TICKS//25
        self.aid="a"*32
        doc["asset_ids"]=[self.aid]
        self.clip={"id":"b"*32,"asset_id":self.aid,"start":5*self.step,
                   "source_in":10*self.step,"duration":25*self.step}
        self.track={"id":"c"*32,"type":"video","name":"V1","locked":False,
                    "hidden":False,"muted":False,"clips":[self.clip]}
        doc["tracks"]=[self.track]
        self.snap={"schema":1,"id":"d"*32,"revision":1,"document":doc,
                   "assets":{self.aid:{"kind":"video","filename":"x.mp4","duration_ticks":20*TICKS}}}

    def test_exact_grid_and_horizon(self):
        self.clip["start"]=20*TICKS
        result=pm.plan(self.snap)
        self.assertEqual(result["total"],525)
        self.assertEqual(result["segments"],[{"asset_id":self.aid,"start":500,"source_in":10,"duration":25}])
        self.assertEqual((result["width"],result["height"]),(960,540))
        self.assertEqual(pm.samples(result),[0,262,499,500,524])
        self.snap["document"]["settings"].update(width=1080,height=1920)
        self.assertEqual(pm.profile(self.snap["document"]["settings"]),(288,512))
        self.snap["document"]["settings"].update(fps_num=30000,fps_den=1001)
        self.clip.update(start=8008,source_in=16016,duration=24024)
        self.assertEqual(pm.plan(self.snap)["total"],4)

    def test_reject_unsupported(self):
        self.clip["start"]+=1
        with self.assertRaises(StudioError):
            pm.plan(self.snap)
        self.clip["start"]-=1
        second=deepcopy(self.clip)
        second["id"]="e"*32
        self.track["clips"].append(second)
        with self.assertRaisesRegex(StudioError,"Superpositions"):
            pm.plan(self.snap)
        self.track["clips"].pop()
        self.snap["document"]["schema_version"]=2
        self.clip["effects"]={"scale":50}
        self.assertEqual(pm.plan(self.snap)["visual_layers"][0][0]["effects"],{"scale":50})
        self.clip.pop("effects")
        self.track["hidden"]=True
        with self.assertRaisesRegex(StudioError,"clips vidéo visibles"):
            pm.plan(self.snap)
        self.track["clips"].clear()
        self.assertIsNone(pm.plan(self.snap))

    def test_proxy_contract(self):
        layout=pm.plan(self.snap)
        proxy={"kind":"video","fps_num":25,"fps_den":1,"frames":100,"width":320,"height":180,
               "path":Path(self.aid+".mp4")}
        pm.validate_sources(layout,{self.aid:proxy})
        for change in ({"frames":34},{"height":0},{"fps_num":30},{"path":Path("other.mp4")}):
            with self.assertRaises(StudioError):
                pm.validate_sources(layout,{self.aid:{**proxy,**change}})

    def test_overlap_between_tracks_and_order(self):
        second=deepcopy(self.track)
        second["id"]="e"*32
        second["clips"][0]["id"]="f"*32
        second["clips"][0]["start"]=10*self.step
        self.snap["document"]["tracks"].append(second)
        layout=pm.plan(self.snap)
        self.assertEqual(len(layout["layers"]),2)
        self.assertEqual([layer[0]["start"] for layer in layout["layers"]],[5,10])
        self.assertEqual(pm.longest_gap(layout),5)
        self.assertEqual([(c["start"],c["source_in"],c["duration"]) for c in pm.visible_segments(layout)],[(5,10,5),(10,10,20),(30,30,5)])
        second["hidden"]=True
        self.assertNotIn("layers",pm.plan(self.snap))

    def test_different_ratio_uses_tractor(self):
        layout=pm.plan(self.snap)
        proxy={"kind":"video","fps_num":25,"fps_den":1,"frames":100,"width":180,"height":320,
               "path":Path(self.aid+".mp4")}
        pm.validate_sources(layout,{self.aid:proxy})
        self.assertEqual(layout["layers"],[layout["segments"]])

    def test_still_plan_and_proxy_contract(self):
        self.snap["assets"][self.aid].update(kind="image",filename="still.png",duration_ticks=0)
        self.clip["source_in"]=0
        layout=pm.plan(self.snap)
        self.assertEqual(layout["segments"][0]["kind"],"image")
        self.assertEqual(layout["segments"][0]["duration"],25)
        proxy={"kind":"image","path":Path(self.aid+".png"),"alpha":True,"width":200,"height":300}
        pm.validate_sources(layout,{self.aid:proxy})
        with self.assertRaises(StudioError):
            pm.validate_sources(layout,{self.aid:{**proxy,"alpha":False}})

    def test_graph_inclusive_cuts_and_blanks(self):
        class Profile:
            def __getattr__(self,key):
                return lambda *args:None
        class Factory:
            def init(self,_):
                return object()
        class Producer:
            def __init__(self,*args):
                self.args=args
            def is_valid(self):
                return True
            def get_length(self):
                return 100
            def set(self,*args):
                pass
        class Playlist:
            def __init__(self,p):
                self.calls=[]
                self.length=0
            def blank(self,n):
                raise AssertionError("Blanc MLT implicite interdit")
            def append(self,source,a,b):
                self.calls.append((Path(source.args[-1]).name,a,b))
                self.length+=b-a+1
                return 0
            def get_length(self):
                return self.length
        class MLT:
            pass
        MLT.Profile=Profile
        MLT.Factory=Factory
        MLT.Producer=Producer
        MLT.Playlist=Playlist
        layout=pm.plan(self.snap)
        layout["total"]=40
        self.assertEqual(pm.longest_gap(layout),10)
        with self.assertRaisesRegex(StudioError,"Source noire requise"):
            pm.Graph(MLT,layout,Path("."))
        graph=pm.Graph(MLT,layout,Path("."),Path("background-black.mp4"))
        self.assertEqual(graph.playlist.calls,[("background-black.mp4",0,4),
            (self.aid+".mp4",10,34),("background-black.mp4",0,9)])
        self.assertEqual(graph.playlist.get_length(),40)
        contiguous={**layout,"total":25,"segments":[{**layout["segments"][0],"start":0}]}
        self.assertEqual(pm.longest_gap(contiguous),0)
        self.assertEqual(pm.Graph(MLT,contiguous,Path(".")).playlist.calls,
                         [(self.aid+".mp4",10,34)])

    def test_longest_gap_and_black_preparation(self):
        from unittest.mock import patch
        layout=pm.plan(self.snap)
        layout["segments"].append({"asset_id":self.aid,"start":55,"source_in":5,"duration":25})
        layout["total"]=110
        self.assertEqual(pm.longest_gap(layout),30)
        with patch.object(pm.shutil,"which",return_value="ffmpeg"),patch.object(pm,"run") as run:
            target=pm.prepare_black(layout,Path("."),None,100)
            args=run.call_args.args[0]
            self.assertEqual(args[args.index("-frames:v")+1],"30")
            self.assertIn("color=c=black:s=960x540:r=25/1",args)
            self.assertEqual(target,Path("background-black.mp4"))
            self.assertEqual(run.call_args.kwargs["target"],target)
            self.assertEqual(run.call_args.kwargs["limit"],128*1024*1024)
        layout["segments"]=[{**layout["segments"][0],"start":0}]
        layout["total"]=25
        with patch.object(pm,"run",side_effect=AssertionError("conversion inutile")):
            self.assertIsNone(pm.prepare_black(layout,Path("."),None,100))

    def test_visual_filter_contract(self):
        from ai_studio.studio.project_visual import filters
        self.snap["document"]["schema_version"]=2
        self.clip["effects"]={"scale":50,"x":25,"rotation":90,"opacity":50}
        layout=pm.plan(self.snap)
        graph=filters(layout)
        self.assertIn("transpose=clock,scale=480:270",graph)
        self.assertIn("colorchannelmixer=aa=0.500000",graph)
        self.assertIn("trim=start_frame=10:end_frame=35",graph)
        self.assertIn("x=(W-w)/2+(240)",graph)
        layout["composed"]=True
        self.assertEqual(pm.longest_gap(layout),0)
