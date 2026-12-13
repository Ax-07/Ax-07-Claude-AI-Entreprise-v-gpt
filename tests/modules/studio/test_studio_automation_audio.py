import unittest
from array import array
from pathlib import Path
import math
import shutil
import subprocess
import sys
import tempfile
from ai_studio.studio.models import TICKS, StudioError
from ai_studio.studio.render.automation_audio import gain_chunks,write_controls,audio_filters,plan_audio,STEP,RATE

def clip():
    return {"kind":"audio","start":100*STEP,"source_in":31*STEP,"duration":8000*STEP,
            "effects":{"audio_in":100*STEP,"audio_out":100*STEP},
            "automation":{"volume":{"interpolation":"mixed","points":[
                {"offset":0,"value":20000,"in_value":20000,"out_value":20000,"segment":"hold"},
                {"offset":1000*STEP,"value":40000,"in_value":40000,"out_value":40000,"segment":"bezier"},
                {"offset":5000*STEP,"value":80000,"in_value":80000,"out_value":80000,"segment":"linear"}]},
                "gain_db":{"interpolation":"linear","points":[{"offset":0,"value":0},{"offset":8000*STEP,"value":6000}]}}}

def floats(raw):
    a=array("f")
    a.frombytes(raw)
    if sys.byteorder!="little":a.byteswap()
    return a

class AudioAutomationTest(unittest.TestCase):
    def test_exact_gain_and_partition(self):
        c=clip()
        raw=b"".join(gain_chunks(c))
        self.assertEqual(len(raw),8000*8)
        self.assertEqual(raw,b"".join(gain_chunks(c,start=0,count=3011,chunk=113))+b"".join(gain_chunks(c,start=3011,chunk=257)))
        a=floats(raw)
        for i in (0,50,999,1000,3000,5000,7999):
            volume=.2 if i<1000 else .4 if i==1000 else .6 if i==3000 else .8
            fade=min(1,i/100,(8000-i)/100)
            self.assertAlmostEqual(a[2*i],volume*10**((6*i/8000)/20)*fade,places=6)
            self.assertEqual(a[2*i],a[2*i+1])
    def test_limits_and_cleanup(self):
        c=clip()
        with self.assertRaises(StudioError):plan_audio([c],8000*STEP)
        with self.assertRaises(StudioError):list(gain_chunks({**c,"start":1}))
        with tempfile.TemporaryDirectory() as name:
            folder=Path(name)
            def stop():raise RuntimeError("cancel")
            with self.assertRaises(RuntimeError):write_controls([c],9000*STEP,folder,check=stop)
            self.assertEqual(list(folder.iterdir()),[])
    @unittest.skipUnless(shutil.which("ffmpeg"),"FFmpeg absent")
    def test_real_ffmpeg_sample_alignment_and_limiter(self):
        c=clip()
        total=9000*STEP
        with tempfile.TemporaryDirectory() as name:
            folder=Path(name)
            controls=write_controls([c],total,folder)
            src=folder/"source.f32"
            a=array("f")
            for i in range(9000):
                a.extend((.1 if i%2 else .2,-.15))
            if sys.byteorder!="little":a.byteswap()
            src.write_bytes(a.tobytes())
            args=[shutil.which("ffmpeg"),"-nostdin","-v","error","-filter_complex_threads","1"]
            for path in (src,controls[0]):
                args+=["-f","f32le","-ar",str(RATE),"-ac","2","-i",str(path)]
            def render(limit):
                return floats(subprocess.check_output(args+["-filter_complex",";".join(audio_filters([c],total,limit=limit)),
                    "-map","[aout]","-c:a","pcm_f32le","-f","f32le","-"],timeout=30))
            out=render(False)
            gain=floats(controls[0].read_bytes())
            self.assertEqual(len(out),18000)
            self.assertEqual(max(map(abs,out[:200])),0)
            for i in range(8000):
                self.assertAlmostEqual(out[2*(100+i)],(.1 if (31+i)%2 else .2)*gain[2*i],places=6)
                self.assertAlmostEqual(out[2*(100+i)+1],-.15*gain[2*i],places=6)
            self.assertEqual(max(map(abs,out[16200:])),0)
            self.assertEqual(len(render(True)),18000)
            # Loud overlapping source: limiter must cap amplitude, not alter duration.
            loud={**c,"effects":{"gain_db":12},"automation":{}}
            controls[0].unlink()
            write_controls([loud],total,folder)
            raw=array("f",[.9,-.9])*9000
            if sys.byteorder!="little":raw.byteswap()
            src.write_bytes(raw.tobytes())
            # Rebuild graph for loud clip; same timing and control path.
            limited=floats(subprocess.check_output(args+["-filter_complex",";".join(audio_filters([loud],total)),
                "-map","[aout]","-c:a","pcm_f32le","-f","f32le","-"],timeout=30))
            self.assertEqual(len(limited),18000)
            self.assertLessEqual(max(map(abs,limited)),.950001)
            self.assertGreater(max(map(abs,limited)),.9)
