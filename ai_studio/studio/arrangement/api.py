"""Routes propriétaire existantes, fournisseur local uniquement."""
from ..models import fields, require
from .repository import Arrangement


def get(handler,store,parts):
    service=Arrangement(store)
    if len(parts)==2:
        return handler._send(200,service.list(parts[1]))
    if len(parts)==3 and parts[2]=="audit":
        return handler._send(200,service.audit(parts[1]))
    if len(parts)==3:
        return handler._send(200,service.get(parts[1],parts[2]))
    return handler._send(404,{"error":"Route arrangement inconnue"})


def post(handler,store,parts,data,cfg=None):
    service=Arrangement(store,cfg=cfg)
    if len(parts)==2:
        fields(data,("expected_revision","brief","duration_ticks","asset_ids","mode") if "mode" in data else ("expected_revision","brief","duration_ticks","asset_ids"))
        return handler._send(201,service.propose(parts[1],data["expected_revision"],data["brief"],
                                                data["duration_ticks"],data["asset_ids"],data.get("mode","append")))
    if len(parts)==4 and parts[3] in ("approve","reject","apply","revise"):
        fields(data,("expected_revision","digest","plan") if parts[3]=="revise" else ("expected_revision","digest"))
        token=data["digest"]
        require(isinstance(token,str) and len(token)==64 and all(c in "0123456789abcdef" for c in token),"Empreinte invalide")
        if parts[3]=="revise":
            return handler._send(201,service.revise(parts[1],parts[2],data["expected_revision"],token,data["plan"]))
        method={"approve":service.approve,"reject":service.reject,"apply":service.apply}[parts[3]]
        return handler._send(200,method(parts[1],parts[2],data["expected_revision"],token))
    return handler._send(404,{"error":"Route arrangement inconnue"})
