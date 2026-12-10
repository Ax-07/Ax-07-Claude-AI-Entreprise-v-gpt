"""08A.2.1 : copies temporaires contrôlées avant tout décodage.

Aucune clé fournisseur, aucun accès au profil, aucun nom distant utilisé
comme chemin. Une copie est exploitable seulement dans le contexte ouvert
et après relecture du manifeste de la révision.
"""
from contextlib import contextmanager
import hashlib
import http.client
from pathlib import Path
import re
import tempfile
import time

from .agent_local_transport import TransportError
from .models import fields, ident, integer, require
from .project_local_transport import PREFIX, _read, _snapshot

# Contrat fermé indépendant de la plate-forme et des codecs installés.
MIME = {".mp4":"video/mp4",".mov":"video/quicktime",".webm":"video/webm",
        ".mkv":"video/x-matroska",".wav":"audio/wav",".mp3":"audio/mpeg",
        ".flac":"audio/flac",".png":"image/png",".jpg":"image/jpeg",".jpeg":"image/jpeg"}
KINDS = {s: m.split("/")[0] for s,m in MIME.items()}
MAX_BYTES = 256*1024*1024
MAX_BUNDLE = 512*1024*1024
MAX_MEDIA = 32
CHUNK = 128*1024
DEADLINE = 180


def manifest(session,snapshot):
    pid=ident(snapshot["id"])
    _snapshot(snapshot,pid)
    rev=integer(snapshot["revision"],1,2**63-1)
    data=_read(session,f"{PREFIX}/{pid}/media?revision={rev}")
    fields(data,("schema","id","revision","media"))
    require(type(data["schema"]) is int and data["schema"]==1 and data["id"]==pid
            and integer(data["revision"],1,2**63-1)==rev,"Manifeste divergent")
    used={c["asset_id"] for t in snapshot["document"]["tracks"] for c in t["clips"]
          if c["asset_id"] is not None}
    rows=data["media"]
    require(isinstance(rows,dict) and set(rows)==used,"Médias de la révision divergents")
    require(len(rows)<=MAX_MEDIA,"Préparation limitée à 32 médias")
    for aid,row in rows.items():
        ident(aid)
        fields(row,("sha256","size","suffix"))
        require(isinstance(row["sha256"],str) and re.fullmatch(r"[a-f0-9]{64}",row["sha256"]),
                "Empreinte invalide")
        require(isinstance(row["suffix"],str) and KINDS.get(row["suffix"])==snapshot["assets"][aid]["kind"],
                "Format de média divergent")
        integer(row["size"],1,MAX_BYTES)
    require(sum(row["size"] for row in rows.values())<=MAX_BUNDLE,
            "Préparation limitée à 512 Mio de médias")
    return data


def _check(cancel,deadline):
    if cancel is not None and cancel.is_set():
        raise TransportError("Préparation annulée.")
    if time.monotonic()>=deadline:
        raise TransportError("Délai de préparation dépassé.")


def _download(session, pid, rev, aid, row, folder, cancel, deadline):
    _check(cancel,deadline)
    conn=http.client.HTTPConnection("127.0.0.1",session.port,timeout=10)
    path=folder/(aid+row["suffix"])
    try:
        conn.request("GET",f"{PREFIX}/{pid}/media/{aid}?revision={rev}",
                     headers={"Cookie":session._cookie,"Accept":MIME[row["suffix"]],"Connection":"close"})
        response=conn.getresponse()
        if response.status!=200:
            raise TransportError("Lecture de média refusée : session, révision ou fichier indisponible.")
        headers=response.headers
        if (headers.get_all("Content-Length")!=[str(row["size"])]
                or headers.get_all("ETag")!=['"'+row["sha256"]+'"']
                or headers.get_all("Content-Type")!=[MIME[row["suffix"]]]
                or headers.get("Transfer-Encoding") is not None
                or headers.get("Content-Encoding") is not None):
            raise TransportError("En-têtes de média divergents.")
        remaining=row["size"]
        digest=hashlib.sha256()
        with path.open("xb") as target:
            while remaining:
                _check(cancel,deadline)
                data=response.read1(min(CHUNK,remaining))
                if not data or len(data)>remaining:
                    raise TransportError("Média tronqué.")
                target.write(data)
                digest.update(data)
                remaining-=len(data)
        _check(cancel,deadline)
        if digest.hexdigest()!=row["sha256"]:
            raise TransportError("Empreinte du média divergente.")
        return path
    except TransportError:
        raise
    except (OSError,http.client.HTTPException,ValueError):
        raise TransportError("Copie temporaire impossible.") from None
    finally:
        conn.close()


@contextmanager
def prepared_media(session,snapshot,*,cancel=None):
    """Le dossier est supprimé à la sortie normale ou sur exception."""
    deadline=time.monotonic()+DEADLINE
    _check(cancel,deadline)
    first=manifest(session,snapshot)
    pid,rev=first["id"],first["revision"]
    with tempfile.TemporaryDirectory(prefix="studio-real-media-") as directory:
        folder=Path(directory)
        paths={}
        for aid,row in sorted(first["media"].items()):
            paths[aid]=_download(session,pid,rev,aid,row,folder,cancel,deadline)
        _check(cancel,deadline)
        if manifest(session,snapshot)!=first:
            raise TransportError("Manifeste modifié pendant la préparation.")
        _check(cancel,deadline)
        yield paths


def verify_media(session,snapshot,cancel=None):
    """Recette sans décodeur : vérifie les fichiers, puis efface les copies."""
    with prepared_media(session,snapshot,cancel=cancel) as paths:
        result={"count":len(paths),"bytes":sum(p.stat().st_size for p in paths.values()),
                "revision":snapshot["revision"]}
    return result
