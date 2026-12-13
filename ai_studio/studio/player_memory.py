"""08F.3.3 opt. : IPC RGB Windows, un tampon mémoire et deux événements.

Pas de réseau, pas de chemin fourni par HTTP, pas de polling de fichiers.
Le parent possède la durée de vie de la mémoire et du Job Object.
Une seule requête en vol ; publication après écriture complète, lecture
avant la prochaine demande. Les événements auto-reset synchronisent les
accès au tampon. Le mode historique de fichiers reste indépendant.
"""
from contextlib import ExitStack
from multiprocessing.shared_memory import SharedMemory
import os
import json
import re
import struct
import time
import uuid

from .models import require

HEADER=struct.Struct("<4sIQQQQ")
MAGIC=b"HQF1"
READY,REQUEST,RESULT,UPDATE,UPDATED,PREVIEW,PREVIEW_RESULT=1,2,3,4,5,6,7
MAX_UPDATE=8192
MAX_BYTES=960*540*3
WAIT_MS=50


def capacity(layout):
    w,h=layout["width"],layout["height"]
    require(type(w) is int and type(h) is int and 1<=w<=960 and 1<=h<=540,
            "Dimensions IPC invalides")
    return w*h*3


def packet(kind,serial=0,pos=0,size=0,decode_ns=0):
    return HEADER.pack(MAGIC,kind,serial,pos,size,decode_ns)


def unpack(raw):
    magic,kind,serial,pos,size,decode_ns=HEADER.unpack(raw)
    require(magic==MAGIC and kind in (READY,REQUEST,RESULT,UPDATE,UPDATED,PREVIEW,PREVIEW_RESULT),"Protocole mémoire MLT divergent")
    return kind,serial,pos,size,decode_ns


if os.name=="nt":
    import ctypes as C
    from ctypes import wintypes as W
    from .render.process import bind,check,_close

    _create_event=bind("CreateEventW",W.HANDLE,C.c_void_p,W.BOOL,W.BOOL,W.LPCWSTR)
    _open_event=bind("OpenEventW",W.HANDLE,W.DWORD,W.BOOL,W.LPCWSTR)
    _set_event=bind("SetEvent",W.BOOL,W.HANDLE)
    _wait_event=bind("WaitForSingleObject",W.DWORD,W.HANDLE,W.DWORD)


class EventHandle:
    def __init__(self,name,create):
        require(os.name=="nt","IPC mémoire Windows requis")
        if create:
            C.set_last_error(0)
            handle=_create_event(None,False,False,name)
            last=C.get_last_error()
            self.handle=check(handle)
            if last==183:
                self.close()
                raise RuntimeError("Événement IPC déjà présent")
        else:
            self.handle=check(_open_event(0x00100002,False,name))  # SYNCHRONIZE | EVENT_MODIFY_STATE

    def close(self):
        if self.handle:
            _close(self.handle)
            self.handle=None

    def signal(self):
        check(_set_event(self.handle))

    def wait(self,ms):
        result=_wait_event(self.handle,ms)
        if result==0:
            return True
        if result==258:
            return False
        raise OSError("Attente IPC Windows impossible")


class Channel:
    def __init__(self,name,layout,create):
        require(os.name=="nt","IPC mémoire Windows requis")
        require(isinstance(name,str) and re.fullmatch(r"hqmlt_[0-9a-f]{32}",name),
                "Identifiant IPC invalide")
        self.name=name
        self.size=capacity(layout)
        self.stack=ExitStack()
        try:
            self.memory=SharedMemory(name=name,create=create,size=HEADER.size+max(self.size,MAX_UPDATE) if create else 0)
            self.stack.callback(self.memory.close)
            require(self.memory.size>=HEADER.size+max(self.size,MAX_UPDATE),"Tampon IPC trop court")
            self.request=EventHandle("Local\\"+name+"_request",create)
            self.stack.callback(self.request.close)
            self.reply=EventHandle("Local\\"+name+"_reply",create)
            self.stack.callback(self.reply.close)
            if create:
                self.memory.buf[:HEADER.size]=bytes(HEADER.size)
        except BaseException:
            self.stack.close()
            raise

    @classmethod
    def create(cls,layout):
        return cls("hqmlt_"+uuid.uuid4().hex,layout,True)

    @classmethod
    def attach(cls,name,layout):
        return cls(name,layout,False)

    def __enter__(self):
        return self

    def __exit__(self,*exc):
        self.stack.close()

    def write(self,kind,serial=0,pos=0,raw=None,decode_ns=0):
        if raw is not None:
            require(type(raw) is bytes and len(raw)==self.size,"Image IPC tronquée")
            self.memory.buf[HEADER.size:HEADER.size+self.size]=raw
        self.memory.buf[:HEADER.size]=packet(kind,serial,pos,len(raw) if raw is not None else 0,decode_ns)

    def write_update(self,serial,updates):
        raw=json.dumps(updates,separators=(",",":"),ensure_ascii=True).encode("ascii")
        require(0<len(raw)<=MAX_UPDATE,"Message de transformation hors limites")
        self.memory.buf[HEADER.size:HEADER.size+len(raw)]=raw
        self.memory.buf[:HEADER.size]=packet(UPDATE,serial,0,len(raw),0)

    def write_preview(self,serial,pos,override):
        raw=json.dumps(override,separators=(",",":"),ensure_ascii=True).encode("ascii")
        require(0<len(raw)<=MAX_UPDATE,"Message de geste hors limites")
        self.memory.buf[HEADER.size:HEADER.size+len(raw)]=raw
        self.memory.buf[:HEADER.size]=packet(PREVIEW,serial,pos,len(raw),0)

    def read_update(self,size):
        require(0<size<=MAX_UPDATE,"Message de transformation hors limites")
        return json.loads(bytes(self.memory.buf[HEADER.size:HEADER.size+size]))

    def header(self):
        return unpack(bytes(self.memory.buf[:HEADER.size]))

    def pixels(self):
        return bytes(self.memory.buf[HEADER.size:HEADER.size+self.size])


