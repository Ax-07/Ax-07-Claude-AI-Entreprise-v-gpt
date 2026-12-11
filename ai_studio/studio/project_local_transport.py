"""Client natif de consultation : GET fermé, aucun accès au profil ou fournisseur."""
from dataclasses import dataclass, field
import http.client
import json

from .agent_local_transport import open_owner_session, TransportError, TOKEN
import re
from .models import ident, integer, label, require, validate, fields, MAX_TIME
from .native_projects import PAGE, MAX_OFFSET

PREFIX = "/api/studio-edit/native-projects"
MAX_RESPONSE = 1024*1024


def _pairs(pairs):
    result = {}
    for key,value in pairs:
        require(key not in result,"Champ dupliqué")
        result[key] = value
    return result


def _constant(_):
    raise ValueError("Nombre invalide")


def _read(session, path):
    conn = http.client.HTTPConnection("127.0.0.1",session.port,timeout=10)
    try:
        conn.request("GET",path,headers={"Cookie":session._cookie,"Accept":"application/json","Connection":"close"})
        response = conn.getresponse()
        raw = response.read(MAX_RESPONSE+1)
        if response.status in (401,403):
            raise TransportError("Session refusée ou mode individuel actif. Utilise le serveur normal.")
        if response.status == 404:
            raise TransportError("Projet introuvable ou serveur à mettre à jour.")
        if response.status == 409:
            raise TransportError("Projet modifié : recharge la révision.")
        if (response.status != 200 or len(raw)>MAX_RESPONSE
                or not (response.getheader("Content-Type") or "").startswith("application/json")):
            raise TransportError("Consultation refusée ou réponse hors limites.")
        return json.loads(raw,object_pairs_hook=_pairs,parse_constant=_constant)
    except TransportError:
        raise
    except (OSError,http.client.HTTPException,ValueError,RecursionError):
        raise TransportError("Consultation locale impossible.") from None
    finally:
        conn.close()


def _page(data,offset):
    fields(data,("schema","offset","more","projects"))
    require(type(data["schema"]) is int and data["schema"]==1,"Version de catalogue inconnue")
    require(integer(data["offset"],0,MAX_OFFSET)==offset and type(data["more"]) is bool,"Page divergente")
    rows = data["projects"]
    require(isinstance(rows,list) and len(rows)<=PAGE,"Catalogue hors limites")
    seen=set()
    for row in rows:
        fields(row,("id","revision","name","archived"))
        pid=ident(row["id"])
        require(pid not in seen and type(row["archived"]) is bool,"Projet dupliqué ou invalide")
        seen.add(pid)
        integer(row["revision"],1,2**63-1)
        label(row["name"])
    return data


def _snapshot(data,pid):
    fields(data,("schema","id","revision","document","assets"))
    require(type(data["schema"]) is int and data["schema"]==1 and ident(data["id"])==pid,
            "Projet divergent")
    integer(data["revision"],1,2**63-1)
    assets=data["assets"]
    require(isinstance(assets,dict) and len(assets)<=500,"Médiathèque hors limites")
    for aid,a in assets.items():
        ident(aid)
        fields(a,("kind","duration_ticks","filename"))
        require(a["kind"] in ("audio","video","image"),"Type de média inconnu")
        integer(a["duration_ticks"],0,MAX_TIME)
        label(a["filename"],255)
    validate(data["document"],assets)
    require(set(data["document"]["asset_ids"])==set(assets),"Médias divergents")
    return data


@dataclass(frozen=True)
class ProjectSession:
    port: int
    _cookie: str = field(repr=False)

    def projects(self,offset=0):
        integer(offset,0,MAX_OFFSET)
        return _page(_read(self,PREFIX+"?offset="+str(offset)),offset)

    def project(self,pid):
        ident(pid)
        return _snapshot(_read(self,PREFIX+"/"+pid),pid)

    def media_manifest(self,snapshot):
        from .project_media_transport import manifest
        return manifest(self,snapshot)


def connect(link):
    port,cookie=open_owner_session(link)
    session=ProjectSession(port,cookie)
    return session,session.projects()


def connect_handoff(raw):
    """Canal anonyme du lanceur local, pas de bootstrap ni rotation de session."""
    try:
        require(isinstance(raw,bytes) and 0<len(raw)<=1024,"Transfert local invalide")
        data=json.loads(raw,object_pairs_hook=_pairs,parse_constant=_constant)
        fields(data,("schema","port","token","id","revision"))
        require(type(data["schema"]) is int and data["schema"]==1,"Version de transfert invalide")
        port=integer(data["port"],1,65535)
        token=data["token"]
        require(isinstance(token,str) and re.fullmatch(TOKEN,token),"Session transférée invalide")
        pid=ident(data["id"])
        revision=integer(data["revision"],1,2**63-1)
    except (ValueError,TypeError,KeyError,RecursionError):
        raise TransportError("Transfert de session locale invalide.") from None
    session=ProjectSession(port,f"studio_session_{port}={token}")
    snapshot=session.project(pid)
    require(snapshot["revision"]==revision,"Projet modifié depuis le lancement : relance depuis React")
    return session,session.projects(),snapshot


def timeline_rows(snapshot):
    """Projection pure, sans arrondi temporel ni substitution de média."""
    doc=snapshot["document"]
    rows=[]
    for track in doc["tracks"]:
        clips=[]
        for clip in sorted(track["clips"],key=lambda c:c["start"]):
            aid=clip["asset_id"]
            clips.append({"id":clip["id"],"name":clip["text"] if aid is None else snapshot["assets"][aid]["filename"],
                          "start":clip["start"],"duration":clip["duration"],"source_in":clip["source_in"]})
        rows.append({"name":track["name"],"type":track["type"],"locked":track["locked"],
                     "muted":track["muted"],"hidden":track["hidden"],"clips":clips})
    return rows
