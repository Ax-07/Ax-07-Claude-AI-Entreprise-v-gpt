from pathlib import Path
import runpy
import tempfile
import threading
import sys
import os
import unittest

poc=runpy.run_path(str(Path(__file__).resolve().parents[3]/"outils/parcours/studio_native_export_job.py"))


class ExportJobTest(unittest.TestCase):
    def test_snapshot_and_cancel_before_start(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            doc=poc["export"]["demo_document"]()
            job=poc["ExportJob"](doc,7,folder,folder/"out.mp4")
            doc["tracks"].clear()
            self.assertTrue(job.doc["tracks"])
            self.assertEqual(job.revision,7)
            job.cancel()
            with self.assertRaises(poc["Cancelled"]):
                job.run()
            self.assertFalse(job.destination.exists())

    def test_exclusive_publication(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            source=folder/"verified.mp4"
            source.write_bytes(b"verified")
            target=folder/"out.mp4"
            publish=poc["publish_exclusive"]
            publish(source,target,lambda:None,threading.Lock())
            self.assertEqual(target.read_bytes(),b"verified")
            source.write_bytes(b"other")
            with self.assertRaises(FileExistsError):
                publish(source,target,lambda:None,threading.Lock())
            self.assertEqual(target.read_bytes(),b"verified")
            self.assertFalse(list(folder.glob(".studio-export-*.part")))

    def test_cancel_during_process(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            job=poc["ExportJob"]({},1,folder,folder/"out.mp4")
            with self.assertRaises(poc["Cancelled"]):
                job.run_process([sys.executable,"-c","import time; time.sleep(20)"],on_poll=job.cancel)
            self.assertFalse(job.destination.exists())

    def test_progress_and_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            progress=folder/"progress"
            progress.write_text("frame=0\nprogress=continue\nframe=90\nprogress=continue\n")
            self.assertEqual(poc["progress_value"](progress,180),47)
            progress.write_text("frame=180\nprogress=end\n")
            self.assertEqual(poc["progress_value"](progress,180),89)
            with self.assertRaises(ValueError):
                poc["destination_path"](folder/"bad.txt")
            path=folder/"already.mp4"
            path.touch()
            with self.assertRaises(FileExistsError):
                poc["destination_path"](path)


    def test_cancel_before_publication_cleans_staging(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            source=folder/"verified.mp4"
            source.write_bytes(b"verified")
            job=poc["ExportJob"]({},1,folder,folder/"out.mp4")
            def cancel_check():
                job.cancel()
                job.check()
            with self.assertRaises(poc["Cancelled"]):
                poc["publish_exclusive"](source,job.destination,cancel_check,job.lock)
            self.assertFalse(job.destination.exists())
            self.assertFalse(list(folder.glob(".studio-export-*.part")))

    @unittest.skipUnless(os.environ.get("STUDIO_TEST_EXPORT_FFMPEG")=="1","recette FFmpeg explicite")
    def test_real_job_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            media=folder/"media"
            media.mkdir()
            ex=poc["export"]
            ex["multi"]["generate"](media)
            doc=ex["demo_document"]()
            job=poc["ExportJob"](doc,19,media,folder/"out.mp4")
            doc["tracks"].clear()
            result=job.run()
            self.assertEqual(result["revision"],19)
            self.assertEqual(result["frames"],180)
            self.assertEqual(job.status()["progress"],100)
            self.assertEqual(result["bytes"],job.destination.stat().st_size)
            ex["verify"](media,job.destination,180)
            job.cancel()
            self.assertFalse(job.cancelled.is_set())
            self.assertTrue(job.destination.exists())
