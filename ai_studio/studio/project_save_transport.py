"""08C : sauvegarde native explicite, sans écrasement ni relance automatique."""
import http.client
import json

from .models import require, integer, ident, fields, label, encode, Conflict
from .project_local_transport import PREFIX, MAX_RESPONSE, _snapshot, _read, _pairs, _constant
from .native_projects import PAGE, MAX_OFFSET
from .agent_local_transport import TransportError


class SaveUnconfirmed(TransportError):
    """La requête a pu être appliquée ; vérifier avant toute nouvelle écriture."""


def save(session,base,candidate,*,confirmed=False):
    require(confirmed is True,"Confirmation de sauvegarde requise")
    pid=ident(base["id"])
    _snapshot(base,pid)
    _snapshot(candidate,pid)
    expected=integer(base["revision"],1,2**63-2)
    require(candidate["revision"]==expected,"Base du brouillon divergente")
    require(not base["document"]["archived"],"Projet archivé")
    dirty=candidate["document"]!=base["document"]
    body=encode(candidate["document"])
    raw_body=("{\"expected_revision\":"+str(expected)+",\"document\":"+body+"}").encode("ascii")
    conn=http.client.HTTPConnection("127.0.0.1",session.port,timeout=30)
    try:
        conn.request("POST",PREFIX+"/"+pid+"/save",body=raw_body,headers={
            "Cookie":session._cookie,"Origin":f"http://127.0.0.1:{session.port}",
            "X-AI-Studio":"1","Content-Type":"application/json","Accept":"application/json",
            "Content-Length":str(len(raw_body)),"Connection":"close"})
        response=conn.getresponse()
        raw=response.read(MAX_RESPONSE+1)
        if response.status==409:
            raise Conflict("Révision obsolète ou stockage occupé : vérifie la révision serveur. Brouillon conservé.")
        if response.status in (401,403):
            raise TransportError("Session refusée : brouillon conservé.")
        if response.status in (400,404,413):
            raise TransportError(f"Sauvegarde refusée (HTTP {response.status}) : brouillon conservé.")
        if (response.status!=200 or len(raw)>MAX_RESPONSE or
                not (response.getheader("Content-Type") or "").startswith("application/json")):
            raise SaveUnconfirmed("Sauvegarde non confirmée : vérifie la révision serveur.")
        try:
            result=_snapshot(json.loads(raw,object_pairs_hook=_pairs,parse_constant=_constant),pid)
            require(result["revision"]==expected+int(dirty) and
                    result["document"]==candidate["document"] and result["assets"]==candidate["assets"],
                    "Réponse de sauvegarde divergente")
        except (ValueError,TypeError,KeyError,RecursionError):
            raise SaveUnconfirmed("Sauvegarde non confirmée : réponse divergente. Vérifie la révision serveur.") from None
        return result
    except (OSError,http.client.HTTPException):
        raise SaveUnconfirmed("Sauvegarde non confirmée : connexion interrompue. Vérifie la révision serveur.") from None
    finally:
        conn.close()


def history(session,pid,offset=0):
    ident(pid)
    integer(offset,0,MAX_OFFSET)
    data=_read(session,PREFIX+"/"+pid+"/history?offset="+str(offset))
    fields(data,("schema","id","revision","offset","more","history"))
    require(type(data["schema"]) is int and data["schema"]==1 and data["id"]==pid
            and integer(data["offset"],0,MAX_OFFSET)==offset and type(data["more"]) is bool,
            "Historique divergent")
    head=integer(data["revision"],1,2**63-1)
    rows=data["history"]
    require(isinstance(rows,list) and len(rows)<=PAGE,"Historique hors limites")
    previous=head+1
    for row in rows:
        fields(row,("revision","kind","target","created"))
        rev=integer(row["revision"],1,head)
        require(rev<previous and row["kind"] in ("create","save","undo","redo","restore"),
                "Révision invalide")
        integer(row["target"],1,rev)
        label(row["created"],100)
        previous=rev
    return data
