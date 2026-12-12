"""Proxies locaux : fixtures FFmpeg réelles, aucun serveur ni profil."""
from contextlib import contextmanager
from copy import deepcopy
from fractions import Fraction
from pathlib import Path
import shutil
import subprocess
import tempfile
from threading import Event
import unittest
from unittest.mock import patch

from ai_studio.studio import project_proxies as pp
from ai_studio.studio.models import TICKS, StudioError, new_document


class ProjectProxyTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder=Path(self.temp.name)
        self.doc=new_document("Qualification")
        self.doc["settings"]["fps_num"]=25
        self.snapshot={"schema":1,"id":"f"*32,"revision":3,"document":self.doc,"assets":{}}

    def add(self,kind,duration,extension,needed=None):
        aid=f"{len(self.snapshot['assets'])+1:032x}"
        self.snapshot["assets"][aid]={"kind":kind,"filename":"source"+extension,"duration_ticks":duration}
        self.doc["asset_ids"].append(aid)
        self.doc["tracks"].append({"id":f"{100+len(self.doc['tracks']):032x}","type":kind,
            "name":kind,"locked":False,"hidden":False,"muted":False,"clips":[{
                "id":f"{200+len(self.doc['tracks']):032x}","asset_id":aid,"start":0,"source_in":0,
                "duration":needed if needed is not None else duration or TICKS}]})
        return aid

    def ffmpeg(self,*args):
        subprocess.run(["ffmpeg","-v","error","-nostdin","-y","-filter_threads","1",*args],
                       stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,check=True,timeout=30)

    @contextmanager
    def sources(self,session,snapshot,*,cancel=None):
        yield self.files

    def test_plan_limits_and_fractional_cadence(self):
        self.add("audio",121*TICKS,".wav",TICKS)
        with self.assertRaisesRegex(StudioError,"120 s"):
            pp.plan(self.snapshot)
        self.snapshot["assets"][self.doc["asset_ids"][0]]["duration_ticks"]=120*TICKS
        self.add("audio",120*TICKS,".wav")
        self.add("audio",61*TICKS,".wav")
        with self.assertRaisesRegex(StudioError,"300 s"):
            pp.plan(self.snapshot)
        self.snapshot["assets"][self.doc["asset_ids"][-1]]["duration_ticks"]=60*TICKS
        self.doc["tracks"][-1]["clips"][0]["duration"]=60*TICKS
        self.doc["settings"].update(fps_num=30000,fps_den=1001)
        self.assertEqual(pp.plan(self.snapshot)[0],Fraction(30000,1001))

    def test_empty_and_cancel(self):
        with patch.object(pp,"manifest",return_value={"media":{}}),patch.object(pp.shutil,"which",side_effect=AssertionError):
            self.assertEqual(pp.verify_proxies(None,self.snapshot)["count"],0)
        cancel=Event()
        cancel.set()
        with self.assertRaisesRegex(ValueError,"annulée"):
            pp.run(["not-executed"],cancel,10**20)

    def test_real_video_audio_image(self):
        self.assertTrue(shutil.which("ffmpeg") and shutil.which("ffprobe"))
        vid=self.add("video",2*TICKS,".mp4")
        aud=self.add("audio",2*TICKS,".wav")
        img=self.add("image",0,".png")
        self.files={vid:self.folder/"source.mp4",aud:self.folder/"source.wav",img:self.folder/"source.png"}
        self.ffmpeg("-f","lavfi","-i","testsrc2=size=160x90:rate=30:duration=2",
                    "-f","lavfi","-i","sine=frequency=440:sample_rate=44100:duration=2",
                    "-c:v","libx264","-threads","1","-c:a","aac",str(self.files[vid]))
        self.ffmpeg("-f","lavfi","-i","sine=frequency=880:sample_rate=44100:duration=2",str(self.files[aud]))
        self.ffmpeg("-f","lavfi","-i","color=c=red@0.5:s=80x120,format=rgba",
                    "-frames:v","1","-c:v","png","-threads","1",str(self.files[img]))
        original={k:p.read_bytes() for k,p in self.files.items()}
        with patch.object(pp,"manifest",return_value={"media":{}}),patch.object(pp,"prepared_media",self.sources):
            with pp.prepared_proxies(None,self.snapshot) as result:
                self.assertEqual(set(result),{vid,aud,img})
                self.assertEqual(result[vid]["frames"],50)
                self.assertTrue(result[vid]["audio"])
                self.assertEqual(result[aud]["samples"],96000)
                self.assertTrue(result[img]["alpha"])
                self.assertLess(result[img]["width"],result[img]["height"])
                folder=result[vid]["path"].parent
            self.assertFalse(folder.exists())
            # Changement de manifeste : pas de remise des proxies au consommateur.
            with patch.object(pp,"manifest",side_effect=[{"revision":3},{"revision":4}]):
                with self.assertRaisesRegex(StudioError,"Projet modifié"):
                    pp.verify_proxies(None,self.snapshot)
        self.assertEqual({k:p.read_bytes() for k,p in self.files.items()},original)

    def test_fractional_video_and_coverage(self):
        self.doc["settings"].update(fps_num=30000,fps_den=1001)
        aid=self.add("video",2*TICKS,".mp4",TICKS)
        source=self.folder/"source.mp4"
        self.ffmpeg("-f","lavfi","-i","testsrc2=size=160x90:rate=30:duration=2",
                    "-an","-c:v","libx264","-threads","1",str(source))
        self.files={aid:source}
        with patch.object(pp,"manifest",return_value={"media":{}}),patch.object(pp,"prepared_media",self.sources):
            with pp.prepared_proxies(None,self.snapshot) as result:
                self.assertEqual(result[aid]["fps_den"],1001)
                self.assertEqual(result[aid]["fps_num"],30000)
                self.assertFalse(result[aid]["audio"])
            bad=deepcopy(self.snapshot)
            bad["assets"][aid]["duration_ticks"]=3*TICKS
            bad["document"]["tracks"][0]["clips"][0]["duration"]=3*TICKS
            with self.assertRaises(StudioError):
                pp.verify_proxies(None,bad)

    def test_cache_reuses_validated_proxy_across_revisions(self):
        import hashlib
        from ai_studio.studio.proxy_cache import ProxyCache
        aid=self.add("video",2*TICKS,".mp4")
        source=self.folder/"source.mp4"
        self.ffmpeg("-f","lavfi","-i","testsrc2=size=160x90:rate=25:duration=2",
                    "-an","-c:v","libx264","-threads","1",str(source))
        self.files={aid:source}
        cache=ProxyCache()
        self.addCleanup(cache.close)
        row={"sha256":hashlib.sha256(source.read_bytes()).hexdigest(),"size":source.stat().st_size,"suffix":".mp4"}
        first={"media":{aid:row},"revision":3}
        with patch.object(pp,"manifest",return_value=first),patch.object(pp,"prepared_media",self.sources):
            with pp.prepared_proxies(None,self.snapshot,cache=cache) as result:
                self.assertEqual(result[aid]["frames"],50)
                original=result[aid]["path"].read_bytes()
                result[aid]["path"].write_bytes(b"modified session copy")
            self.snapshot["revision"]=4
            first["revision"]=4
            with patch.object(pp,"command",side_effect=AssertionError("conversion répétée")):
                with pp.prepared_proxies(None,self.snapshot,cache=cache) as result:
                    self.assertEqual(result[aid]["path"].read_bytes(),original)
            self.doc["settings"]["fps_num"]=30
            with pp.prepared_proxies(None,self.snapshot,cache=cache) as result:
                self.assertEqual(result[aid]["frames"],60)
            self.assertEqual(len(cache.entries),2)

    def test_cache_integrity_and_quota(self):
        from ai_studio.studio.proxy_cache import ProxyCache
        cache=ProxyCache(limit=10)
        self.addCleanup(cache.close)
        source=self.folder/"source.bin"
        target=self.folder/"target.bin"
        source.write_bytes(b"abcdef")
        cache.remember(("a",),source,{},None,10**20)
        cache.remember(("b",),source,{},None,10**20)
        self.assertNotIn(("a",),cache.entries)
        self.assertEqual(cache.size,6)
        cache.entries[("b",)][0].write_bytes(b"xxxxxx")
        self.assertIsNone(cache.restore(("b",),target,None,10**20))
        self.assertFalse(target.exists())
        self.assertEqual(cache.size,0)
