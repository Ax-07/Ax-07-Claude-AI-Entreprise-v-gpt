"""API propriétaire isolée : appelée exclusivement après les contrôles communs."""
import json
import re
import sqlite3

from .models import StudioError, fields, require
from .repository import Store
from .media import import_stream, import_approved, import_agent_video, MAX_BYTES


def content_length(handler, limit):
    require(not handler.headers.get("Transfer-Encoding"), "Encodage de requête non autorisé")
    values = handler.headers.get_all("Content-Length") or []
    require(len(values) == 1 and re.fullmatch(r"[0-9]{1,10}", values[0]), "Taille de requête invalide")
    n = int(values[0])
    if n > limit:
        error = StudioError("Requête trop volumineuse")
        error.status = 413
        raise error
    require(n > 0, "Requête vide")
    return n


def body(handler,strict=False):
    require(handler.headers.get_content_type() == "application/json", "JSON attendu")
    n = content_length(handler, 100_000)
    raw = handler.rfile.read(n)
    require(len(raw) == n, "Requête interrompue")
    try:
        if strict:
            from .templates.portable import strict_json
            result = strict_json(raw)
        else:
            result = json.loads(raw)
    except (ValueError, RecursionError):
        raise StudioError("JSON invalide") from None
    require(isinstance(result, dict), "Objet JSON attendu")
    return result


def handle(handler, cfg, db, method, parts, q):
    from .cooperation import access
    try:
        with access(cfg):
            return _handle(handler,cfg,db,method,parts,q)
    except StudioError as e:
        return handler._send(e.status,{"error":str(e)})


