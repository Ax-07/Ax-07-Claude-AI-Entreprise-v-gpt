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


def page(session,offset=0,*,locate=None):
    integer(offset,0,MAX_OFFSET)
    query={"offset":offset}
    if locate is not None:
        query["locate"]=ident(locate)
    data=_read(session,PREFIX+"/native-library?"+urlencode(query))
    fields(data,("schema","offset","more","assets"))
    require(type(data["schema"]) is int and data["schema"]==1 and
            (integer(data["offset"],0,MAX_OFFSET)==offset if locate is None
             else integer(data["offset"],0,MAX_OFFSET)%PAGE==0) and type(data["more"]) is bool,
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
    require(locate is None or locate in seen,"Média importé absent du catalogue retourné")
    return data


def _identity(st):
    return st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns


def _same_open_file(path_stat,handle_stat):
    """Windows : stat/lstat et fstat peuvent exposer des métadonnées différentes.

    Comparer l'identité si les deux sources la fournissent. Les comparaisons
    de temps sont effectuées séparément sur le même chemin et le même handle.
    """
    if not stat.S_ISREG(handle_stat.st_mode) or path_stat.st_size!=handle_stat.st_size:
        return False
    if path_stat.st_ino and handle_stat.st_ino:
        return os.path.samestat(path_stat,handle_stat)
    return True


# Uniquement des diagnostics métier connus, jamais du texte HTTP arbitraire.
IMPORT_ERRORS={
    "FFprobe introuvable","Média illisible ou incompatible","Flux média absent",
    "Codec inconnu","Dimensions invalides","Durée invalide","Image invalide",
    "Nombre de flux invalide","Métadonnées trop volumineuses","Nom de fichier interdit",
    "Format non autorisé","Taille de média hors limites","Quota physique de stockage atteint",
    "Quota de la médiathèque atteint","Import interrompu","Import ou sauvegarde déjà en cours",
    "Média stocké manquant ou altéré","Lien de stockage interdit","Fichier de stockage invalide",
    "Répertoire de stockage invalide","Collision de stockage","Requête trop volumineuse",
    "Requête interrompue ou trop lente","Stockage temporairement indisponible ; réessayer",
    "Taille de requête invalide","Fichier binaire attendu","Requête vide",
}


def _upload_error(status,raw):
    if status in (401,403):
        return "Session ou origine refusée : reconnecte le Studio."
    if len(raw)<=MAX_REPLY:
        try:
            data=json.loads(raw,object_pairs_hook=_pairs,parse_constant=_constant)
            message=data.get("error") if isinstance(data,dict) else None
            if isinstance(message,str) and message in IMPORT_ERRORS:
                return f"Import refusé (HTTP {status}) : {message}."
        except (ValueError,TypeError,RecursionError):
            pass
    if status in (400,408,413,409):
        return f"Import refusé (HTTP {status}) : format, taille, quota ou état du fichier incompatible."
    return f"Import non confirmé (HTTP {status}) : actualise la médiathèque avant de réessayer."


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
                opened=os.fstat(source.fileno())
                # Après ouverture (hydratation éventuelle OneDrive), établir
                # des références indépendantes pour le chemin et le handle.
                current=path.lstat()
                require(stat.S_ISREG(current.st_mode) and _same_open_file(current,opened),
                        "Fichier local modifié ou indisponible")
                require(opened.st_size==size,"Taille du fichier local modifiée")
                remaining=size
                while remaining:
                    require(time.monotonic()<deadline,"Préparation du fichier trop longue")
                    chunk=source.read(min(CHUNK,remaining))
                    require(bool(chunk),"Fichier local tronqué")
                    digest.update(chunk)
                    copy.write(chunk)
                    remaining-=len(chunk)
                require(not source.read(1) and _identity(os.fstat(source.fileno()))==_identity(opened)
                        and _identity(path.lstat())==_identity(current),"Fichier local modifié pendant la copie")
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
            if response.status!=200:
                raise TransportError(_upload_error(response.status,raw))
            if (len(raw)>MAX_REPLY or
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
