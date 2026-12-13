"""08A.2.4.1 : lecteur MLT muet, protocole local borné et horloge monotone."""
from contextlib import contextmanager
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from threading import Condition, Event, Lock
import time

from . import project_mlt as pm, project_audio as audio
from .models import require, StudioError
from .agent_local_transport import TransportError
from .project_media_transport import manifest, _check
from .project_proxies import prepared_proxies, run
from .render.process import managed_process

POLL=.005
FRAME_TIMEOUT=10
SESSION_SECONDS=1800
RECHECK_SECONDS=5


class Mailbox:
    """Une demande en vol et au plus une demande en attente, sans file croissante."""
    def __init__(self,*,memory=False):
        self.lock=Lock()
        self.changed=Condition(self.lock)
        self.memory=memory
        self.timing=None
        self.stop=Event()
        self.state="preparing"
        self.message=""
        self.layout=None
        self.pending=None
        self.preview_pending=None
        self.preview_result=None
        self.result=None
        self.serial=0
        self.epoch=0
        self.pcm=None
        self.unconfirmed=False
        self.update=None
        self.update_count=0

    def ready(self,layout,pcm=None):
        with self.lock:
            self.layout=layout
            self.pcm=pcm
            self.state="ready"
            self.changed.notify_all()

    def queue_update(self,updates):
        with self.changed:
            if not self.memory or self.state!="ready" or self.stop.is_set() or not self.layout.get("dynamic"):
                return False
            self.epoch+=1
            self.serial+=1
            self.pending=self.result=self.timing=self.preview_pending=self.preview_result=None
            self.update=(self.serial,updates)
            self.state="preparing"
            self.message="Actualisation des transformations…"
            self.changed.notify_all()
            return True

    def updated(self,serial):
        with self.changed:
            require(self.update is not None and self.update[0]==serial,"Accusé de transformation divergent")
            self.update=None
            if not self.stop.is_set():
                self.state="ready"
                self.update_count+=1
                self.message=f"Graphe conservé · {self.update_count} actualisation(s)"
            self.changed.notify_all()

    def request(self,pos,*,seek=False):
        with self.lock:
            if self.state!="ready" or self.stop.is_set():
                return None
            require(type(pos) is int and 0<=pos<self.layout["total"],"Image hors timeline")
            self.preview_pending=self.preview_result=None
            if seek:
                self.epoch+=1
                self.result=self.timing=None
            self.serial+=1
            self.pending=(self.epoch,self.serial,pos)
            self.changed.notify_all()
            return self.epoch

    def request_preview(self,pos,override):
        """One transient request in flight, one replaceable slot, never a saved edit."""
        from .project_dynamic import validate_preview
        with self.changed:
            if not self.memory or self.state!="ready" or self.stop.is_set():
                return None
            cid,values=validate_preview(self.layout,pos,override)
            self.epoch+=1
            self.serial+=1
            self.pending=self.result=self.timing=self.preview_result=None
            self.preview_pending=(self.epoch,self.serial,pos,{"clip":cid,"values":values})
            self.changed.notify_all()
            return self.serial

    def deliver_preview(self,request,raw,timing):
        with self.changed:
            if not self.stop.is_set() and self.state=="ready" and request[0]==self.epoch:
                self.preview_result=(*request[:3],raw,timing)
                self.changed.notify_all()

    def take(self):
        with self.lock:
            request,self.pending=self.pending,None
            return request

    def deliver(self,request,raw,timing=None):
        with self.lock:
            if not self.stop.is_set() and self.state=="ready" and request[0]==self.epoch:
                self.result=(*request,raw)
                self.timing=timing
                self.changed.notify_all()

    def view(self):
        with self.lock:
            return self.state,self.message,self.layout,self.result

    def audio_data(self):
        with self.lock:
            return self.pcm

    def finish(self,state,message=""):
        with self.lock:
            self.state,self.message=state,message
            self.pending=self.result=self.pcm=self.timing=self.update=self.preview_pending=self.preview_result=None
            self.changed.notify_all()


def clock_position(layout,origin,elapsed_ns):
    return min(layout["total"]-1,origin+max(0,elapsed_ns)*layout["fps_num"]//
               (1_000_000_000*layout["fps_den"]))


def publish_json(folder,name,data):
    temporary=folder/(name+".tmp")
    temporary.write_text(json.dumps(data,separators=(",",":")),encoding="utf-8")
    temporary.replace(folder/name)


