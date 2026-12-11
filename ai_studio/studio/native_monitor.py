"""08F.3.1 : contrôle HTTP propriétaire du lecteur MLT existant.

Une session par serveur desktop, liée à la session propriétaire et à la
révision. Aucune image ni PCM exposés dans ce lot.
"""
import hmac
import importlib.util
import shutil
import sys
from threading import Lock, Thread
import uuid

from .. import auth
from . import project_player as player, project_mlt
from .models import require, fields, integer, ident, Conflict, StudioError
from .native_projects import snapshot
from .project_local_transport import ProjectSession

LOCK=Lock()


def available(server):
    return bool(getattr(server,"native_monitor_enabled",False) and
                not getattr(server,"native_monitor_shutdown",False) and
                getattr(server,"_business_demo",None) is None and
                sys.platform=="win32" and importlib.util.find_spec("mlt7") is not None and
                shutil.which("ffmpeg") and shutil.which("ffprobe"))


class Monitor:
    def __init__(self,owner,port,snap):
        self.id=uuid.uuid4().hex
        self.owner=owner
        self.project=snap["id"]
        self.revision=snap["revision"]
        self.box=player.Mailbox()
        self.target=None
        self.stale=False
        session=ProjectSession(port,f"{auth.cookie_name(port)}={owner}")
        self.thread=Thread(target=player.worker,args=(self.box,lambda cancel:player.project_sources(session,snap,cancel)),
                           name="studio-web-monitor")

    def owned(self,owner):
        return isinstance(owner,str) and hmac.compare_digest(self.owner,owner)

    def alive(self):
        return self.thread.is_alive()

    def view(self):
        active=self.alive()
        state,message,layout,result=self.box.view()
        if self.stale:
            state,message="stale","Révision modifiée : ferme puis prépare une nouvelle session."
        elif self.box.stop.is_set() and active:
            state,message="stopping","Libération des ressources…"
        elif not active and state in ("preparing","ready"):
            state,message="error","Lecteur interrompu."
        info=None if layout is None else {k:layout[k] for k in ("width","height","fps_num","fps_den","total")}
        return {"id":self.id,"project_id":self.project,"revision":self.revision,
                "state":state,"message":message,"layout":info,"target":self.target,
                "delivered":result[2] if state=="ready" and result is not None else None,
                "active":active,"blocked":self.box.unconfirmed}


def owner(handler):
    token=auth.cookie_value(handler.headers,handler.server.server_port)
    require(isinstance(token,str),"Session propriétaire requise")
    return token


def _current(server,store,token):
    current=getattr(server,"native_monitor",None)
    if current is None:
        return None
    if not current.owned(token):
        # Une rotation de session invalide l'ancienne capacité et demande
        # l'arrêt du worker ; aucune information de l'ancien projet n'est rendue.
        current.box.stop.set()
        return None
    if current.alive() and not current.box.stop.is_set():
        try:
            latest=snapshot(store,current.project)
            if latest["revision"]!=current.revision:
                current.stale=True
                current.box.stop.set()
        except StudioError:
            current.stale=True
            current.box.stop.set()
    return current


def _response(server,current):
    previous=getattr(server,"native_monitor",None)
    view=current.view() if current else None
    busy=(view["active"] or view["blocked"]) if view else bool(previous and (previous.alive() or previous.box.unconfirmed))
    return {"schema":1,"enabled":available(server),"busy":busy,"session":view}


def status(handler,store):
    server=handler.server
    with LOCK:
        return _response(server,_current(server,store,owner(handler)))


def command(handler,store,parts,data):
    server=handler.server
    token=owner(handler)
    with LOCK:
        require(available(server),"Moniteur natif indisponible : lance Command HQ Desktop depuis UCRT64.")
        current=_current(server,store,token)
        if parts==["open"]:
            fields(data,("project_id","expected_revision","confirm"))
            pid=ident(data["project_id"])
            rev=integer(data["expected_revision"],1,2**63-1)
            require(data["confirm"] is True,"Confirmation de préparation requise")
            old=getattr(server,"native_monitor",None)
            if old and (old.alive() or old.box.unconfirmed):
                raise Conflict("Un moniteur est déjà actif ou son arrêt n'est pas confirmé.")
            snap=snapshot(store,pid)
            if snap["revision"]!=rev:
                raise Conflict("Projet modifié : relis le montage")
            require(not snap["document"]["archived"],"Projet archivé")
            require(project_mlt.plan(snap) is not None,"Projet vide : aucune image à lire")
            current=Monitor(token,server.server_port,snap)
            server.native_monitor=current
            current.thread.start()
        elif len(parts)==2 and parts[1] in ("seek","close"):
            sid=ident(parts[0])
            require(current is not None and current.id==sid,"Session de lecture inconnue")
            if parts[1]=="close":
                fields(data,())
                current.box.stop.set()
            else:
                fields(data,("position",))
                state,_,layout,_=current.box.view()
                if current.stale or current.box.stop.is_set() or state!="ready" or not current.alive():
                    raise Conflict("Moniteur non prêt ou révision modifiée")
                pos=integer(data["position"],0,layout["total"]-1)
                require(current.box.request(pos,seek=True) is not None,"Moniteur non prêt")
                current.target=pos
        else:
            raise StudioError("Commande de moniteur inconnue")
        return _response(server,current)


def close_server(server):
    with LOCK:
        server.native_monitor_shutdown=True
        current=getattr(server,"native_monitor",None)
        if current is None:
            return
        current.box.stop.set()
    # Ne pas tenir le verrou pendant la fin des copies/FFmpeg/MLT.
    if current.thread.ident is not None:
        current.thread.join(timeout=45)
    if current.alive() or current.box.unconfirmed:
        raise RuntimeError("Arrêt du moniteur non confirmé ; ne relance pas le moteur avant vérification.")
