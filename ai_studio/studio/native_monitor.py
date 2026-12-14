"""08F.3.2 : contrôle HTTP propriétaire et transfert RGB du lecteur MLT.

Une session par serveur desktop, liée à la session propriétaire et à la
révision. Images RGB et mixage PCM bornés.
"""
import hmac
import importlib.util
import re
from threading import BoundedSemaphore
import shutil
import sys
import time
from threading import Lock, Thread
import uuid

from .. import auth
from . import project_player as player, project_mlt, project_audio
from .models import require, fields, integer, ident, Conflict, StudioError
from .native_projects import monitor_snapshot, media_manifest
from .project_local_transport import ProjectSession
from .proxy_cache import ProxyCache

LOCK=Lock()
FRAME_SLOT=BoundedSemaphore(1)
AUDIO_SLOT=BoundedSemaphore(1)
SAMPLE_TIMEOUT=12


def available(server):
    return bool(getattr(server,"native_monitor_enabled",False) and
                not getattr(server,"native_monitor_shutdown",False) and
                getattr(server,"_business_demo",None) is None and
                sys.platform=="win32" and importlib.util.find_spec("mlt7") is not None and
                shutil.which("ffmpeg") and shutil.which("ffprobe"))


class Monitor:
    def __init__(self,owner,port,snap,cache=None,media=None,automation=None,automation_key=None):
        self.id=uuid.uuid4().hex
        self.owner=owner
        self.project=snap["id"]
        self.revision=snap["revision"]
        self.snapshot=snap
        self.media=media
        self.automation=automation or {}
        self.automation_key=automation_key
        self.box=player.Mailbox(memory=sys.platform=="win32")
        self.target=None
        self.stale=False
        session=ProjectSession(port,f"{auth.cookie_name(port)}={owner}")
        self.thread=Thread(target=player.worker,args=(self.box,lambda cancel:player.project_sources(session,snap,cancel,cache,automation=self.automation)),
                           name="studio-web-monitor")

    def owned(self,owner):
        return isinstance(owner,str) and hmac.compare_digest(self.owner,owner)

    def alive(self):
        return self.thread.is_alive()

    def view(self):
        active=self.alive()
        state,message,layout,result=self.box.view()
        if self.stale:
            state,message="stale","Montage ou automation modifié : prépare une nouvelle session."
        elif self.box.stop.is_set() and active:
            state,message="stopping","Libération des ressources…"
        elif not active and state in ("preparing","ready"):
            state,message="error","Lecteur interrompu."
        info=None if layout is None else {k:layout[k] for k in ("width","height","fps_num","fps_den","total")}
        if info is not None and self.box.memory and layout.get("dynamic"):
            info["preview"]=True
        return {"id":self.id,"project_id":self.project,"revision":self.revision,
                "state":state,"message":message,"layout":info,"target":self.target,
                "delivered":result[2] if state=="ready" and result is not None else None,
                "frame_serial":result[1] if state=="ready" and result is not None else None,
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
            latest,key,curves=monitor_snapshot(store,current.project,
                getattr(current,"automation_key",None),getattr(current,"automation",None))
            if curves!=getattr(current,"automation",{}) or (curves and latest["revision"]!=current.revision):
                current.stale=True
                current.box.stop.set()
            elif latest["revision"]!=current.revision:
                from .project_dynamic import revision_delta
                state,_,layout,_=current.box.view()
                updates=revision_delta(current.snapshot,latest,layout) if layout and state=="ready" else None
                if (updates is not None and current.media is not None and
                        media_manifest(store,current.project,str(latest["revision"]))["media"]==current.media and
                        current.box.queue_update(updates)):
                    current.snapshot=latest
                    current.revision=latest["revision"]
                    current.target=None
                    current.automation_key=key
                else:
                    current.stale=True
                    current.box.stop.set()
            else:
                current.automation_key=key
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
            snap,key,curves=monitor_snapshot(store,pid)
            if snap["revision"]!=rev:
                raise Conflict("Projet modifié : relis le montage")
            require(not snap["document"]["archived"],"Projet archivé")
            require(project_mlt.plan(snap) is not None,"Projet vide : aucune image à lire")
            # Une seule session propriétaire/projet ; rotation ou changement de projet purge le cache.
            scope=getattr(server,"native_proxy_scope",None)
            if scope!=(token,pid):
                previous=getattr(server,"native_proxy_cache",None)
                if previous is not None:
                    previous.close()
                server.native_proxy_cache=ProxyCache()
                server.native_proxy_scope=(token,pid)
            media=media_manifest(store,pid,str(rev))["media"]
            current=Monitor(token,server.server_port,snap,server.native_proxy_cache,media,automation=curves,automation_key=key)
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


def serve_frame(handler,store,sid,serial):
    """Un instantané RGB immuable, jamais un fichier ni une URL du client."""
    ident(sid)
    require(isinstance(serial,str) and re.fullmatch(r"[1-9][0-9]{0,15}",serial),
            "Numéro de décodage invalide")
    number=integer(int(serial),1,2**53-1)
    if ((handler.headers.get("Sec-Fetch-Site") or "same-origin") not in ("same-origin","none")
            or handler.headers.get("Origin") not in (None,"http://"+handler.headers.get("Host",""))):
        return handler._send(403,{"error":"Origine refusée"})
    if not FRAME_SLOT.acquire(blocking=False):
        return handler._send(503,{"error":"Transfert d'image déjà en cours"})
    try:
        with LOCK:
            server=handler.server
            token=owner(handler)
            require(auth.browser_valid(store.cfg,token,server.server_port),"Session propriétaire expirée")
            current=_current(server,store,token)
            require(current is not None and current.id==sid,"Session de lecture inconnue")
            state,_,layout,result=current.box.view()
            if (not available(server) or current.stale or current.box.stop.is_set()
                    or not current.alive() or state!="ready" or result is None
                    or result[1]!=number or result[2]!=current.target):
                raise Conflict("Image non disponible ou remplacée")
            width=integer(layout["width"],1,960)
            height=integer(layout["height"],1,540)
            raw=result[3]
            require(isinstance(raw,bytes) and len(raw)==width*height*3,"Image RGB tronquée")
            metadata=(current.id,current.project,current.revision,result[1],result[2],width,height)
        _send_rgb(handler,raw,metadata)
    finally:
        FRAME_SLOT.release()


def serve_audio(handler,store,sid,revision):
    """Mixage PCM immuable, lié à la capacité et à la révision courante."""
    ident(sid)
    require(isinstance(revision,str) and re.fullmatch(r"[1-9][0-9]{0,15}",revision),
            "Révision audio invalide")
    expected=integer(int(revision),1,2**53-1)
    if ((handler.headers.get("Sec-Fetch-Site") or "same-origin") not in ("same-origin","none")
            or handler.headers.get("Origin") not in (None,"http://"+handler.headers.get("Host",""))):
        return handler._send(403,{"error":"Origine refusée"})
    if not AUDIO_SLOT.acquire(blocking=False):
        return handler._send(503,{"error":"Transfert audio déjà en cours"})
    try:
        with LOCK:
            server=handler.server
            token=owner(handler)
            require(auth.browser_valid(store.cfg,token,server.server_port),"Session propriétaire expirée")
            current=_current(server,store,token)
            require(current is not None and current.id==sid,"Session de lecture inconnue")
            with current.box.lock:
                layout=current.box.layout
                if (not available(server) or current.revision!=expected or current.stale or
                        current.box.stop.is_set() or not current.alive() or current.box.state!="ready"):
                    raise Conflict("Mixage non disponible ou révision modifiée")
                pcm=current.box.pcm
                samples=project_audio.total_samples(layout) if layout.get("audio") else 0
                require(0<=samples*4<=project_audio.MAX_PCM,"Mixage hors limites")
                require((samples==0 and pcm is None) or
                        (samples>0 and isinstance(pcm,bytes) and len(pcm)==samples*4),
                        "Mixage PCM divergent")
            raw=pcm if samples else b""
            metadata=(current.id,current.project,current.revision)
        handler.connection.settimeout(10)
        try:
            handler.send_response(200)
            for k,v in (("Content-Type","application/octet-stream"),
                        ("Content-Length",str(len(raw))),
                        ("Cache-Control","private, no-store"),
                        ("Cross-Origin-Resource-Policy","same-origin"),
                        ("X-Content-Type-Options","nosniff"),
                        ("X-Frame-Options","DENY"),
                        ("Content-Security-Policy","default-src 'none'; sandbox"),
                        ("X-Studio-Session",metadata[0]),("X-Studio-Project",metadata[1]),
                        ("X-Studio-Revision",str(metadata[2])),
                        ("X-Studio-Samples",str(samples)),("X-Studio-Rate","48000"),
                        ("X-Studio-Channels","2"),("X-Studio-PCM","s16le")):
                handler.send_header(k,v)
            handler.end_headers()
            deadline=time.monotonic()+30
            next_check=0
            for offset in range(0,len(raw),65536):
                now=time.monotonic()
                if current.box.stop.is_set() or now>=deadline:
                    handler.close_connection=True
                    return
                if now>=next_check:
                    if not auth.browser_valid(store.cfg,token,server.server_port):
                        handler.close_connection=True
                        return
                    next_check=now+.25
                handler.wfile.write(raw[offset:offset+65536])
        except OSError:
            handler.close_connection=True
    finally:
        AUDIO_SLOT.release()


def _send_rgb(handler,raw,metadata,timing=None,*,preview=False):
    # Hors verrou : un client lent ne bloque ni seek ni fermeture.
    # Le client vérifie les métadonnées et ignore toute réponse devenue obsolète.
    handler.connection.settimeout(10)
    try:
        handler.send_response(200)
        for k,v in (("Content-Type","application/octet-stream"),
                    ("Content-Length",str(len(raw))),
                    ("Cache-Control","private, no-store"),
                    ("Cross-Origin-Resource-Policy","same-origin"),
                    ("X-Content-Type-Options","nosniff"),
                    ("X-Frame-Options","DENY"),
                    ("Content-Security-Policy","default-src 'none'; sandbox"),
                    ("X-Studio-Session",metadata[0]),("X-Studio-Project",metadata[1]),
                    ("X-Studio-Revision",str(metadata[2])),("X-Studio-Serial",str(metadata[3])),
                    ("X-Studio-Position",str(metadata[4])),("X-Studio-Width",str(metadata[5])),
                    ("X-Studio-Height",str(metadata[6]))):
            handler.send_header(k,v)
        if preview:
            handler.send_header("X-Studio-Preview","1")
        if timing is not None:
            for k,v in zip(("X-Studio-Decode-Us","X-Studio-IPC-Us","X-Studio-Server-Us"),timing):
                handler.send_header(k,str(v))
        handler.end_headers()
        handler.wfile.write(raw)
    except OSError:
        handler.close_connection=True


def sample(handler,store,sid,data):
    """Décodage ponctuel + réponse RGB, une seule requête en vol.

    Le verrou de contrôle n'est pas tenu pendant le décodage. Le serial
    est capturé sous verrou ; un seek concurrent invalide cette réponse.
    """
    start_ns=time.monotonic_ns()
    ident(sid)
    fields(data,("position","expected_revision"))
    revision=integer(data["expected_revision"],1,2**53-1)
    if not FRAME_SLOT.acquire(blocking=False):
        return handler._send(503,{"error":"Décodage ou transfert déjà en cours"})
    try:
        server=handler.server
        token=owner(handler)
        with LOCK:
            require(available(server),"Moniteur natif indisponible")
            require(auth.browser_valid(store.cfg,token,server.server_port),"Session propriétaire expirée")
            current=_current(server,store,token)
            require(current is not None and current.id==sid,"Session de lecture inconnue")
            if current.revision!=revision or current.stale:
                raise Conflict("Révision de lecture divergente")
            state,_,layout,_=current.box.view()
            if state!="ready" or not current.alive() or current.box.stop.is_set():
                raise Conflict("Moniteur non prêt")
            pos=integer(data["position"],0,layout["total"]-1)
            epoch=current.box.request(pos,seek=True)
            require(epoch is not None,"Moniteur non prêt")
            with current.box.lock:
                serial=current.box.serial
            current.target=pos
        deadline=time.monotonic()+SAMPLE_TIMEOUT
        while time.monotonic()<deadline:
            with current.box.changed:
                if current.box.stop.is_set() or current.box.state!="ready" or not current.alive():
                    raise Conflict("Décodage interrompu")
                if current.box.epoch!=epoch:
                    raise Conflict("Demande de décodage remplacée")
                result=current.box.result
                if result is not None and result[:3]==(epoch,serial,pos):
                    break
                current.box.changed.wait(timeout=min(.05,max(0,deadline-time.monotonic())))
        else:
            raise Conflict("Décodage non reçu dans le délai")
        with LOCK:
            require(auth.browser_valid(store.cfg,token,server.server_port),"Session propriétaire expirée")
            if _current(server,store,token) is not current or current.stale or current.box.stop.is_set():
                raise Conflict("Session ou révision modifiée")
            state,_,layout,result=current.box.view()
            if state!="ready" or not current.alive() or result is None or result[:3]!=(epoch,serial,pos):
                raise Conflict("Image remplacée")
            width=integer(layout["width"],1,960)
            height=integer(layout["height"],1,540)
            raw=result[3]
            require(isinstance(raw,bytes) and len(raw)==width*height*3,"Image RGB tronquée")
            metadata=(current.id,current.project,current.revision,serial,pos,width,height)
            with current.box.lock:
                timing=current.box.timing if current.box.result is result else None
        if timing is not None:
            timing=(*timing,(time.monotonic_ns()-start_ns)//1000)
        return _send_rgb(handler,raw,metadata,timing)
    finally:
        FRAME_SLOT.release()


def preview(handler,store,sid,data):
    """Read-only gesture frame. No document mutation, no ordinary frame publication."""
    start_ns=time.monotonic_ns()
    ident(sid)
    fields(data,("position","expected_revision","clip","values"))
    revision=integer(data["expected_revision"],1,2**53-1)
    cid=ident(data["clip"])
    if not FRAME_SLOT.acquire(blocking=False):
        return handler._send(503,{"error":"Décodage ou transfert déjà en cours"})
    try:
        server=handler.server
        token=owner(handler)
        with LOCK:
            require(available(server),"Moniteur natif indisponible")
            require(auth.browser_valid(store.cfg,token,server.server_port),"Session propriétaire expirée")
            current=_current(server,store,token)
            require(current is not None and current.id==sid,"Session de lecture inconnue")
            if current.revision!=revision or current.stale:
                raise Conflict("Révision de lecture divergente")
            state,_,layout,_=current.box.view()
            if state!="ready" or not current.alive() or current.box.stop.is_set():
                raise Conflict("Moniteur non prêt")
            require(current.box.memory and layout.get("dynamic"),"Aperçu temporaire indisponible")
            tracks=current.snapshot["document"]["tracks"]
            require(any(not track["locked"] and not track["hidden"] and
                        any(c["id"]==cid for c in track["clips"]) for track in tracks),
                    "Clip verrouillé, masqué ou inconnu")
            pos=integer(data["position"],0,layout["total"]-1)
            serial=current.box.request_preview(pos,{"clip":cid,"values":data["values"]})
            require(serial is not None,"Moniteur non prêt")
            with current.box.lock:
                epoch=current.box.epoch
            current.target=None
        deadline=time.monotonic()+SAMPLE_TIMEOUT
        while time.monotonic()<deadline:
            with current.box.changed:
                if current.box.stop.is_set() or current.box.state!="ready" or not current.alive():
                    raise Conflict("Aperçu interrompu")
                if current.box.epoch!=epoch:
                    raise Conflict("Aperçu remplacé")
                result=current.box.preview_result
                if result is not None and result[:3]==(epoch,serial,pos):
                    break
                current.box.changed.wait(timeout=min(.05,max(0,deadline-time.monotonic())))
        else:
            raise Conflict("Aperçu non reçu dans le délai")
        with LOCK:
            require(auth.browser_valid(store.cfg,token,server.server_port),"Session propriétaire expirée")
            if _current(server,store,token) is not current or current.revision!=revision or current.stale or current.box.stop.is_set():
                raise Conflict("Session ou révision modifiée")
            with current.box.lock:
                if current.box.state!="ready" or not current.alive() or current.box.preview_result is not result or current.box.epoch!=epoch:
                    raise Conflict("Aperçu remplacé")
                raw,timing=result[3:]
                width=integer(layout["width"],1,960)
                height=integer(layout["height"],1,540)
                require(isinstance(raw,bytes) and len(raw)==width*height*3,"Image RGB tronquée")
                metadata=(current.id,current.project,revision,serial,pos,width,height)
        return _send_rgb(handler,raw,metadata,(*timing,(time.monotonic_ns()-start_ns)//1000),preview=True)
    finally:
        FRAME_SLOT.release()


def close_server(server):
    with LOCK:
        server.native_monitor_shutdown=True
        current=getattr(server,"native_monitor",None)
        if current is not None:
            current.box.stop.set()
    # Ne pas tenir le verrou pendant la fin des copies/FFmpeg/MLT.
    if current is not None and current.thread.ident is not None:
        current.thread.join(timeout=45)
    if current is not None and (current.alive() or current.box.unconfirmed):
        raise RuntimeError("Arrêt du moniteur non confirmé ; ne relance pas le moteur avant vérification.")
    cache=getattr(server,"native_proxy_cache",None)
    if cache is not None:
        cache.close()
        server.native_proxy_cache=None
        server.native_proxy_scope=None
