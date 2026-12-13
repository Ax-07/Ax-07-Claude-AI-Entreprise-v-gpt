import unittest
from pathlib import Path
from array import array
import math
import shutil
import subprocess
import sys
import tempfile
import wave
from ai_studio.studio.models import TICKS,StudioError
from ai_studio.studio.render.automation_mux import assemble

@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"FFmpeg absent")
class AutomationMuxTest(unittest.TestCase):
    def test_real_mp4_sync_across_joins(self):
        with tempfile.TemporaryDirectory() as name:
            folder=Path(name)
            ffmpeg=shutil.which("ffmpeg")
            video=folder/"source.mp4"
            # Exact visual flashes at global frames 25, 50 and 75.
            subprocess.run([ffmpeg,"-nostdin","-v","error","-f","lavfi","-i","color=black:s=160x90:r=25:d=4",
                "-vf","drawbox=x=0:y=0:w=iw:h=ih:color=white:t=fill:enable='eq(n,25)+eq(n,50)+eq(n,75)'",
                "-c:v","libx264","-g","1","-threads","1","-pix_fmt","yuv420p",str(video)],check=True,timeout=30)
            audio=folder/"source.wav"
            pcm=array("h")
            for i in range(4*48000):
                audible=any(0<=i-p*48000<1920 for p in (1,2,3))
                value=round(12000*math.sin(2*math.pi*1000*i/48000)) if audible else 0
                pcm.extend((value,value))
            if sys.byteorder!="little":pcm.byteswap()
            with wave.open(str(audio),"wb") as w:
                w.setparams((2,2,48000,0,"NONE","not compressed"))
                w.writeframes(pcm.tobytes())
            layout={"width":160,"height":90,"fps_num":25,"fps_den":1,"total":100,"dynamic":True,
                "automation_preview":True,"clips":[{"kind":"video","id":"v","width":160,"height":90,
                "start":0,"source_in":0,"duration":100,"native_rotation":True,
                "automation":{"opacity":{"interpolation":"linear","points":[{"offset":0,"value":80000},{"offset":4*TICKS,"value":100000}]}}}]}
            clips=[{"kind":"audio","start":0,"source_in":0,"duration":4*TICKS,
                "automation":{"volume":{"interpolation":"linear","points":[{"offset":0,"value":50000},{"offset":4*TICKS,"value":100000}]}}}]
            output=folder/"out.mp4"
            report=assemble(layout,[video],clips,[audio],output,max_frames=25)
            self.assertEqual((report["frames"],report["samples"],report["blocks"]),(100,192000,4))
            raw=subprocess.check_output([ffmpeg,"-nostdin","-v","error","-i",str(output),"-an","-threads","1",
                "-pix_fmt","gray","-f","rawvideo","-"],timeout=30)
            size=160*90
            self.assertEqual(len(raw),100*size)
            bright=[i for i in range(100) if raw[i*size+size//2]>150]
            self.assertEqual(bright,[25,50,75])
            raw=subprocess.check_output([ffmpeg,"-nostdin","-v","error","-i",str(output),"-vn",
                "-c:a","pcm_f32le","-f","f32le","-"],timeout=30)
            a=array("f")
            a.frombytes(raw)
            if sys.byteorder!="little":a.byteswap()
            self.assertLessEqual(abs(len(a)//2-192000),1024)
            for frame in bright:
                sample=frame*1920
                # AAC may smear a few samples, but no frame-sized shift is allowed.
                peak=max(abs(x) for x in a[2*sample:2*(sample+1920)])
                before=max(abs(x) for x in a[2*(sample-1920):2*(sample-960)])
                after=max(abs(x) for x in a[2*(sample+2880):2*(sample+3840)])
                self.assertGreater(peak,.1)
                self.assertLess(max(before,after),.03)
            self.assertFalse(any(p.name.startswith("studio-av-candidate-") for p in folder.iterdir()))
            before=output.stat().st_size
            with self.assertRaises(StudioError):assemble(layout,[video],clips,[audio],output)
            self.assertEqual(output.stat().st_size,before)
