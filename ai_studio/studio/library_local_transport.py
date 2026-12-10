"""08B.1 : catalogue et import explicite par le port propriétaire existant."""
from contextlib import contextmanager
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import stat
import tempfile
import time
from urllib.parse import urlencode

from .agent_local_transport import TransportError
from .media import filename, MAX_BYTES
from .models import fields, ident, integer, label, require, MAX_TIME
from .native_projects import PAGE, MAX_OFFSET
from .project_local_transport import _read, _pairs, _constant
from .repository import LICENSE_STATES, license_document

PREFIX="/api/studio-edit"
KEYS=("id","sha256","filename","size","kind","duration_ticks","width","height","codec","created")
CHUNK=1024*1024
MAX_REPLY=16384


def _asset(row):
    ident(row["id"])
    require(isinstance(row["sha256"],str) and re.fullmatch(r"[a-f0-9]{64}",row["sha256"]),
            "Empreinte invalide")
    filename(row["filename"])
    integer(row["size"],1,MAX_BYTES)
    kind=row["kind"]
    require(kind in ("video","audio","image"),"Type de média invalide")
    duration=integer(row["duration_ticks"],0,MAX_TIME)
    require((duration==0)==(kind=="image"),"Durée de média invalide")
    if kind!="audio":
        integer(row["width"],1,8192)
        integer(row["height"],1,8192)
    else:
        require(row["width"] is None and row["height"] is None,"Dimensions audio divergentes")
    require(isinstance(row["codec"],str) and re.fullmatch(r"[a-zA-Z0-9_]{1,64}",row["codec"]),
            "Codec invalide")
    label(row["created"],100)
    return row


def page(session,offset=0):
    integer(offset,0,MAX_OFFSET)
    data=_read(session,PREFIX+"/native-library?offset="+str(offset))
    fields(data,("schema","offset","more","assets"))
    require(type(data["schema"]) is int and data["schema"]==1 and
            integer(data["offset"],0,MAX_OFFSET)==offset and type(data["more"]) is bool,
            "Page de médiathèque divergente")
    rows=data["assets"]
    require(isinstance(rows,list) and len(rows)<=PAGE,"Catalogue de médias hors limites")
    seen=set()
    for row in rows:
        fields(row,(*KEYS,"license_status","creative_reserved"))
        _asset(row)
        require(row["id"] not in seen and row["license_status"] in LICENSE_STATES and
                type(row["creative_reserved"]) is bool,"Média dupliqué ou licence invalide")
        seen.add(row["id"])
    return data


def _identity(st):
    return st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns


@contextmanager
def local_copy(path):
    """Fige les octets avant le POST ; refuse les fichiers spéciaux et changements détectés."""
    path=Path(path)
    name,_=filename(path.name)
    digest=hashlib.sha256()
    deadline=time.monotonic()+120
    with tempfile.TemporaryFile() as copy:
        try:
            before=path.lstat()
            require(stat.S_ISREG(before.st_mode),"Fichier local ordinaire requis")
            size=integer(before.st_size,1,MAX_BYTES)
            with path.open("rb") as source:
                require(_identity(os.fstat(source.fileno()))==_identity(before),"Fichier local modifié")
                remaining=size
                while remaining:
                    require(time.monotonic()<deadline,"Préparation du fichier trop longue")
                    chunk=source.read(min(CHUNK,remaining))
                    require(bool(chunk),"Fichier local tronqué")
                    digest.update(chunk)
                    copy.write(chunk)
                    remaining-=len(chunk)
                require(not source.read(1) and _identity(os.fstat(source.fileno()))==_identity(before)
                        and _identity(path.lstat())==_identity(before),"Fichier local modifié")
            copy.seek(0)
        except OSError:
            raise TransportError("Lecture du fichier local impossible.") from None
        yield name,size,digest.hexdigest(),copy


def upload(session,path,*,confirmed=False):
    require(confirmed is True,"Confirmation explicite d'import requise")
    with local_copy(path) as (name,size,sha,copy):
        conn=http.client.HTTPConnection("127.0.0.1",session.port,timeout=60)
        try:
            # Aucun chemin ni jeton dans le corps : seuls le nom de base et les octets.
            conn.request("POST",PREFIX+"/assets/upload?"+urlencode({"name":name}),body=copy,
                         headers={"Cookie":session._cookie,"Origin":f"http://127.0.0.1:{session.port}",
                                  "X-AI-Studio":"1","Content-Type":"application/octet-stream",
                                  "Content-Length":str(size),"Accept":"application/json","Connection":"close"})
            response=conn.getresponse()
            raw=response.read(MAX_REPLY+1)
            if response.status in (401,403):
                raise TransportError("Session ou origine refusée : reconnecte le Studio.")
            if response.status in (400,408,413,409):
                raise TransportError("Import refusé : format, taille, quota ou état du fichier incompatible.")
            if (response.status!=200 or len(raw)>MAX_REPLY or
                    not (response.getheader("Content-Type") or "").startswith("application/json")):
                raise TransportError("Import non confirmé : actualise la médiathèque avant de réessayer.")
            try:
                row=json.loads(raw,object_pairs_hook=_pairs,parse_constant=_constant)
                fields(row,(*KEYS,"license"))
                _asset(row)
                license_document(row["license"])
                require(row["sha256"]==sha and row["size"]==size,"Identité du média divergente")
            except (ValueError,TypeError,KeyError,RecursionError):
                raise TransportError("Import non confirmé : réponse divergente. Actualise la médiathèque.") from None
            return {k:row[k] for k in KEYS}|{"license_status":row["license"]["status"]}
        except (OSError,http.client.HTTPException):
            raise TransportError("Import non confirmé : actualise la médiathèque avant de réessayer.") from None
        finally:
            conn.close()