def read_json(path):
    require(path.stat().st_size<=1024,"Message MLT hors limites")
    return json.loads(path.read_text(encoding="utf-8"))


def serve_frames(graph,folder):
    """Enfant : pas de réseau, ni profil, ni nouvelle commande fournisseur."""
    publish_json(folder,"ready.json",{"schema":1})
    deadline=time.monotonic()+SESSION_SECONDS+60
    while time.monotonic()<deadline:
        request=folder/"request.json"
        if not request.exists():
            time.sleep(POLL)
            continue
        data=read_json(request)
        request.unlink()
        require(isinstance(data,dict) and set(data)=={"serial","pos"} and
                type(data["serial"]) is int and data["serial"]>0,"Demande MLT invalide")
        raw=graph.frame(data["pos"])
        temp=folder/"frame.tmp"
        temp.write_bytes(raw)
        temp.replace(folder/"frame.rgb")
        publish_json(folder,"done.json",data)


def exchange(proc,folder,layout,box,check_revision,pcm=None):
    """Parent : contrôle du protocole et de la révision, un seul décodage à la fois."""
    ready=folder/"ready.json"
    deadline=time.monotonic()+30
    while not ready.exists():
        if box.stop.is_set():
            return
        require(proc.poll() is None,"Processus MLT arrêté")
        require(time.monotonic()<deadline,"Initialisation MLT trop longue")
        box.stop.wait(POLL)
    require(read_json(ready)=={"schema":1},"Protocole MLT divergent")
    ready.unlink()
    if box.stop.is_set():
        return
    check_revision()
    box.ready(layout,pcm)
    expires=time.monotonic()+SESSION_SECONDS
    next_check=time.monotonic()+RECHECK_SECONDS
    pending=None
    frame_deadline=0
    size=layout["width"]*layout["height"]*3
    while not box.stop.is_set():
        now=time.monotonic()
        require(now<expires,"Session de lecture terminée : rouvre le moniteur")
        require(proc.poll() is None,"Processus MLT arrêté")
        if now>=next_check:
            check_revision()
            next_check=time.monotonic()+RECHECK_SECONDS
        if pending is None:
            pending=box.take()
            if pending is not None:
                _,serial,pos=pending
                publish_json(folder,"request.json",{"serial":serial,"pos":pos})
                frame_deadline=time.monotonic()+FRAME_TIMEOUT
        if pending is not None:
            done=folder/"done.json"
            if done.exists():
                _,serial,pos=pending
                require(read_json(done)=={"serial":serial,"pos":pos},"Réponse MLT divergente")
                path=folder/"frame.rgb"
                require(path.is_file() and path.stat().st_size==size,"Image MLT tronquée")
                raw=path.read_bytes()
                require(len(raw)==size,"Image MLT tronquée")
                path.unlink()
                done.unlink()
                box.deliver(pending,raw)
                pending=None
            else:
                require(time.monotonic()<frame_deadline,"Décodage MLT trop long")
        box.stop.wait(POLL)


@contextmanager
def project_sources(session,snapshot,cancel,cache=None,*,automation=None):
    layout=pm.plan(snapshot)
    require(layout is not None,"Projet vide : aucune image à lire")
    first=manifest(session,snapshot)
    def recheck():
        if layout.get("dynamic"):
            # Revalider l’autorisation et les médias de la révision courante.
            from .project_dynamic import revision_delta
            latest=session.project(snapshot["id"])
            require(revision_delta(snapshot,latest,layout) is not None and
                    manifest(session,latest)["media"]==first["media"],"Projet modifié : rouvre le moniteur")
        else:
            require(manifest(session,snapshot)==first,"Projet modifié : rouvre le moniteur")
    with prepared_proxies(session,snapshot,cancel=cancel,cache=cache) as proxies:
        pm.validate_sources(layout,proxies)
        from .project_dynamic import prepare_layout
        visual={cid:curves for cid,curves in (automation or {}).items()
                if any(k in curves for k in ("x","y","scale","opacity"))}
        if not prepare_layout(layout,snapshot,proxies,cancel,time.monotonic()+120,automation=visual):
            require(not visual,"Composition animée non qualifiée pour ce montage")
            pm.prepare_visual(layout,proxies,cancel,time.monotonic()+120)
        root=next(iter(proxies.values()))["path"].parent
        require(all(p["path"].parent==root for p in proxies.values()),"Dossier proxy divergent")
        layout["audio"]=audio.audio_plan(snapshot,proxies,automation=automation)
        yield layout,root,recheck


