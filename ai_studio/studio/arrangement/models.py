"""Contrat H1 fermé : ajout de pistes média, aucun code ni chemin."""
import copy
import hashlib
import json
from ..models import fields, ident, integer, label, require, validate, MAX_TIME, TICKS
from ..repository import uid

MAX_MEDIA=12
MAX_BYTES=512*1024*1024
MAX_PROPOSALS=500
MAX_DURATION=600*TICKS


def canonical(obj):
    return json.dumps(obj,ensure_ascii=True,allow_nan=False,sort_keys=True,separators=(",",":"))


def digest(payload):
    return hashlib.sha256(payload.encode("ascii")).hexdigest()


def end_ticks(doc):
    return max((c["start"]+c["duration"] for t in doc["tracks"] for c in t["clips"]),default=0)


def selected_ids(value):
    require(isinstance(value,list) and 1<=len(value)<=MAX_MEDIA,"Choisir 1 à 12 médias")
    ids=[ident(a) for a in value]
    require(len(set(ids))==len(ids),"Médias dupliqués")
    return ids


def build(before,plan,assets,selected,duration):
    """Le serveur attribue tous les nouveaux IDs et ne touche pas aux anciennes pistes."""
    fields(plan,("schema","tracks"))
    require(type(plan["schema"]) is int and plan["schema"]==1,"Contrat fournisseur inconnu")
    tracks=plan["tracks"]
    require(isinstance(tracks,list) and 1<=len(tracks)<=MAX_MEDIA,"Pistes proposées invalides")
    doc=copy.deepcopy(before)
    require(not doc["archived"],"Projet archivé")
    origin=end_ticks(before)
    limit=min(origin+duration,MAX_TIME)
    used=set()
    count=0
    for t in tracks:
        fields(t,("type","name","clips"))
        kind=t["type"]
        require(isinstance(kind,str) and kind in ("video","image","audio"),"Piste proposée interdite")
        clips=t["clips"]
        require(isinstance(clips,list) and 1<=len(clips)<=MAX_MEDIA,"Clips proposés invalides")
        target={"id":uid(),"type":kind,"name":label(t["name"]),"locked":False,"muted":False,"hidden":False,"clips":[]}
        intervals=[]
        for c in clips:
            fields(c,("asset_id","start","source_in","duration"))
            aid=ident(c["asset_id"])
            require(aid in selected and aid in assets and assets[aid]["kind"]==kind,"Média non sélectionné ou incompatible")
            start=integer(c["start"],origin,limit)
            length=integer(c["duration"],1,MAX_DURATION)
            integer(c["source_in"],0,MAX_TIME)
            require(start+length<=limit,"Durée proposée hors limite")
            require(all(start+length<=a or start>=b for a,b in intervals),"Chevauchement proposé")
            intervals.append((start,start+length))
            count+=1
            require(count<=MAX_MEDIA,"Trop de clips proposés")
            used.add(aid)
            target["clips"].append({**c,"id":uid()})
        doc["tracks"].append(target)
    doc["asset_ids"]=list(dict.fromkeys(doc["asset_ids"]+[aid for aid in selected if aid in used]))
    validate(doc,assets)
    return doc,used
