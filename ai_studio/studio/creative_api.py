"""Unique adaptateur HTTP propriétaire B2 ; aucun transport ni store créé."""
from contextlib import closing,contextmanager
import subprocess
from pathlib import Path
import sqlite3

from .models import fields, require, StudioError
from .api import body
from .repository import Store
from .security import checked
from .creative_draft import save_creative_draft
from .creative_preview import preview_creative,preview_creative_range,RangeRefused
from .creative_owner import execute,recover_consent
from .stream import SLOTS
from ..multimedia.media import MediaError
from ..multimedia.repository import Repository
from ..multimedia.contracts import Conflict, InvalidRequest
from ..module_coordination import _open
from ..module_maintenance import module_access, CoordinationError
from ..process_lock import MaintenanceBusy
from .. import auth


def save(handler,cfg,db):
    # _dispatch a déjà vérifié Host, cookie, en-tête et Sec-Fetch-Site.
    if handler.headers.get("Origin") != "http://"+str(handler.headers.get("Host")):
        return handler._send(403,{"error":"Origine explicite requise"})
    try:
        handler.connection.settimeout(30)
        data=body(handler,strict=True)
        fields(data,("project_id","expected_revision","document","sources","confirmed"))
        require(data["confirmed"] is True,"Confirmation propriétaire requise")
        with existing_stores(cfg) as (store,repo):
            result=save_creative_draft(cfg,store,db,repo,data["project_id"],
                        expected_revision=data["expected_revision"],document=data["document"],
                        sources=data["sources"],session=auth.cookie_value(handler.headers),
                        confirmed=data["confirmed"])
        return handler._send(200,{"project":result,"rights_granted":False,"render_allowed":False})
    except StudioError as exc:
        return handler._send(exc.status,{"error":str(exc)})
    except (Conflict,InvalidRequest,CoordinationError,MaintenanceBusy,sqlite3.Error,OSError):
        return handler._send(409,{"error":"Brouillon Creative refusé"})


@contextmanager
def existing_stores(cfg):
    with module_access(cfg):
        root=checked(Path(cfg.data_dir),"dir")
        studio=checked(root/"studio-arrangement","dir")
        cloud=checked(root/"multimedia","dir")
        projects=checked(studio/"projects.sqlite3","file")
        jobs=checked(cloud/"jobs.sqlite3","file")
        require(projects.is_file() and jobs.is_file() and
                checked(studio/"assets","dir").is_dir() and checked(studio/"staging","dir").is_dir(),
                "Stores existants requis")
        # Contrôler les sidecars avant ouverture, puis les schémas existants.
        for path,version in ((projects,2),(jobs,3)):
            for suffix in ('-wal','-shm','-journal'):
                checked(Path(str(path)+suffix),'file')
            with closing(_open(path)) as conn:
                require(conn.execute("PRAGMA user_version").fetchone()[0]==version,
                        "Version de store non qualifiée")
        yield Store(cfg),Repository(jobs)



def owner(handler,cfg,db,action):
    if handler.headers.get("Origin") != "http://"+str(handler.headers.get("Host")):
        return handler._send(403,{"error":"Origine explicite requise"})
    sent=False
    slot=False
    try:
        handler.connection.settimeout(20)
        data=body(handler,strict=True)
        session=auth.cookie_value(handler.headers)
        if action in ("preview","preview-range"):
            fields(data,("project_id","asset_id","expected_revision","version","sha256","confirmed"))
            if action=="preview-range":
                ranges=handler.headers.get_all("Range") or []
                if len(ranges)!=1:
                    raise RangeRefused("Plage unique explicite requise")
            slot=SLOTS.acquire(blocking=False)
            if not slot:
                return handler._send(503,{"error":"Trop de lectures simultanées"})
            with existing_stores(cfg) as (store,repo):
                ranged=action=="preview-range"
                port=(preview_creative_range(cfg,store,db,repo,session=session,range_value=ranges[0],**data)
                      if ranged else preview_creative(cfg,store,db,repo,session=session,**data))
                with port as result:
                    octets,mime=result[:2]
                    sent=True
                    handler.send_response(206 if ranged else 200)
                    for key,value in (("Content-Type",mime),("Content-Length",str(len(octets))),
                        ("Cache-Control","private, no-store"),("Content-Disposition","inline"),
                        ("X-Content-Type-Options","nosniff"),("X-Frame-Options","DENY"),
                        ("Referrer-Policy","no-referrer"),("Cross-Origin-Resource-Policy","same-origin"),
                        ("Content-Security-Policy","default-src 'none'; sandbox")):
                        handler.send_header(key,value)
                    if ranged:
                        start,end,size=result[2]
                        handler.send_header("Content-Range",f"bytes {start}-{end}/{size}")
                        handler.send_header("Accept-Ranges","bytes")
                    handler.end_headers()
                    handler.wfile.write(octets)
            return
        if action=="recover-consent":
            fields(data,("project_id","job_id"))
            result=recover_consent(cfg,db,data["project_id"],data["job_id"],session)
        elif action=="revoke":
            # Le refus d'accès ou la perte d'un store ne doit jamais empêcher
            # la révocation native d'une référence déjà connue.
            from ..multimedia.source_authorization import revoke_source
            fields(data,("reference","expected_version","confirmed"))
            result=revoke_source(cfg,db,data["reference"],expected_version=data["expected_version"],
                                 session=session,confirmed=data["confirmed"])
        else:
            with existing_stores(cfg) as (store,repo):
                result=execute(cfg,store,db,repo,action,data,session)
        return handler._send(200,result)
    except StudioError as exc:
        if sent:
            handler.close_connection=True
            return
        return handler._send(exc.status,{"error":str(exc)})
    except (Conflict,InvalidRequest,CoordinationError,MaintenanceBusy,sqlite3.Error,OSError,
            MediaError,subprocess.SubprocessError,ValueError,TypeError,KeyError):
        if sent:
            handler.close_connection=True
            return
        return handler._send(409,{"error":"Opération Creative refusée"})
    finally:
        if slot:
            SLOTS.release()
