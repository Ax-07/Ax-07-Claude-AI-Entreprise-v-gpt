import io
import shutil
import subprocess
import tempfile
import unittest
import wave
from array import array
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from ai_studio.studio import media
from ai_studio.studio.models import TICKS
from ai_studio.studio.repository import Store
from ai_studio.studio.automation_persistence import save
from ai_studio.studio.render.planner import snapshot
from ai_studio.studio.render.audio import automated_entries
from ai_studio.studio.render.automation_audio import write_controls
from ai_studio.studio.render.ffmpeg import command,validate_output

class ExportAudioAutomationTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg absent")
    def test_original_source_audio_automation_mp4(self):
        with tempfile.TemporaryDirectory() as name:
            folder=Path(name)
            cfg=SimpleNamespace(data_dir=folder)
            store=Store(cfg)
            src=folder/"source.wav"
            with wave.open(str(src),"wb") as wav:
                wav.setparams((2,2,48000,0,"NONE","not compressed"))
                wav.writeframes((array("h",[6000,-6000])*48000*3).tobytes())
            raw=src.read_bytes()
            with patch.object(media,"probe",return_value=("audio",3*TICKS,None,None,"pcm_s16le")):
                asset=media.import_stream(cfg,store,io.BytesIO(raw),"source.wav",len(raw))
            project=store.create("Audio export")
            pid=project["id"]
            doc=deepcopy(project["document"])
            doc["asset_ids"]=[asset["id"]]
            cid="b"*32
            doc["tracks"]=[{"id":"a"*32,"type":"audio","name":"A1","locked":False,"muted":False,"hidden":False,
                "clips":[{"id":cid,"asset_id":asset["id"],"start":0,"source_in":TICKS//2,"duration":2*TICKS}]}]
            store.change(pid,1,"save",doc)
            draft=deepcopy(doc)
            draft["schema_version"]=3
            draft["tracks"][0]["clips"][0]["automation"]={"volume":{"interpolation":"hold","points":[
                {"offset":0,"value":0},{"offset":TICKS,"value":100000}]}}
            saved=save(store,pid,2,cid,0,draft,history=True)
            plan=snapshot(store,pid,saved["revision"],"draft")
            entries=automated_entries(plan)
            self.assertEqual(len(entries),1)
            controls=write_controls([c for _,c in entries],plan["duration_ticks"],folder)
            output=folder/"out.mp4"
            with patch("ai_studio.studio.render.ffmpeg.tool",side_effect=lambda cfg,n:shutil.which(n)):
                args=command(cfg,plan,{asset["id"]:src},[True],output,controls={entries[0][0]:controls[0]})
                subprocess.run(args,check=True,stdout=subprocess.DEVNULL,timeout=90)
                validate_output(cfg,plan,output)
            pcm=array("h")
            pcm.frombytes(subprocess.check_output([shutil.which("ffmpeg"),"-v","error","-i",str(output),
                "-map","0:a:0","-f","s16le","-"],timeout=30))
            self.assertLess(max(map(abs,pcm[4800:24000])),100)
            self.assertGreater(sum(map(abs,pcm[120000:144000]))/24000,3000)
