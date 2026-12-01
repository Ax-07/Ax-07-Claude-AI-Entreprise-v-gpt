"""Contrat fermé des templates : aucun chemin JSON arbitraire, aucune expression."""
import copy
from ..models import fields, ident, integer, label, require, validate
from ..effects import DEFAULTS, validate_caption
from ..repository import uid

CATEGORIES=("entreprise","social","produit","autre")
MAX_TEMPLATES=100
MAX_VERSIONS=50
MAX_CLIPS=48
MAX_ASSETS=24
MAX_SOURCE_BYTES=512*1024*1024
ALLOWED_LICENSES={"owned","licensed","public_domain"}
FINGERPRINT=("sha256","size","kind","duration_ticks","suffix")


def category(value):
    require(isinstance(value,str) and value in CATEGORIES,"Catégorie invalide")
    return value


def fingerprint(asset):
    return {k:asset[k] for k in FINGERPRINT}


def parameters(doc,assets):
    # Identifiants déterministes dans une version ; aucun chemin fourni par le client.
    result=[]
    for aid in doc["asset_ids"]:
        a=assets[aid]
        result.append({"key":"media_"+aid,"kind":"media","label":a["filename"],"asset_kind":a["kind"],"default":aid})
    for t in doc["tracks"]:
        for c in t["clips"]:
            cid=c["id"]
            if c["asset_id"] is None:
                result.append({"key":"text_"+cid,"kind":"text","label":t["name"]+" · Texte","default":c["text"]})
                continue
            kind=assets[c["asset_id"]]["kind"]
            for key,caption,low,high in (("volume","Volume",0,100),("gain_db","Gain",-24,12),("opacity","Opacité",0,100),("scale","Échelle",25,200)):
                if (key in ("volume","gain_db") and kind=="image") or (key in ("opacity","scale") and kind=="audio"):
                    continue
                result.append({"key":key+"_"+cid,"kind":"integer","label":t["name"]+" · "+caption+" · "+cid[:8],
                               "min":low,"max":high,"default":c.get("effects",{}).get(key,DEFAULTS[key])})
    return result


def freeze(doc,assets):
    doc=copy.deepcopy(doc)
    validate(doc,assets)
    require(not doc["archived"],"Projet archivé")
    clips=[c for t in doc["tracks"] for c in t["clips"]]
    require(len(clips)<=MAX_CLIPS,"Template limité à 48 clips")
    used={c["asset_id"] for c in clips if c["asset_id"] is not None}
    doc["asset_ids"]=[a for a in doc["asset_ids"] if a in used]
    require(len(used)<=MAX_ASSETS,"Template limité à 24 médias")
    require(sum(assets[a]["size"] for a in used)<=MAX_SOURCE_BYTES,"Quota de sources du template")
    return {"schema":1,"document":doc,"media":{a:fingerprint(assets[a]) for a in doc["asset_ids"]},
            "parameters":parameters(doc,assets)}


def instantiate(payload,assets,name,values):
    fields(payload,("schema","document","media","parameters"))
    require(type(payload["schema"]) is int and payload["schema"]==1,"Version de template incompatible")
    require(isinstance(values,dict),"Paramètres invalides")
    doc=copy.deepcopy(payload["document"])
    validate(doc,assets)
    specs={s["key"]:s for s in payload["parameters"]}
    require(set(values)<=set(specs),"Paramètre inconnu")
    # Vérifier la référence d'origine même en cas de substitution.
    for aid,expected in payload["media"].items():
        require(aid in assets and fingerprint(assets[aid])==expected,"Source du template modifiée")
    replacements={}
    clips={c["id"]:c for t in doc["tracks"] for c in t["clips"]}
    for key,value in values.items():
        spec=specs[key]
        if spec["kind"]=="media":
            aid=ident(value)
            require(aid in assets and assets[aid]["kind"]==spec["asset_kind"],"Média de remplacement incompatible")
            replacements[spec["default"]]=aid
        elif spec["kind"]=="text":
            clips[key.split("_",1)[1]]["text"]=validate_caption(value)
        elif spec["kind"]=="integer":
            effect,cid=key.rsplit("_",1)
            n=integer(value,spec["min"],spec["max"])
            c=clips[cid]
            if n!=spec["default"]:
                c.setdefault("effects",{})[effect]=n
                doc["schema_version"]=2
        else:
            require(False,"Type de paramètre inconnu")
    doc["asset_ids"]=list(dict.fromkeys(replacements.get(a,a) for a in doc["asset_ids"]))
    require(sum(assets[a]["size"] for a in doc["asset_ids"])<=MAX_SOURCE_BYTES,"Quota de sources du projet")
    for t in doc["tracks"]:
        t["id"]=uid()
        for c in t["clips"]:
            c["id"]=uid()
            c["asset_id"]=replacements.get(c["asset_id"],c["asset_id"])
    doc["name"]=label(name)
    doc["archived"]=False
    validate(doc,assets)
    return doc
