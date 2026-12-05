"""Routes propriétaire : catalogue et création de projets, jamais de rendu."""
from ..models import fields, integer, require
from .repository import Catalog
from .models import MAX_VERSIONS


def version(value):
    require(isinstance(value,str) and value.isascii() and value.isdigit() and len(value)<=2,"Version invalide")
    return integer(int(value),1,MAX_VERSIONS)


def get(handler,store,parts,q):
    catalog=Catalog(store)
    if len(parts)==1:
        return handler._send(200,catalog.list(q("search") or "",q("category") or ""))
    if len(parts)==2:
        return handler._send(200,catalog.versions(parts[1]))
    if len(parts)==3:
        return handler._send(200,catalog.get(parts[1],version(parts[2])))
    return handler._send(404,{"error":"Route template inconnue"})


def post(handler,store,parts,data):
    catalog=Catalog(store)
    if len(parts)==1:
        fields(data,("project_id","expected_revision","name","category"))
        return handler._send(201,catalog.capture(data["project_id"],data["expected_revision"],data["name"],data["category"]))
    if len(parts)==3 and parts[2]=="versions":
        fields(data,("project_id","expected_revision","name","category","expected_version"))
        return handler._send(201,catalog.capture(data["project_id"],data["expected_revision"],data["name"],data["category"],parts[1],data["expected_version"]))
    if len(parts)==4 and parts[3]=="duplicate":
        fields(data,("name",))
        return handler._send(201,catalog.duplicate(parts[1],version(parts[2]),data["name"]))
    if len(parts)==4 and parts[3]=="instantiate":
        fields(data,("name","parameters"))
        return handler._send(201,catalog.create_project(parts[1],version(parts[2]),data["name"],data["parameters"]))
    return handler._send(404,{"error":"Route template inconnue"})