@contextmanager
def demo_sources(cancel):
    """Recette synthétique indépendante du serveur et de ses données."""
    ffmpeg=shutil.which("ffmpeg")
    require(ffmpeg,"FFmpeg requis")
    with tempfile.TemporaryDirectory(prefix="studio-player-demo-") as directory:
        root=Path(directory)
        deadline=time.monotonic()+90
        for aid,color in (("a"*32,"red"),("b"*32,"blue")):
            target=root/(aid+".mp4")
            run([ffmpeg,"-nostdin","-v","error","-n","-f","lavfi","-i",
                 f"color=c={color}:s=320x180:r=25:d=3,drawbox=x=10:y=10:w=30:h=30:color=white:t=fill",
                 "-an","-c:v","libx264","-g","1","-threads","1","-pix_fmt","yuv420p",str(target)],
                cancel,deadline,target=target,limit=32*1024*1024)
        for aid,freq in (("c"*32,440),("d"*32,880)):
            target=root/(aid+".wav")
            run([ffmpeg,"-nostdin","-v","error","-n","-f","lavfi","-i",
                 f"sine=frequency={freq}:sample_rate=48000:duration=3",
                 "-ac","2","-c:a","pcm_s16le",str(target)],cancel,deadline,target=target,limit=1024*1024)
        yield {"width":320,"height":180,"fps_num":25,"fps_den":1,"total":150,"segments":[
            {"asset_id":"a"*32,"start":5,"source_in":10,"duration":50},
            {"asset_id":"b"*32,"start":75,"source_in":5,"duration":50}],
            "audio":[{"asset_id":"c"*32,"kind":"audio","start":9600,"source_in":19200,"duration":96000},
                     {"asset_id":"d"*32,"kind":"audio","start":144000,"source_in":9600,"duration":96000},
                     {"asset_id":"c"*32,"kind":"audio","start":168000,"source_in":0,"duration":48000}]},root,lambda:None


def worker(box,sources):
    """Toute la durée de vie du processus et des fichiers appartient au worker."""
    try:
        require(importlib.util.find_spec("mlt7") is not None,"MLT 7 requis dans le Python UCRT64")
        with sources(box.stop) as (layout,root,recheck), tempfile.TemporaryDirectory(prefix="studio-player-") as directory:
            folder=Path(directory)
            deadline=time.monotonic()+90
            _check(box.stop,deadline)
            pm.prepare_black(layout,folder,box.stop,deadline)
            with tempfile.TemporaryDirectory(prefix="studio-pcm-",dir=folder) as audio_dir:
                pcm=audio.mix(layout,root,Path(audio_dir),box.stop,time.monotonic()+120)
            (folder/"plan.json").write_text(json.dumps(layout),encoding="utf-8")
            script=Path(__file__).resolve().parents[2]/"outils"/"parcours"/"studio_real_player.py"
            if box.memory:
                from . import player_memory
                with player_memory.Channel.create(layout) as channel:
                    with managed_process([sys.executable,"-I",str(script),"--serve-memory",
                                          str(folder),str(root),channel.name],
                                         subprocess.DEVNULL,subprocess.DEVNULL) as proc:
                        player_memory.exchange(proc,channel,layout,box,recheck,pcm)
            else:
                with managed_process([sys.executable,"-I",str(script),"--serve",str(folder),str(root)],
                                     subprocess.DEVNULL,subprocess.DEVNULL) as proc:
                    exchange(proc,folder,layout,box,recheck,pcm)
        box.finish("closed")
    except Exception as exc:
        # Ne pas afficher les chemins de fichiers, les arguments du processus ni les secrets.
        from .render.process import ProcessUnconfirmed
        if isinstance(exc,ProcessUnconfirmed):
            with box.lock:
                box.unconfirmed=True
            box.finish("error","Arrêt du moteur non confirmé ; ne relance pas le moniteur.")
        elif box.stop.is_set():
            box.finish("closed")
        else:
            box.finish("error",str(exc) if isinstance(exc,(StudioError,TransportError))
                       else "Lecture MLT interrompue ; résultat non confirmé.")
