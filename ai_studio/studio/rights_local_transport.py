"""08D : transport propriétaire des déclarations et du bilan de droits."""
import http.client
import json

from .models import fields, require, ident, integer, label, Conflict
from .repository import license_document, LICENSE_STATES
from .templates.models import ALLOWED_LICENSES
from .project_local_transport import _read, _pairs, _constant, MAX_RESPONSE, _snapshot
from .agent_local_transport import TransportError

PREFIX="/api/studio-edit"


def _detail(data,aid):
    fields(data,("schema","id","filename","license","version","creative_reserved","revoked"))
    require(type(data["schema"]) is int and data["schema"]==1 and ident(data["id"])==aid,
            "Licence divergente")
    label(data["filename"],255)
    license_document(data["license"])
    if data["version"] is not None:
        integer(data["version"],1,100)
    require(all(type(data[k]) is bool for k in ("creative_reserved","revoked")),"Provenance invalide")
    return data


def detail(session,aid):
    ident(aid)
    return _detail(_read(session,PREFIX+"/native-library/"+aid+"/license"),aid)


def update(session,base,document,*,confirmed=False):
    require(confirmed is True,"Confirmation de déclaration requise")
    aid=ident(base["id"])
    _detail(base,aid)
    require(not base["creative_reserved"] and not base["revoked"],"Provenance réservée ou révoquée")
    value=license_document(document)
    body=json.dumps({"document":value,"expected":base["license"],"expected_version":base["version"]},
                    ensure_ascii=True,allow_nan=False).encode("ascii")
    conn=http.client.HTTPConnection("127.0.0.1",session.port,timeout=30)
    try:
        conn.request("POST",PREFIX+"/native-library/"+aid+"/license",body=body,
                     headers={"Cookie":session._cookie,"Origin":f"http://127.0.0.1:{session.port}",
                              "X-AI-Studio":"1","Content-Type":"application/json","Accept":"application/json",
                              "Content-Length":str(len(body)),"Connection":"close"})
        response=conn.getresponse()
        raw=response.read(MAX_RESPONSE+1)
        if response.status==409:
            raise Conflict("Licence modifiée : relis la déclaration avant toute modification.")
        if response.status in (401,403,400,404,413):
            raise TransportError(f"Déclaration refusée (HTTP {response.status}). Relis la licence.")
        if response.status!=200 or len(raw)>MAX_RESPONSE or not (response.getheader("Content-Type") or "").startswith("application/json"):
            raise TransportError("Déclaration non confirmée. Relis la licence avant de réessayer.")
        try:
            result=_detail(json.loads(raw,object_pairs_hook=_pairs,parse_constant=_constant),aid)
            version=base["version"]
            if version is not None:
                version+=int(value!=base["license"])
            require(result["license"]==value and result["version"]==version and
                    result["filename"]==base["filename"] and not result["creative_reserved"] and not result["revoked"],
                    "Déclaration divergente")
        except (ValueError,TypeError,KeyError,RecursionError):
            raise TransportError("Déclaration non confirmée : réponse divergente. Relis la licence.") from None
        return result
    except (OSError,http.client.HTTPException):
        raise TransportError("Déclaration non confirmée : connexion interrompue. Relis la licence.") from None
    finally:
        conn.close()


def report(session,snapshot):
    pid=ident(snapshot["id"])
    _snapshot(snapshot,pid)
    revision=snapshot["revision"]
    data=_read(session,PREFIX+"/native-projects/"+pid+"/rights?revision="+str(revision))
    fields(data,("schema","id","revision","assets","all_declared"))
    require(type(data["schema"]) is int and data["schema"]==1 and data["id"]==pid and
            integer(data["revision"],1,2**63-1)==revision and type(data["all_declared"]) is bool,
            "Bilan de droits divergent")
    used={c["asset_id"] for t in snapshot["document"]["tracks"] for c in t["clips"] if c["asset_id"] is not None}
    require(isinstance(data["assets"],list) and len(data["assets"])==len(used),"Médias du bilan divergents")
    seen=set()
    for a in data["assets"]:
        fields(a,("id","filename","status","creative_reserved","revoked","declared"))
        aid=ident(a["id"])
        require(aid in used and aid not in seen and a["filename"]==snapshot["assets"][aid]["filename"],
                "Média du bilan divergent")
        require(a["status"] in LICENSE_STATES and all(type(a[k]) is bool for k in ("creative_reserved","revoked","declared")),
                "Statut de droits invalide")
        require(a["declared"]==(a["status"] in ALLOWED_LICENSES and not a["creative_reserved"] and not a["revoked"]),
                "Conclusion de droits divergente")
        seen.add(aid)
    require(data["all_declared"]==(bool(used) and all(a["declared"] for a in data["assets"])),"Bilan divergent")
    return data
