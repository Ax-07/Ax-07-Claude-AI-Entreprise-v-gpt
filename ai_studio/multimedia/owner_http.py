"""Port financier propriétaire B7, réutilise le contrat natif sans transport.

Les routes communes Host/session/CSRF/Sec-Fetch-Site ont déjà été vérifiées.
Aucun reserve/submit/approve/download/activation de fournisseur exposé.
"""
from contextlib import closing
from pathlib import Path
import re
import sqlite3

from .contracts import CloudError, Conflict, InvalidRequest, PaidDisabled
from .creative import Creative, JOB_ID
from .finance_owner import dispatch
from .. import auth
from ..module_maintenance import module_access, CoordinationError
from ..module_coordination import _open
from ..process_lock import MaintenanceBusy
from ..studio.api import body
from ..studio.models import StudioError
from ..studio.security import checked


def handle(handler,cfg,db,parts):
    if handler.headers.get("Origin") != "http://"+str(handler.headers.get("Host")):
        return handler._send(403,{"error":"finance_origin_required"})
    try:
        handler.connection.settimeout(30)
        value=body(handler,strict=True)
        session=auth.cookie_value(handler.headers)
        if not auth.valid(cfg,session):
            raise Conflict("owner_session_required")
        jobs=parts==["creative","jobs"]
        finance=len(parts)==4 and parts[:2]==["creative","finance"]
        if not (jobs or finance):
            raise InvalidRequest("invalid_finance_action")
        if jobs and value.get("provider")!="runway":
            raise PaidDisabled("paid_generation_disabled")
        if finance and (not JOB_ID.fullmatch(parts[2]) or parts[3] not in
                        {"prepare","authorize","revoke","view","status","reconcile"}):
            raise InvalidRequest("invalid_finance_action")
        with module_access(cfg):
            root=checked(Path(cfg.data_dir),"dir")
            cloud=checked(root/"multimedia","dir")
            store=checked(cloud/"jobs.sqlite3","file")
            if not store.is_file():
                raise Conflict("cloud_storage_recovery_required")
            # Refus des stores perdus ou non qualifiés avant constructeur.
            for suffix in ("-wal","-shm","-journal"):
                checked(Path(str(store)+suffix),"file")
            with closing(_open(store)) as conn:
                if conn.execute("PRAGMA user_version").fetchone()[0]!=3:
                    raise Conflict("unsupported_schema")
            if not auth.valid(cfg,session):
                raise Conflict("owner_session_required")
            if jobs:
                result=Creative(cfg,db).create(value)
            else:
                result=dispatch(cfg,db,session,parts[2],parts[3],value)
        return handler._send(200,result)
    except StudioError as exc:
        return handler._send(exc.status,{"error":"invalid_json"})
    except CloudError as exc:
        code=str(exc)
        if not re.fullmatch(r"[a-z0-9_]{1,64}",code):
            code="financial_operation_refused"
        return handler._send(403 if isinstance(exc,PaidDisabled) else
                             409 if isinstance(exc,Conflict) else 400,{"error":code})
    except (CoordinationError,MaintenanceBusy,sqlite3.Error,OSError,RuntimeError,ValueError,TypeError,KeyError):
        return handler._send(409,{"error":"financial_operation_refused"})