def _handle(handler, cfg, db, method, parts, q):
    try:
        store = Store(cfg)
        if method == "GET":
            if len(parts)==4 and parts[0]=="native-monitor" and parts[2]=="frame":
                from . import native_monitor
                return native_monitor.serve_frame(handler,store,parts[1],parts[3])
            if len(parts)==4 and parts[0]=="native-monitor" and parts[2]=="audio":
                from . import native_monitor
                return native_monitor.serve_audio(handler,store,parts[1],parts[3])
            if parts==["native-monitor"]:
                from . import native_monitor
                return handler._send(200,native_monitor.status(handler,store))
            if parts==["native-launch"]:
                from .native_launch import capability
                return handler._send(200,capability(handler.server))
            if len(parts)==3 and parts[0]=="native-library" and parts[2]=="license":
                from .native_rights import detail
                return handler._send(200,detail(store,parts[1]))
            if len(parts)==3 and parts[0]=="native-projects" and parts[2]=="rights":
                from .native_rights import project_report
                return handler._send(200,project_report(store,parts[1],q("revision")))
            if parts == ["native-library"]:
                from .native_library import catalog
                return handler._send(200, catalog(store, q("offset"), q("locate")))
            if parts == ["native-projects"]:
                from .native_projects import catalog
                return handler._send(200, catalog(store, q("offset")))
            if len(parts) == 2 and parts[0] == "native-projects":
                from .native_projects import snapshot
                return handler._send(200, snapshot(store, parts[1]))
            if len(parts) == 3 and parts[0] == "native-projects" and parts[2] == "history":
                from .native_projects import history_page
                return handler._send(200, history_page(store,parts[1],q("offset")))
            if len(parts) == 3 and parts[0] == "native-projects" and parts[2] == "media":
                from .native_projects import media_manifest
                return handler._send(200, media_manifest(store, parts[1], q("revision")))
            if len(parts) == 4 and parts[0] == "native-projects" and parts[2] == "media":
                from .native_projects import serve_project_media
                return serve_project_media(handler, store, parts[1], q("revision"), parts[3])
            if parts and parts[0]=="arrangements":
                from .arrangement.api import get
                return get(handler,store,parts)
            if parts and parts[0]=="templates":
                from .templates.api import get
                return get(handler,store,parts,q)
            if len(parts) == 3 and parts[0] == "exports" and parts[2] == "download":
                from .render.download import serve
                return serve(handler, store, parts[1])
            if parts == ["exports"] or (len(parts) == 2 and parts[0] == "exports"):
                from .render.jobs import Queue
                queue = Queue(store)
                return handler._send(200,queue.list(q("project") or None) if len(parts)==1 else queue.get(parts[1]))
            if len(parts) == 3 and parts[0] == "assets" and parts[2] == "stream":
                from .stream import serve
                return serve(handler, store, parts[1])
            if len(parts) == 3 and parts[0] == "assets" and parts[2] == "waveform":
                from .waveform import serve
                return serve(handler,cfg,store,parts[1])
            if len(parts) == 3 and parts[0] == "assets" and parts[2] == "thumbnail":
                from .thumbnail import serve
                tick=q("tick")
                if tick is not None and tick!="":
                    require(isinstance(tick,str) and re.fullmatch(r"[0-9]{1,10}",tick),"Instant de vignette invalide")
                    return serve(handler,cfg,store,parts[1],tick=int(tick))
                return serve(handler, cfg, store, parts[1])
            if len(parts)==3 and parts[0]=="projects" and parts[2]=="audio-envelopes":
                from .automation_persistence import monitor_curves
                revision=q("revision")
                require(isinstance(revision,str) and re.fullmatch(r"[1-9][0-9]{0,15}",revision),"Révision invalide")
                curves=monitor_curves(store,parts[1],int(revision))
                audio={cid:{k:v for k,v in values.items() if k in ("volume","gain_db")}
                       for cid,values in curves.items() if any(k in values for k in ("volume","gain_db"))}
                return handler._send(200,{"project_id":parts[1],"revision":int(revision),"envelopes":audio})
            if len(parts)==4 and parts[0]=="projects" and parts[2]=="automation":
                from .automation_persistence import load
                revision=q("revision")
                require(isinstance(revision,str) and re.fullmatch(r"[1-9][0-9]{0,15}",revision),"Révision invalide")
                return handler._send(200,load(store,parts[1],int(revision),parts[3]))
            if parts == ["projects"]:
                return handler._send(200, store.list())
            if parts == ["assets"]:
                return handler._send(200, store.media_list())
            if len(parts) == 2 and parts[0] == "projects":
                return handler._send(200, store.get(parts[1]))
            if len(parts) == 3 and parts[0] == "projects" and parts[2] == "history":
                return handler._send(200, store.history(parts[1]))
        if method == "POST":
            handler.connection.settimeout(30)
            if parts == ["assets", "upload"]:
                require(handler.headers.get_content_type() == "application/octet-stream", "Fichier binaire attendu")
                length = content_length(handler, MAX_BYTES)
                return handler._send(200, import_stream(cfg, store, handler.rfile, q("name"), length))
            data = body(handler,strict=bool(parts and parts[0] in ("arrangements","native-projects","native-library","native-launch","native-monitor") or len(parts)==4 and parts[0]=="projects" and parts[2]=="automation"))
            if parts and parts[0]=="native-monitor":
                from . import native_monitor
                if len(parts)==3 and parts[2]=="sample":
                    return native_monitor.sample(handler,store,parts[1],data)
                if len(parts)==3 and parts[2]=="preview":
                    return native_monitor.preview(handler,store,parts[1],data)
                return handler._send(202,native_monitor.command(handler,store,parts[1:],data))
            if parts==["native-launch"]:
                from .native_launch import launch
                return handler._send(202,launch(handler,store,data))
            if len(parts)==3 and parts[0]=="native-library" and parts[2]=="license":
                from .native_rights import update
                fields(data,("document","expected","expected_version"))
                return handler._send(200,update(store,parts[1],data["document"],data["expected"],data["expected_version"]))
            if len(parts)==3 and parts[0]=="native-projects" and parts[2]=="save":
                from .native_projects import save
                fields(data,("expected_revision","document"))
                return handler._send(200,save(store,parts[1],data["expected_revision"],data["document"]))
            if parts and parts[0]=="arrangements":
                from .arrangement.api import post
                return post(handler,store,parts,data,cfg)
            if parts and parts[0]=="templates":
                from .templates.api import post
                return post(handler,store,parts,data)
            if parts == ["exports"]:
                from .render.jobs import Queue
                fields(data,("project_id","expected_revision","profile"))
                return handler._send(201,Queue(store).enqueue(data["project_id"],data["expected_revision"],data["profile"]))
            if len(parts)==3 and parts[0]=="exports" and parts[2]=="cancel":
                from .render.jobs import Queue
                fields(data,())
                return handler._send(200,Queue(store).cancel(parts[1]))
            if parts == ["assets", "legacy"]:
                fields(data, ("id",))
                return handler._send(200, import_approved(cfg, store, db, data["id"]))
            if parts == ["assets", "agent-video"]:
                fields(data, ("id",))
                return handler._send(200, import_agent_video(cfg, store, db, data["id"]))
            if len(parts) == 3 and parts[0] == "assets" and parts[2] == "license":
                fields(data, ("document", "expected"))
                return handler._send(200, store.set_license(parts[1], data["document"], data["expected"]))
            if len(parts)==4 and parts[0]=="projects" and parts[2]=="automation":
                from .automation_persistence import save
                fields(data,("expected_revision","expected_version","document"))
                return handler._send(200,save(store,parts[1],data["expected_revision"],parts[3],data["expected_version"],data["document"],history=True))
            if parts == ["projects"]:
                fields(data, ("name", "preset"))
                return handler._send(201, store.create(data["name"], data["preset"]))
            if len(parts) == 3 and parts[0] == "projects":
                pid, op = parts[1:]
                if op == "duplicate":
                    fields(data, ("expected_revision", "name"))
                    return handler._send(201, store.duplicate(pid, data["name"], data["expected_revision"]))
                if op in ("save", "restore"):
                    fields(data, ("expected_revision", "document") if op == "save" else ("expected_revision", "revision"))
                    return handler._send(200, store.change(pid, data["expected_revision"], op,
                                                           data["document"] if op == "save" else data["revision"]))
                if op in ("undo", "redo"):
                    fields(data, ("expected_revision",))
                    return handler._send(200, store.change(pid, data["expected_revision"], op))
        return handler._send(404, {"error": "Route studio inconnue"})
    except StudioError as e:
        return handler._send(e.status, {"error": str(e)})
    except TimeoutError:
        return handler._send(408, {"error": "Requête interrompue ou trop lente"})
    except sqlite3.OperationalError:
        return handler._send(503, {"error": "Stockage temporairement indisponible ; réessayer"})
    except Exception:
        # Ni chemins, ni commandes, ni données du média dans les réponses.
        return handler._send(500, {"error": "Erreur interne du studio"})
