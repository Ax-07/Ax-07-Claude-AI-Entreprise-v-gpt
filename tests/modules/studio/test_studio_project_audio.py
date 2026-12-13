"""Mixage FFmpeg réel et calculs de synchronisation, sans Qt/MLT."""
from array import array
from copy import deepcopy
import math
from pathlib import Path
import shutil
import sys
import tempfile
import time
import unittest
import wave

from ai_studio.studio import project_audio as a
from ai_studio.studio.models import StudioError


LAYOUT={"total":100,"fps_num":25,"fps_den":1}
A="a"*32
B="b"*32


class AudioTest(unittest.TestCase):
    def test_fractional_clock(self):
        layout={"total":300,"fps_num":30000,"fps_den":1001}
        self.assertEqual(a.frame_sample(layout,1),1601)
        self.assertEqual(a.frame_sample(layout,5),8008)
        self.assertEqual(a.total_samples(layout),480480)
        self.assertEqual(a.audio_position(layout,5,0),5)
        self.assertEqual(a.audio_position(layout,5,1001000),35)
        self.assertEqual(a.audio_position(layout,5,100000000),299)

    def test_plan_mute_grid_and_effects(self):
        c={"asset_id":A,"start":5,"source_in":10,"duration":48000}
        t={"hidden":False,"muted":False,"clips":[c]}
        snapshot={"document":{"tracks":[t]}}
        proxies={A:{"kind":"audio"}}
        self.assertEqual(a.audio_plan(snapshot,proxies),[{"asset_id":A,"kind":"audio",
                         "start":1,"source_in":2,"duration":9600}])
        for key in ("hidden","muted"):
            t[key]=True
            self.assertEqual(a.audio_plan(snapshot,proxies),[])
            t[key]=False
        c["start"]=6
        with self.assertRaisesRegex(StudioError,"grille"):
            a.audio_plan(snapshot,proxies)
        c["start"]=5
        c["effects"]={"volume":50}
        with self.assertRaisesRegex(StudioError,"Effets"):
            a.audio_plan(snapshot,proxies)
        c.pop("effects")
        self.assertEqual(a.audio_plan(snapshot,{A:{"kind":"video","audio":False}}),[])
        self.assertEqual(a.audio_plan(snapshot,{A:{"kind":"video","audio":True}})[0]["kind"],"video")

    def test_real_mix_silence_offsets_and_overlap(self):
        self.assertTrue(shutil.which("ffmpeg"))
        with tempfile.TemporaryDirectory() as name:
            root=Path(name)
            sources=root/"sources"
            sources.mkdir()
            for aid,freq in ((A,440),(B,880)):
                samples=array("h",(int(4000*math.sin(2*math.pi*freq*i/a.RATE)) for i in range(96000)))
                stereo=array("h")
                for v in samples:
                    stereo.extend((v,v))
                if sys.byteorder!="little":
                    stereo.byteswap()
                with wave.open(str(sources/(aid+".wav")),"wb") as w:
                    w.setnchannels(2)
                    w.setsampwidth(2)
                    w.setframerate(a.RATE)
                    w.writeframes(stereo.tobytes())
            clips=[{"asset_id":A,"kind":"audio","start":24000,"source_in":12000,"duration":48000},
                   {"asset_id":B,"kind":"audio","start":48000,"source_in":24000,"duration":48000}]
            out=root/"out"
            out.mkdir()
            raw=a.mix({**LAYOUT,"audio":clips},sources,out,None,time.monotonic()+30)
            self.assertEqual(len(raw),4*48000*4)
            self.assertEqual(raw[:24000*4],bytes(24000*4))
            self.assertEqual(raw[96000*4:],bytes(len(raw)-96000*4))
            def amplitude(start,freq):
                vals=array("h",raw[start*4:(start+4800)*4])
                if sys.byteorder!="little":
                    vals.byteswap()
                return abs(sum(v*complex(math.cos(2*math.pi*freq*i/a.RATE),
                            math.sin(2*math.pi*freq*i/a.RATE)) for i,v in enumerate(vals[::2])))/4800
            self.assertGreater(amplitude(30000,440),1800)
            self.assertLess(amplitude(30000,880),5)
            self.assertGreater(amplitude(54000,440),1800)
            self.assertGreater(amplitude(54000,880),1800)
            self.assertLess(amplitude(78000,440),5)
            self.assertGreater(amplitude(78000,880),1800)
            bad=deepcopy(clips)
            bad[0]["source_in"]=80000
            out2=root/"out2"
            out2.mkdir()
            with self.assertRaisesRegex(StudioError,"trop courte"):
                a.mix({**LAYOUT,"audio":bad},sources,out2,None,time.monotonic()+30)
            self.assertIsNone(a.mix(LAYOUT,sources,out2,None,time.monotonic()+30))
            out3=root/"out3"
            out3.mkdir()
            with self.assertRaisesRegex(StudioError,"écrêté"):
                a.mix({**LAYOUT,"audio":[clips[0]]*10},sources,out3,None,time.monotonic()+30)

    def test_native_animated_mix(self):
        from ai_studio.studio.models import TICKS
        cid="c"*32
        c={"id":cid,"asset_id":A,"start":TICKS,"source_in":TICKS//2,"duration":2*TICKS,
           "effects":{"gain_db":0}}
        curves={cid:{"volume":{"interpolation":"linear","points":[{"offset":0,"value":0},
                    {"offset":2*TICKS,"value":100000}]}}}
        track={"hidden":False,"muted":False,"clips":[c]}
        snapshot={"document":{"tracks":[track]}}
        clips=a.audio_plan(snapshot,{A:{"kind":"audio"}},automation=curves)
        self.assertEqual(clips[0]["automation"],curves[cid])
        with tempfile.TemporaryDirectory() as name:
            root=Path(name)
            sources=root/"sources"
            sources.mkdir()
            out=root/"out"
            out.mkdir()
            pcm=array("h",[10000,-10000])*144000
            if sys.byteorder!="little":pcm.byteswap()
            with wave.open(str(sources/(A+".wav")),"wb") as w:
                w.setparams((2,2,48000,0,"NONE","not compressed"))
                w.writeframes(pcm.tobytes())
            raw=a.mix({**LAYOUT,"audio":clips},sources,out,None,time.monotonic()+60)
            self.assertEqual(len(raw),192000*4)
            self.assertEqual(raw[:48000*4],bytes(48000*4))
            self.assertEqual(raw[144000*4:],bytes(48000*4))
            vals=array("h")
            vals.frombytes(raw)
            if sys.byteorder!="little":vals.byteswap()
            for local in (24000,48000,72000):
                i=2*(48000+local)
                self.assertAlmostEqual(vals[i],10000*local/96000,delta=2)
                self.assertAlmostEqual(vals[i+1],-10000*local/96000,delta=2)
        track["muted"]=True
        self.assertEqual(a.audio_plan(snapshot,{A:{"kind":"audio"}},automation=curves),[])
