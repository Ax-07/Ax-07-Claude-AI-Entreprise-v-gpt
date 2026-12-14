import io
import shutil
import subprocess
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from ai_studio.studio import media
from ai_studio.studio.models import TICKS
from ai_studio.studio.repository import Store
from ai_studio.studio.automation_persistence import save
from ai_studio.studio.render.planner import snapshot
from ai_studio.studio.render.ffmpeg import command,validate_output

class VisualExportTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg absent")
    def test_original_image_animated_mp4(self):
        with tempfile.TemporaryDirectory() as name:
            folder=Path(name)
            cfg=SimpleNamespace(data_dir=folder)
            src=folder/"source.png"
            subprocess.run([shutil.which("ffmpeg"),"-v","error","-f","lavfi","-i","color=white:s=160x90",
                            "-frames:v","1","-threads","1",str(src)],check=True,timeout=30)
            store=Store(cfg)
            raw=src.read_bytes()
            with patch.object(media,"probe",return_value=("image",0,160,90,"png")):
                asset=media.import_stream(cfg,store,io.BytesIO(raw),"source.png",len(raw))
            project=store.create("Visual export")
            pid=project["id"]
            doc=deepcopy(project["document"])
            doc["asset_ids"]=[asset["id"]]
            cid="b"*32
            doc["tracks"]=[{"id":"a"*32,"type":"overlay","name":"V1","locked":False,"muted":False,"hidden":False,
                "clips":[{"id":cid,"asset_id":asset["id"],"start":0,"source_in":0,"duration":2*TICKS}]}]
            store.change(pid,1,"save",doc)
            draft=deepcopy(doc)
            draft["schema_version"]=3
            draft["tracks"][0]["clips"][0]["automation"]={"opacity":{"interpolation":"hold","points":[
                {"offset":0,"value":0},{"offset":TICKS,"value":100000}]}}
            saved=save(store,pid,2,cid,0,draft,history=True)
            plan=snapshot(store,pid,saved["revision"],"draft")
            output=folder/"out.mp4"
            with patch("ai_studio.studio.render.ffmpeg.tool",side_effect=lambda cfg,n:shutil.which(n)):
                args=command(cfg,plan,{asset["id"]:src},[False],output)
                subprocess.run(args,check=True,stdout=subprocess.DEVNULL,timeout=90)
                validate_output(cfg,plan,output)
            def center(t):
                return subprocess.check_output([shutil.which("ffmpeg"),"-v","error","-ss",str(t),"-i",str(output),
                    "-frames:v","1","-vf","scale=2:2,format=gray","-f","rawvideo","-"],timeout=30)
            self.assertLess(max(center(.25)),15)
            self.assertGreater(min(center(1.5)),220)


    def test_numeric_block_boundaries(self):
        from ai_studio.studio.render.visual_automation import frame_expression
        self.assertEqual(frame_expression([7]*360+[9]*360+[11],"N"),
                         "if(lt(N,360),7,if(lt(N,720),9,11))")
        self.assertEqual(frame_expression([0]*360+[1,2],"n"),
                         "if(lt(n,360),0,if(lt(n,361),1,2))")

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg absent")
    def test_long_original_image_across_numeric_blocks(self):
        from ai_studio.studio.render.visual_automation import validate_plan
        with tempfile.TemporaryDirectory() as name:
            folder=Path(name)
            src=folder/"source.png"
            subprocess.run([shutil.which("ffmpeg"),"-v","error","-f","lavfi","-i","color=white:s=32x32",
                            "-frames:v","1","-threads","1",str(src)],check=True,timeout=30)
            duration=25*TICKS
            step=TICKS//30
            c={"id":"b"*32,"asset_id":"a"*32,"kind":"image","suffix":".png","width":32,"height":32,
               "start":0,"source_in":0,"duration":duration,"muted":True,
               "automation":{"opacity":{"interpolation":"hold","points":[
                   {"offset":0,"value":0},{"offset":359*step,"value":100000},
                   {"offset":361*step,"value":0},{"offset":720*step,"value":100000}]}}}
            plan={"duration_ticks":duration,"settings":{"width":32,"height":32,"fps_num":30,"fps_den":1,
                   "preset":"veryfast","crf":18,"audio_bitrate":"128k"},"clips":[c]}
            validate_plan(plan)
            output=folder/"out.mp4"
            graph=folder/"graph.ffgraph"
            with patch("ai_studio.studio.render.ffmpeg.tool",side_effect=lambda cfg,n:shutil.which(n)):
                args=command(None,plan,{c["asset_id"]:src},[False],output,graph_path=graph)
                subprocess.run(args,check=True,stdout=subprocess.DEVNULL,timeout=90)
                validate_output(None,plan,output)
            raw=subprocess.check_output([shutil.which("ffmpeg"),"-v","error","-i",str(output),
                "-map","0:v:0","-vf","scale=2:2,format=gray","-f","rawvideo","-"],timeout=30)
            self.assertEqual(len(raw),750*4)
            for i in (0,358,361,719):
                self.assertLess(max(raw[i*4:i*4+4]),15)
            for i in (359,360,720,749):
                self.assertGreater(min(raw[i*4:i*4+4]),220)


    def test_graph_file_option_compatibility(self):
        from ai_studio.studio.render.ffmpeg import graph_file_option
        from ai_studio.studio.models import StudioError
        for version,option in ((b"ffmpeg version 6.1.2","-filter_complex_script"),
                               (b"ffmpeg version 7.1","-/filter_complex"),
                               (b"ffmpeg version n8.0.1","-/filter_complex")):
            with patch("ai_studio.studio.render.ffmpeg.subprocess.run",return_value=SimpleNamespace(stdout=version)) as run:
                self.assertEqual(graph_file_option("ffmpeg-test"),option)
                self.assertEqual(run.call_args.args[0],["ffmpeg-test","-version"])
        with patch("ai_studio.studio.render.ffmpeg.subprocess.run",return_value=SimpleNamespace(stdout=b"unknown")):
            with self.assertRaises(StudioError):
                graph_file_option("ffmpeg-test")


    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg absent")
    def test_rotated_original_image_scale_and_opacity(self):
        from ai_studio.studio.render.visual_automation import validate_plan
        with tempfile.TemporaryDirectory() as name:
            folder=Path(name)
            src=folder/"source.png"
            # White horizontal 32x16 rectangle; after 90 degrees it is vertical.
            subprocess.run([shutil.which("ffmpeg"),"-v","error","-f","lavfi","-i","color=white:s=32x16",
                            "-frames:v","1","-threads","1",str(src)],check=True,timeout=30)
            duration=TICKS
            c={"id":"b"*32,"asset_id":"a"*32,"kind":"image","suffix":".png","width":32,"height":16,
               "start":TICKS,"source_in":0,"duration":duration,"muted":True,
               "effects":{"rotation":90},
               "automation":{"opacity":{"interpolation":"hold","points":[
                   {"offset":0,"value":0},{"offset":TICKS//2,"value":100000}]},
                   "scale":{"interpolation":"hold","points":[
                   {"offset":0,"value":50000},{"offset":TICKS*3//4,"value":100000}]}}}
            plan={"duration_ticks":2*TICKS,"settings":{"width":64,"height":64,"fps_num":24,"fps_den":1,
                   "preset":"veryfast","crf":18,"audio_bitrate":"128k"},"clips":[c]}
            validate_plan(plan)
            output=folder/"out.mp4"
            with patch("ai_studio.studio.render.ffmpeg.tool",side_effect=lambda cfg,n:shutil.which(n)):
                args=command(None,plan,{c["asset_id"]:src},[False],output,graph_path=folder/"graph.ffgraph")
                subprocess.run(args,check=True,stdout=subprocess.DEVNULL,timeout=90)
                validate_output(None,plan,output)
            raw=subprocess.check_output([shutil.which("ffmpeg"),"-v","error","-i",str(output),
                "-map","0:v:0","-vf","format=gray","-f","rawvideo","-"],timeout=30)
            self.assertEqual(len(raw),48*64*64)
            def pixel(frame,x,y):
                return raw[frame*4096+y*64+x]
            self.assertLess(pixel(30,32,32),15)
            self.assertGreater(pixel(40,32,32),220)
            self.assertLess(pixel(40,32,8),15)
            self.assertGreater(pixel(46,32,8),220)
            self.assertLess(pixel(46,8,32),15)
