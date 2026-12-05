"""Adaptateur de recette locale de la façade Creative native.

Opt-in du lanceur sur un profil fictif neuf, jamais de transport ni de worker.
Aucun octet média, finance, récupération de soumission active ou rendu exposé.
Les accès média restent exclusivement dans les ports Studio/Creative B2-B8.
"""
import re
import sqlite3
import subprocess

from .contracts import CloudError, Conflict, InvalidRequest, PaidDisabled
from .creative import Creative, JOB_ID
from .media import MediaError
from .. import auth
from ..module_maintenance import CoordinationError
from ..process_lock import MaintenanceBusy
from ..studio.api import body
from ..studio.models import StudioError
from ..studio.creative_api import existing_stores


def _metadata(value):
    # Ne pas laisser l'URL générique historique réapparaître dans une réponse.
    if isinstance(value, dict):
        return {k: _metadata(v) for k,v in value.items() if k != "preview_url"}
    if isinstance(value, list):
        return [_metadata(v) for v in value]
    return value


def handle(handler, cfg, db, method, parts, qs):
    if method == "POST" and handler.headers.get("Origin") != "http://"+str(handler.headers.get("Host")):
        return handler._send(403, {"error":"creative_origin_required"})
    try:
        # Valider la forme AVANT tout constructeur et refuser le port générique
        # preview, les routes finance et la récupération d'un worker actif.
        listing = method == "GET" and parts == []
        history = (method == "GET" and len(parts) == 3 and parts[0] == "jobs"
                   and JOB_ID.fullmatch(parts[1]) and parts[2] == "history")
        simple = method == "POST" and parts in (["settings"], ["estimate"], ["jobs"])
        action = (method == "POST" and len(parts) == 3 and parts[0] == "jobs"
                  and JOB_ID.fullmatch(parts[1]) and parts[2] in
                  {"approve","submit","poll","cancel","resolve","download"})
        if not (listing or history or simple or action):
            return handler._send(404, {"error":"creative_demo_route_refused"})
        if listing:
            offsets = qs.get("offset", ["0"])
            if set(qs)-{"offset"} or len(offsets)!=1 or not re.fullmatch(r"[0-9]{1,6}",offsets[0]):
                raise InvalidRequest("invalid_offset")
            offset = int(offsets[0])
        elif qs:
            raise InvalidRequest("invalid_query")
        handler.connection.settimeout(30)
        value = body(handler, strict=True) if method == "POST" else None
        session = auth.cookie_value(handler.headers)
        with existing_stores(cfg):
            if not auth.valid(cfg, session):
                raise Conflict("owner_session_required")
            creative = Creative(cfg, db)
            if listing:
                result = creative.status(offset)
            elif history:
                result = creative.history(parts[1])
            elif parts == ["settings"]:
                result = creative.settings(value)
            elif parts == ["estimate"]:
                result = creative.estimate(value)
            elif parts == ["jobs"]:
                result = creative.create(value)
            else:
                result = creative.action(parts[1],parts[2],value)
        return handler._send(200, _metadata(result))
    except StudioError as exc:
        return handler._send(exc.status, {"error":"creative_demo_request_refused"})
    except CloudError as exc:
        code = str(exc)
        if not re.fullmatch(r"[a-z0-9_]{1,64}", code):
            code = "creative_demo_operation_refused"
        return handler._send(403 if isinstance(exc,PaidDisabled) else
                             409 if isinstance(exc,Conflict) else 400, {"error":code})
    except (CoordinationError, MaintenanceBusy, sqlite3.Error, OSError, RuntimeError,
            ValueError, TypeError, KeyError, MediaError, subprocess.SubprocessError):
        return handler._send(409, {"error":"creative_demo_operation_refused"})