def serve(graph,channel):
    from .project_player import SESSION_SECONDS
    channel.write(READY)
    channel.reply.signal()
    deadline=time.monotonic()+SESSION_SECONDS+60
    last=0
    while time.monotonic()<deadline:
        if not channel.request.wait(250):
            continue
        kind,serial,pos,size,decode_ns=channel.header()
        if kind==UPDATE:
            require(serial>last and pos==0 and decode_ns==0 and graph.layout.get("dynamic"),"Transformation IPC invalide")
            graph.apply_updates(channel.read_update(size))
            last=serial
            channel.write(UPDATED,serial)
            channel.reply.signal()
            continue
        if kind==PREVIEW:
            require(serial>last and decode_ns==0,"Demande de geste IPC invalide")
            override=channel.read_update(size)
            start=time.monotonic_ns()
            raw=graph.preview(pos,override)
            decode=time.monotonic_ns()-start
            last=serial
            channel.write(PREVIEW_RESULT,serial,pos,raw,decode)
            channel.reply.signal()
            continue
        require(kind==REQUEST and serial>last and size==0 and decode_ns==0
                and 0<=pos<graph.layout["total"],"Demande mémoire MLT invalide")
        last=serial
        start=time.monotonic_ns()
        raw=graph.frame(pos)
        decode=time.monotonic_ns()-start
        channel.write(RESULT,serial,pos,raw,decode)
        channel.reply.signal()


def exchange(proc,channel,layout,box,check_revision,pcm=None):
    from .project_player import FRAME_TIMEOUT,SESSION_SECONDS,RECHECK_SECONDS
    def wait_reply(deadline):
        while not box.stop.is_set():
            require(proc.poll() is None,"Processus MLT arrêté")
            require(time.monotonic()<deadline,"Réponse mémoire MLT trop longue")
            if channel.reply.wait(WAIT_MS):
                return not box.stop.is_set()
        return False

    if not wait_reply(time.monotonic()+30):
        return
    require(channel.header()==(READY,0,0,0,0),"Initialisation mémoire MLT divergente")
    check_revision()
    box.ready(layout,pcm)
    expires=time.monotonic()+SESSION_SECONDS
    next_check=time.monotonic()+RECHECK_SECONDS
    while not box.stop.is_set():
        now=time.monotonic()
        require(now<expires,"Session de lecture terminée : rouvre le moniteur")
        require(proc.poll() is None,"Processus MLT arrêté")
        if now>=next_check:
            check_revision()
            next_check=time.monotonic()+RECHECK_SECONDS
        with box.changed:
            update=box.update
            preview,box.preview_pending=box.preview_pending,None
            request,box.pending=box.pending,None
            if request is None and update is None and preview is None:
                box.changed.wait(timeout=.05)
                continue
        if update is not None:
            serial,values=update
            channel.write_update(serial,values)
            channel.request.signal()
            if not wait_reply(time.monotonic()+FRAME_TIMEOUT):
                return
            require(channel.header()==(UPDATED,serial,0,0,0),"Accusé de transformation IPC divergent")
            check_revision()
            box.updated(serial)
            continue
        if preview is not None:
            _,serial,pos,override=preview
        else:
            _,serial,pos=request
        start=time.monotonic_ns()
        if preview is not None:
            channel.write_preview(serial,pos,override)
        else:
            channel.write(REQUEST,serial,pos)
        channel.request.signal()
        if not wait_reply(time.monotonic()+FRAME_TIMEOUT):
            return
        kind,actual_serial,actual_pos,size,decode_ns=channel.header()
        require(kind==(PREVIEW_RESULT if preview is not None else RESULT) and actual_serial==serial and actual_pos==pos
                and size==channel.size,"Réponse mémoire MLT divergente")
        raw=channel.pixels()
        elapsed=time.monotonic_ns()-start
        require(decode_ns<=elapsed,"Horloge de décodage divergente")
        if time.monotonic()>=next_check:
            check_revision()
            next_check=time.monotonic()+RECHECK_SECONDS
        timing=(decode_ns//1000,(elapsed-decode_ns)//1000)
        if preview is not None:
            box.deliver_preview(preview,raw,timing)
        else:
            box.deliver(request,raw,timing)
