"""IPC mémoire réel Windows, sans MLT/Qt ; format testé partout."""
import os
from pathlib import Path
import subprocess
import sys
import time
import unittest
from threading import Thread

from ai_studio.studio import player_memory as m, project_player as p
from ai_studio.studio.models import StudioError
from ai_studio.studio.render.process import managed_process

LAYOUT={"width":2,"height":2,"fps_num":30,"fps_den":1,"total":30}
ROOT=Path(__file__).resolve().parents[3]
CHILD=r'''
import sys
from ai_studio.studio import player_memory as m
layout={"width":2,"height":2,"fps_num":30,"fps_den":1,"total":30}
class Graph:
    def __init__(self):
        self.layout=layout
    def frame(self,pos):
        return bytes((255,pos,0))*4
with m.Channel.attach(sys.argv[1],layout) as channel:
    m.serve(Graph(),channel)
'''


class MemoryContractTest(unittest.TestCase):
    def test_header_and_capacity(self):
        self.assertEqual(m.HEADER.size,40)
        self.assertEqual(m.unpack(m.packet(m.REQUEST,5,12)),(m.REQUEST,5,12,0,0))
        with self.assertRaises(StudioError):
            m.unpack(b"x"*m.HEADER.size)
        self.assertEqual(m.capacity(LAYOUT),12)
        for width in (0,961,True):
            with self.assertRaises(StudioError):
                m.capacity({**LAYOUT,"width":width})

    def test_mailbox_timing_is_reset(self):
        box=p.Mailbox(memory=True)
        box.ready(LAYOUT)
        box.request(1,seek=True)
        request=box.take()
        box.deliver(request,b"x"*12,(100,20))
        self.assertEqual(box.timing,(100,20))
        box.request(2,seek=True)
        box.deliver(request,b"x"*12,(100,20))
        self.assertIsNone(box.timing)
        self.assertIsNone(box.view()[3])
        box.finish("closed")

    @unittest.skipUnless(os.name=="nt","IPC Windows")
    def test_real_child_roundtrip(self):
        box=p.Mailbox(memory=True)
        errors=[]
        with m.Channel.create(LAYOUT) as channel:
            name=channel.name
            with managed_process([sys.executable,"-c",CHILD,name],subprocess.DEVNULL,subprocess.DEVNULL,cwd=str(ROOT)) as proc:
                def run():
                    try:
                        m.exchange(proc,channel,LAYOUT,box,lambda:None)
                    except BaseException as e:
                        errors.append(e)
                        box.finish("error")
                thread=Thread(target=run)
                thread.start()
                def wait(predicate):
                    deadline=time.monotonic()+10
                    with box.changed:
                        while not predicate():
                            if errors or time.monotonic()>=deadline:
                                self.fail("IPC non confirmé : "+str(errors))
                            box.changed.wait(.05)
                try:
                    wait(lambda:box.state=="ready")
                    for pos in (0,12,29,2,2,15):
                        epoch=box.request(pos,seek=True)
                        wait(lambda:box.result is not None and box.result[0]==epoch)
                        self.assertEqual(box.view()[3][2:],(pos,bytes((255,pos,0))*4))
                        self.assertTrue(all(type(v) is int and v>=0 for v in box.timing))
                finally:
                    box.stop.set()
                    thread.join(3)
                self.assertFalse(thread.is_alive())
                self.assertEqual(errors,[])
        with self.assertRaises(FileNotFoundError):
            m.Channel.attach(name,LAYOUT)

    @unittest.skipUnless(os.name=="nt","IPC Windows")
    def test_wrong_name_and_size(self):
        with self.assertRaises(StudioError):
            m.Channel.attach("invalid",LAYOUT)
        with m.Channel.create(LAYOUT) as channel:
            with self.assertRaises(StudioError):
                channel.write(m.RESULT,1,1,b"x")
            with self.assertRaises(StudioError):
                m.Channel.attach(channel.name,{**LAYOUT,"width":960,"height":540})


    @unittest.skipUnless(os.name=="nt","IPC Windows")
    def test_bad_reply_is_not_delivered(self):
        child=r'''
import sys
from ai_studio.studio import player_memory as m
with m.Channel.attach(sys.argv[1],{"width":2,"height":2}) as channel:
    channel.write(m.READY)
    channel.reply.signal()
    if channel.request.wait(5000):
        _,serial,pos,_,_=channel.header()
        channel.write(m.RESULT,serial+1,pos,b"x"*12)
        channel.reply.signal()
        import time
        time.sleep(5)
'''
        box=p.Mailbox(memory=True)
        with m.Channel.create(LAYOUT) as channel:
            with managed_process([sys.executable,"-c",child,channel.name],subprocess.DEVNULL,subprocess.DEVNULL,cwd=str(ROOT)) as proc:
                def check():
                    box.ready(LAYOUT)
                    box.request(4,seek=True)
                with self.assertRaisesRegex(StudioError,"Réponse mémoire MLT divergente"):
                    m.exchange(proc,channel,LAYOUT,box,check)
                self.assertIsNone(box.view()[3])

    @unittest.skipUnless(os.name=="nt","IPC Windows")
    def test_live_update_child_roundtrip(self):
        layout={**LAYOUT,"dynamic":True}
        child=CHILD.replace('class Graph:', 'layout["dynamic"]=True\nclass Graph:').replace('self.layout=layout','self.layout=layout\n        self.x=0').replace('    def frame(self,pos):','    def apply_updates(self,updates):\n        self.x=updates["clip"]["x"]\n    def frame(self,pos):').replace('bytes((255,pos,0))','bytes((255,pos,self.x))')
        box=p.Mailbox(memory=True)
        errors=[]
        with m.Channel.create(layout) as channel:
            with managed_process([sys.executable,"-c",child,channel.name],subprocess.DEVNULL,subprocess.DEVNULL,cwd=str(ROOT)) as proc:
                def run():
                    try:
                        m.exchange(proc,channel,layout,box,lambda:None,b"pcm")
                    except BaseException as e:
                        errors.append(e)
                        box.finish("error")
                thread=Thread(target=run)
                thread.start()
                def wait(predicate):
                    deadline=time.monotonic()+10
                    with box.changed:
                        while not predicate():
                            if errors or time.monotonic()>=deadline:
                                self.fail("IPC dynamique non confirmé : "+str(errors))
                            box.changed.wait(.05)
                try:
                    wait(lambda:box.state=="ready")
                    for x in (10,30,0):
                        self.assertTrue(box.queue_update({"clip":{"x":x}}))
                        wait(lambda:box.state=="ready")
                        epoch=box.request(5,seek=True)
                        wait(lambda:box.result is not None and box.result[0]==epoch)
                        self.assertEqual(box.view()[3][3],bytes((255,5,x))*4)
                        self.assertEqual(box.audio_data(),b"pcm")
                    self.assertEqual(box.update_count,3)
                finally:
                    box.stop.set()
                    thread.join(3)
                self.assertFalse(thread.is_alive())
                self.assertEqual(errors,[])

    @unittest.skipUnless(os.name=="nt","IPC Windows")
    def test_transient_preview_roundtrip(self):
        layout={**LAYOUT,"dynamic":True,"clips":[{"id":"c","start":0,"duration":30,"native_rotation":True}]}
        child=CHILD.replace('class Graph:', 'layout.update(dynamic=True,clips=[{"id":"c","start":0,"duration":30,"native_rotation":True}])\nclass Graph:').replace('    def frame(self,pos):','    def preview(self,pos,override):\n        return bytes((255,pos,override["values"]["x"]))*4\n    def frame(self,pos):')
        box=p.Mailbox(memory=True)
        errors=[]
        with m.Channel.create(layout) as channel:
            with managed_process([sys.executable,"-c",child,channel.name],subprocess.DEVNULL,subprocess.DEVNULL,cwd=str(ROOT)) as proc:
                def run():
                    try:
                        m.exchange(proc,channel,layout,box,lambda:None,b"pcm")
                    except BaseException as e:
                        errors.append(e)
                        box.finish("error")
                thread=Thread(target=run)
                thread.start()
                def wait(predicate):
                    deadline=time.monotonic()+10
                    with box.changed:
                        while not predicate():
                            if errors or time.monotonic()>=deadline:
                                self.fail("IPC geste non confirmé : "+str(errors))
                            box.changed.wait(.05)
                try:
                    wait(lambda:box.state=="ready")
                    for x in range(1,100):
                        serial=box.request_preview(5,{"clip":"c","values":{"x":x}})
                    wait(lambda:box.preview_result is not None and box.preview_result[1]==serial)
                    self.assertEqual(box.preview_result[3],bytes((255,5,99))*4)
                    self.assertIsNone(box.view()[3])
                    epoch=box.request(5,seek=True)
                    wait(lambda:box.result is not None and box.result[0]==epoch)
                    self.assertEqual(box.view()[3][3],bytes((255,5,0))*4)
                    self.assertIsNone(box.preview_result)
                    self.assertEqual(box.audio_data(),b"pcm")
                finally:
                    box.stop.set()
                    thread.join(3)
                self.assertFalse(thread.is_alive())
                self.assertEqual(errors,[])
