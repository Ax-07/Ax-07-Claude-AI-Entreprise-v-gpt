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
