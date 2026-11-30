"""Tests E1 : transactions réelles et export FFmpeg CPU synthétique."""
import array
import hashlib
import io
import math
import os
import subprocess
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from ai_studio.studio import media
from ai_studio.studio.models import Conflict, StudioError, TICKS
from ai_studio.studio.repository import Store, uid
from ai_studio.studio.render import worker
from ai_studio.studio.render.process import ProcessUnconfirmed, managed_process
from ai_studio.studio.render.jobs import Queue
from ai_studio.studio.render.profiles import profile
from ai_studio.video import _which


def track(kind,asset,start=0,source=0,duration=1,muted=False,hidden=False):
    return {"id":uid(),"type":kind,"name":kind,"locked":False,"muted":muted,"hidden":hidden,
            "clips":[{"id":uid(),"asset_id":asset["id"],"start":round(start*TICKS),
                      "source_in":round(source*TICKS),"duration":round(duration*TICKS)}]}


class QueueTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cfg=SimpleNamespace(data_dir=Path(tmp.name),get=lambda *k,default=None:default)
        self.store=Store(self.cfg)
        self.queue=Queue(self.store)
        with patch.object(media,"probe",return_value=("audio",3*TICKS,None,None,"pcm_s16le")):
            self.a=media.import_stream(self.cfg,self.store,io.BytesIO(b"fake audio"),"fake.wav",10)
        p=self.store.create("Test")
        p["document"]["asset_ids"]=[self.a["id"]]
        p["document"]["tracks"]=[track("audio",self.a)]
        self.p=self.store.change(p["id"],1,"save",p["document"])

    def enqueue(self):
        return self.queue.enqueue(self.p["id"],2,"draft")

    def test_profile_preserves_orientation_and_no_upscale(self):
        self.assertEqual((profile("standard",{"width":1080,"height":1920,"fps_num":30,"fps_den":1})["width"],
                          profile("standard",{"width":1080,"height":1920,"fps_num":30,"fps_den":1})["height"]),(720,1280))
        self.assertEqual(profile("uhd",{"width":64,"height":64,"fps_num":25,"fps_den":1})["width"],64)
        with self.assertRaises(StudioError):
            profile("arbitrary",self.p["document"]["settings"])

    def test_persistent_snapshot_and_cancel(self):
        j=self.enqueue()
        p=self.store.get(self.p["id"])
        p["document"]["tracks"][0]["clips"][0]["start"]=TICKS
        self.store.change(p["id"],2,"save",p["document"])
        with self.assertRaises(Conflict):
            self.enqueue()
        q=Queue(Store(self.cfg))
        with q.worker_gate():
            claimed=q.claim()
            self.assertEqual(claimed["revision"],2)
            self.assertEqual(claimed["plan"]["clips"][0]["start"],0)
            q.progress(j["id"],20)
            q.progress(j["id"],10)
            self.assertEqual(q.get(j["id"])["progress"],20)
            self.assertEqual(q.cancel(j["id"])["status"],"cancelling")
            self.assertTrue(q.progress(j["id"],99))
            from unittest.mock import Mock
            publish=Mock()
            result=q.finish(j["id"],result={"fake":"not published"},publish=publish)
            publish.assert_not_called()
            self.assertEqual(result["status"],"cancelled")
            self.assertIsNone(result["result"])
        self.assertEqual(q.list(self.p["id"])[0]["status"],"cancelled")

    def test_exclusive_claim_and_recovery(self):
        j=self.enqueue()
        with self.queue.worker_gate():
            self.assertEqual(self.queue.claim()["id"],j["id"])
            with self.assertRaises(Conflict):
                with Queue(self.store).worker_gate():
                    pass
        with self.assertRaises(Conflict):
            worker.run_one(self.cfg,self.queue)
        with self.assertRaises(StudioError):
            self.queue.recover(False)
        self.assertEqual(self.queue.recover(True),1)
        self.assertEqual(self.queue.get(j["id"])["status"],"interrupted")
        self.assertIsNone(worker.run_one(self.cfg,self.queue))

    def test_queued_cancel_is_terminal(self):
        job=self.enqueue()
        self.assertEqual(self.queue.cancel(job["id"])["status"],"cancelled")
        self.assertEqual(self.queue.cancel(job["id"])["status"],"cancelled")
        self.assertIsNone(worker.run_one(self.cfg,self.queue))

    def test_cleanup_failure_does_not_confirm_cancellation(self):
        job=self.enqueue()
        def cancel_during_copy(*args):
            self.queue.cancel(job["id"])
            raise StudioError("Export annulé")
        with patch.object(worker,"copy_inputs",side_effect=cancel_during_copy), \
             patch.object(worker.shutil,"rmtree",side_effect=PermissionError("locked")):
            with self.assertRaises(worker.CleanupUnconfirmed):
                worker.run_one(self.cfg,self.queue)
        result=self.queue.get(job["id"])
        self.assertEqual(result["status"],"cancelling")
        self.assertIn("Nettoyage",result["error"])
        self.assertIsNone(result["finished"])
        self.assertIsNone(result["result"])
        folder=self.queue.root/job["id"]
        self.assertTrue((folder/worker.WORK_NAME).is_dir())
        self.assertFalse((folder/"result.mp4").exists())
        with self.assertRaises(Conflict):
            worker.run_one(self.cfg,self.queue)
        self.assertEqual(self.queue.recover(True),1)
        self.assertEqual(self.queue.get(job["id"])["status"],"interrupted")
        self.assertTrue((folder/worker.WORK_NAME).is_dir())

    def test_cleanup_retries_sharing_violation_but_checks_absence(self):
        temp=self.queue.root/"test-private"
        temp.mkdir()
        (temp/"copy.bin").write_bytes(b"fixture")
        error=PermissionError("sharing violation")
        error.winerror=32
        real=worker.shutil.rmtree
        with patch.object(worker.shutil,"rmtree",side_effect=[error,None]) as remove, \
             patch.object(worker.time,"sleep") as sleep:
            with self.assertRaises(worker.CleanupUnconfirmed):
                worker.cleanup_inputs(temp)
            self.assertEqual(remove.call_count,2)
            sleep.assert_called_once_with(.2)
        self.assertTrue(temp.exists())
        attempts=[]
        def delayed(path):
            attempts.append(path)
            if len(attempts)==1:
                raise error
            real(path)
        with patch.object(worker.shutil,"rmtree",side_effect=delayed), \
             patch.object(worker.time,"sleep"):
            worker.cleanup_inputs(temp)
        self.assertEqual(len(attempts),2)
        self.assertFalse(temp.exists())

    def test_reject_corrupt_source_before_ffmpeg(self):
        j=self.enqueue()
        blob=self.store.blobs/(self.a["sha256"]+".wav")
        blob.write_bytes(b"0123456789")
        with patch.object(worker,"run_process") as run:
            result=worker.run_one(self.cfg,self.queue)
        self.assertEqual(result["status"],"failed")
        self.assertIsNone(result["result"])
        run.assert_not_called()


class RealRenderTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.cfg=SimpleNamespace(data_dir=self.root,get=lambda *k,default=None:default)
        self.ffmpeg=_which(self.cfg,"ffmpeg")
        if not self.ffmpeg or not _which(self.cfg,"ffprobe"):
            self.skipTest("FFmpeg/FFprobe absents")
        self.store=Store(self.cfg)
        self.queue=Queue(self.store)

    def ff(self,*args):
        return subprocess.run([self.ffmpeg,"-v","error",*args],check=True,
                              stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=40).stdout

    def video(self,color):
        path=self.root/(color+".mp4")
        if color=="red":
            # Une seconde jaune, puis deux rouges : le trim source est réellement testé.
            self.ff("-f","lavfi","-i","color=c=yellow:s=64x64:r=25:d=1",
                    "-f","lavfi","-i","color=c=red:s=64x64:r=25:d=2",
                    "-filter_complex","[0:v][1:v]concat=n=2:v=1:a=0[v]","-map","[v]",
                    "-c:v","libx264","-pix_fmt","yuv420p",str(path))
        else:
            self.ff("-f","lavfi","-i",f"color=c={color}:s=64x64:r=25:d=3",
                    "-c:v","libx264","-pix_fmt","yuv420p",str(path))
        return self.asset(path)

    def tone(self,hz):
        path=self.root/(str(hz)+".wav")
        self.ff("-f","lavfi","-i",f"sine=frequency={hz}:duration=3","-c:a","pcm_s16le",str(path))
        return self.asset(path)

    def asset(self,path):
        with path.open("rb") as f:
            return media.import_stream(self.cfg,self.store,f,path.name,path.stat().st_size)

    def project(self,tracks,assets):
        p=self.store.create("Rendu synthétique")
        doc=p["document"]
        doc["settings"].update(width=64,height=64,fps_num=25,fps_den=1)
        doc["tracks"]=tracks
        doc["asset_ids"]=[a["id"] for a in assets]
        return self.store.change(p["id"],1,"save",doc)

    def rgb(self,path,ts):
        return list(self.ff("-ss",str(ts),"-i",str(path),"-frames:v","1","-vf","scale=1:1",
                            "-pix_fmt","rgb24","-f","rawvideo","-"))

    def amplitudes(self,path,ts):
        samples=array.array("h")
        samples.frombytes(self.ff("-ss",str(ts),"-i",str(path),"-t","0.25",
                                  "-vn","-ac","1","-ar","48000","-f","s16le","-"))
        import sys
        if sys.byteorder!="little":
            samples.byteswap()
        def amplitude(hz):
            s=sum(x*math.sin(2*math.pi*hz*i/48000) for i,x in enumerate(samples))
            c=sum(x*math.cos(2*math.pi*hz*i/48000) for i,x in enumerate(samples))
            return 2*math.hypot(s,c)/len(samples)
        return [amplitude(hz) for hz in (440,880,1320)]

    def test_real_composition_audio_mix_and_ffprobe(self):
        blue,red=self.video("blue"),self.video("red")
        first,second,muted=self.tone(440),self.tone(880),self.tone(1320)
        png=self.root/"green.png"
        self.ff("-f","lavfi","-i","color=c=green:s=64x64","-frames:v","1","-threads","1",str(png))
        image=self.asset(png)
        assets=[blue,red,first,second,muted,image]
        p=self.project([track("video",blue,duration=2),
                        track("overlay",red,start=1,source=1,duration=2),
                        track("audio",first,duration=2),
                        track("music",second,start=1,duration=2),
                        track("audio",muted,duration=3,muted=True),
                        track("image",image,start=3,duration=1)],assets)
        job=self.queue.enqueue(p["id"],2,"draft")
        result=worker.run_one(self.cfg,self.queue)
        self.assertEqual(result["status"],"succeeded",str(result))
        output=self.queue.root/result["result"]["filename"]
        self.assertEqual(result["progress"],100)
        self.assertFalse((output.parent/"result.pending.mp4").exists())
        self.assertEqual(result["result"]["sha256"],hashlib.sha256(output.read_bytes()).hexdigest())
        self.assertAlmostEqual(result["result"]["duration"],4,delta=.1)
        for ts,channel in ((.5,2),(1.5,0),(2.5,0),(3.5,1)):
            rgb=self.rgb(output,ts)
            self.assertEqual(len(rgb),3)
            self.assertGreater(rgb[channel],100)
            self.assertGreater(rgb[channel],max(rgb[i] for i in range(3) if i!=channel)+60)
        first_only=self.amplitudes(output,.5)
        overlap=self.amplitudes(output,1.5)
        second_only=self.amplitudes(output,2.5)
        silence=self.amplitudes(output,3.5)
        self.assertGreater(first_only[0],500)
        self.assertLess(first_only[1],150)
        self.assertGreater(min(overlap[:2]),500)
        self.assertGreater(second_only[1],500)
        self.assertLess(second_only[0],150)
        self.assertLess(max(silence),150)
        self.assertLess(max(first_only[2],overlap[2],second_only[2]),150)
        self.assertEqual(self.store.get(p["id"]),p)
        self.assertEqual(Queue(Store(self.cfg)).get(job["id"]),result)
        for a in assets:
            self.assertEqual(hashlib.sha256((self.root/"studio-arrangement"/"assets"/
              (a["sha256"]+(".png" if a["kind"]=="image" else ".mp4" if a["kind"]=="video" else ".wav"))).read_bytes()).hexdigest(),a["sha256"])

    def test_real_cancellation_does_not_publish(self):
        tone=self.tone(440)
        p=self.project([track("audio",tone,duration=3)],[tone])
        job=self.queue.enqueue(p["id"],2,"draft")
        # Force une entrée temps réel pour rendre le test d'annulation déterministe.
        original=worker.command
        def slow(*args):
            cmd=original(*args)
            cmd[cmd.index("-f"):cmd.index("-f")]=["-re"]
            return cmd
        with patch.object(worker,"command",side_effect=slow),ThreadPoolExecutor(max_workers=1) as pool:
            future=pool.submit(worker.run_one,self.cfg,self.queue)
            deadline=time.monotonic()+15
            progress=self.queue.root/job["id"]/"progress.txt"
            while not progress.exists() and not future.done() and time.monotonic()<deadline:
                time.sleep(.05)
            self.assertTrue(progress.exists(),"Le processus de rendu n'a pas démarré")
            # Attendre une preuve d’encodage, pas seulement la création du fichier par le parent.
            while b"progress=" not in progress.read_bytes() and not future.done() and time.monotonic()<deadline:
                time.sleep(.05)
            self.assertIn(b"progress=",progress.read_bytes(),"FFmpeg n’a pas démarré l’encodage")
            self.assertEqual(self.queue.cancel(job["id"])["status"],"cancelling")
            result=future.result(timeout=15)
        self.assertEqual(result["status"],"cancelled")
        self.assertIsNone(result["result"])
        self.assertLess(result["progress"],100)
        folder=self.queue.root/job["id"]
        self.assertFalse((folder/"result.mp4").exists())
        self.assertEqual(list(folder.glob("inputs-*")),[])
        self.assertIsNone(result["error"])
        # Vérification externe : pas de retry dans le test, ni ignore_errors.
        for path in (folder/"progress.txt",folder/"errors.txt"):
            moved=path.with_suffix(".closed")
            path.rename(moved)
            moved.rename(path)
        self.assertEqual(self.store.get(p["id"]),p)


    def test_real_embedded_audio_and_hidden_track(self):
        path=self.root/"with-audio.mp4"
        self.ff("-f","lavfi","-i","color=c=blue:s=64x64:r=25:d=2",
                "-f","lavfi","-i","sine=frequency=440:duration=2",
                "-c:v","libx264","-pix_fmt","yuv420p","-c:a","aac","-shortest",str(path))
        v=self.asset(path)
        hidden=self.video("red")
        p=self.project([track("video",v,duration=2),
                        track("overlay",hidden,duration=2,hidden=True)],[v,hidden])
        job=self.queue.enqueue(p["id"],2,"standard")
        result=worker.run_one(self.cfg,self.queue)
        self.assertEqual(result["status"],"succeeded",str(result))
        output=self.queue.root/result["result"]["filename"]
        rgb=self.rgb(output,.5)
        self.assertGreater(rgb[2],200)
        self.assertLess(rgb[0],50)
        self.assertGreater(self.amplitudes(output,.5)[0],500)


    def test_unconfirmed_stop_blocks_queue_and_preserves_inputs(self):
        tone=self.tone(440)
        p=self.project([track("audio",tone,duration=3)],[tone])
        j=self.queue.enqueue(p["id"],2,"draft")
        with patch.object(worker,"run_process",side_effect=ProcessUnconfirmed("arrêt non confirmé")):
            with self.assertRaises(ProcessUnconfirmed):
                worker.run_one(self.cfg,self.queue)
        self.assertEqual(self.queue.get(j["id"])["status"],"running")
        folder=self.queue.root/j["id"]
        self.assertTrue(list(folder.glob("inputs-*")))
        self.assertFalse((folder/"result.mp4").exists())
        with self.assertRaises(Conflict):
            worker.run_one(self.cfg,self.queue)
        self.assertEqual(self.queue.recover(True),1)


class ProcessTreeTest(unittest.TestCase):
    @unittest.skipUnless(os.name=="nt","Job Object spécifique à Windows")
    def test_windows_descendant_releases_file_on_cancel(self):
        import sys
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            held=root/"held.bin"
            ready=root/"ready"
            child="import sys,time; from pathlib import Path; f=open(sys.argv[1],'wb'); Path(sys.argv[2]).touch(); time.sleep(60)"
            relay="import subprocess,sys; raise SystemExit(subprocess.call(sys.argv[1:]))"
            with (root/"out").open("wb") as out,(root/"err").open("wb") as err:
                with self.assertRaisesRegex(StudioError,"annulation test"):
                    with managed_process([sys.executable,"-c",relay,sys.executable,"-c",child,str(held),str(ready)],out,err):
                        deadline=time.monotonic()+15
                        while not ready.exists() and time.monotonic()<deadline:
                            time.sleep(.05)
                        self.assertTrue(ready.exists(),"Le descendant n’a pas ouvert le fichier")
                        raise StudioError("annulation test")
            held.rename(root/"released.bin")
