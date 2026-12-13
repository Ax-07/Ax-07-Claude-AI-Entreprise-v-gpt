"""08A.2.4.1 : horloge, boîte bornée et protocole simulé sans Qt/MLT."""
from pathlib import Path
import tempfile
from threading import Thread
import time
import unittest

from ai_studio.studio import project_player as p
from ai_studio.studio.models import StudioError


LAYOUT={"total":150,"fps_num":25,"fps_den":1,"width":2,"height":2}


class PlayerTest(unittest.TestCase):
    def test_clock_exact(self):
        self.assertEqual(p.clock_position(LAYOUT,0,39_999_999),0)
        self.assertEqual(p.clock_position(LAYOUT,0,40_000_000),1)
        self.assertEqual(p.clock_position(LAYOUT,10,1_000_000_000),35)
        self.assertEqual(p.clock_position(LAYOUT,10,100_000_000_000),149)
        fractional={**LAYOUT,"fps_num":30000,"fps_den":1001}
        self.assertEqual(p.clock_position(fractional,0,1_001_000_000),30)

    def test_mailbox_coalesces_and_rejects_stale_seek(self):
        box=p.Mailbox()
        self.assertIsNone(box.request(0))
        box.ready(LAYOUT)
        epoch=box.request(0,seek=True)
        old=box.take()
        for pos in range(1,100):
            box.request(pos)
        self.assertEqual(box.take()[2],99)
        self.assertIsNone(box.take())
        new=box.request(20,seek=True)
        self.assertGreater(new,epoch)
        box.deliver(old,b"old")
        self.assertIsNone(box.view()[3])
        request=box.take()
        box.deliver(request,b"new")
        self.assertEqual(box.view()[3],(*request,b"new"))
        with self.assertRaises(StudioError):
            box.request(150)
        box.stop.set()
        self.assertIsNone(box.request(1))
        box.finish("closed")
        self.assertIsNone(box.view()[3])

    def test_exchange_exact_response(self):
        box=p.Mailbox()
        with tempfile.TemporaryDirectory() as root:
            folder=Path(root)
            p.publish_json(folder,"ready.json",{"schema":1})
            class Proc:
                def poll(self):
                    return None
            checks=[]
            errors=[]
            def run():
                try:
                    p.exchange(Proc(),folder,LAYOUT,box,lambda:checks.append(True))
                except BaseException as e:
                    errors.append(e)
            thread=Thread(target=run)
            thread.start()
            def wait(test):
                end=time.monotonic()+3
                while time.monotonic()<end:
                    if test():
                        return
                    time.sleep(.005)
                self.fail("Délai protocole simulé")
            try:
                wait(lambda:box.view()[0]=="ready")
                epoch=box.request(17,seek=True)
                request=folder/"request.json"
                wait(request.exists)
                data=p.read_json(request)
                self.assertEqual(data["pos"],17)
                request.unlink()
                (folder/"frame.rgb").write_bytes(b"x"*12)
                p.publish_json(folder,"done.json",data)
                wait(lambda:box.view()[3] is not None)
                self.assertEqual(box.view()[3],(epoch,data["serial"],17,b"x"*12))
                self.assertEqual(checks,[True])
            finally:
                box.stop.set()
                thread.join(3)
            self.assertFalse(thread.is_alive())
            self.assertEqual(errors,[])

    def test_exchange_refuses_bad_protocol_and_dead_process(self):
        class Proc:
            def poll(self):
                return 1
        with tempfile.TemporaryDirectory() as root:
            folder=Path(root)
            with self.assertRaisesRegex(StudioError,"Processus MLT arrêté"):
                p.exchange(Proc(),folder,LAYOUT,p.Mailbox(),lambda:None)
            p.publish_json(folder,"ready.json",{"schema":2})
            with self.assertRaisesRegex(StudioError,"Protocole MLT divergent"):
                p.exchange(Proc(),folder,LAYOUT,p.Mailbox(),lambda:None)

    def test_live_update_invalidates_old_frames_and_preserves_pcm(self):
        box=p.Mailbox(memory=True)
        layout={**LAYOUT,"dynamic":True}
        pcm=b"audio"
        box.ready(layout,pcm)
        box.request(4,seek=True)
        old=box.take()
        self.assertTrue(box.queue_update({"clip":{"x":25}}))
        self.assertIsNone(box.request(4))
        box.deliver(old,b"old")
        self.assertIsNone(box.view()[3])
        serial,_=box.update
        box.updated(serial)
        self.assertEqual(box.view()[0],"ready")
        self.assertEqual(box.audio_data(),pcm)
        self.assertEqual(box.update_count,1)
        self.assertGreater(box.request(4,seek=True),old[0])

    def test_preview_coalesces_and_never_replaces_regular_result(self):
        layout={**LAYOUT,"dynamic":True,"clips":[{"id":"c","start":0,"duration":150,"native_rotation":True}]}
        box=p.Mailbox(memory=True)
        box.ready(layout,b"pcm")
        first=box.request_preview(4,{"clip":"c","values":{"x":1}})
        old=box.preview_pending
        for x in range(2,100):
            serial=box.request_preview(4,{"clip":"c","values":{"x":x}})
        self.assertGreater(serial,first)
        self.assertEqual(box.preview_pending[3]["values"],{"x":99})
        box.deliver_preview(old,b"old",(1,2))
        self.assertIsNone(box.preview_result)
        latest=box.preview_pending
        box.deliver_preview(latest,b"preview",(1,2))
        self.assertEqual(box.preview_result[3],b"preview")
        self.assertIsNone(box.view()[3])
        box.request(4,seek=True)
        self.assertIsNone(box.preview_pending)
        self.assertIsNone(box.preview_result)
        box.deliver_preview(latest,b"late",(1,2))
        self.assertIsNone(box.preview_result)
        self.assertEqual(box.audio_data(),b"pcm")
        with self.assertRaises(StudioError):
            box.request_preview(4,{"clip":"c","values":{"scale":0}})
        with self.assertRaises(StudioError):
            box.request_preview(4,{"clip":"c","values":{"rotation":True}})
        with self.assertRaises(StudioError):
            box.request_preview(4,{"clip":"other","values":{"x":1}})
