"""Unique adaptateur HTTP propriétaire B2 ; aucun transport ni store créé."""
from contextlib import closing
from pathlib import Path
import sqlite3

from .models import fields, require, StudioError
from .api import body
from .repository import Store
from .security import checked
from .creative_draft import save_creative_draft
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
        with module_access(cfg):
            root=checked(Path(cfg.data_dir),"dir")
            studio=checked(root/"studio-arrangement","dir")
            cloud=checked(root/"multimedia","dir")
            projects=checked(studio/"projects.sqlite3","file")
            jobs=checked(cloud/"jobs.sqlite3","file")
            require(projects.is_file() and jobs.is_file() and
                    checked(studio/"assets","dir").is_dir() and checked(studio/"staging","dir").is_dir(),
                    "Stores existants requis")
            # Refus des schémas non qualifiés avant constructeurs.
            for path,version in ((projects,2),(jobs,3)):
                with closing(_open(path)) as conn:
                    require(conn.execute("PRAGMA user_version").fetchone()[0]==version,
                            "Version de store non qualifiée")
            result=save_creative_draft(cfg,Store(cfg),db,Repository(jobs),data["project_id"],
                        expected_revision=data["expected_revision"],document=data["document"],
                        sources=data["sources"],session=auth.cookie_value(handler.headers),
                        confirmed=data["confirmed"])
        return handler._send(200,{"project":result,"rights_granted":False,"render_allowed":False})
    except StudioError as exc:
        return handler._send(exc.status,{"error":str(exc)})
    except (Conflict,InvalidRequest,CoordinationError,MaintenanceBusy,sqlite3.Error,OSError):
        return handler._send(409,{"error":"Brouillon Creative refusé"})
