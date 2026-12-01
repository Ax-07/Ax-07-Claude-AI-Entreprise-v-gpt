"""H2 : réorganisation et découpage, aucune suppression ou changement de piste."""
import copy
from ..models import fields, ident, integer, require, validate, MAX_TIME
from ..repository import uid
from .models import end_ticks, MAX_MEDIA


def candidates(doc,selected):
    result=[]
    for t in doc["tracks"]:
        if t["locked"]:
            continue
        for c in t["clips"]:
            if c["asset_id"] in selected:
                result.append({k:c[k] for k in ("id","asset_id","start","source_in","duration")})
                result[-1].update(track_id=t["id"],can_split=not any(c.get("effects",{}).get(k,0) for k in
                    ("audio_in","audio_out","video_in","video_out")))
    require(0<len(result)<=100,"Choisir des médias sur des pistes non verrouillées (100 clips maximum)")
    return result


def build_edits(before,plan,assets,selected,duration):
    fields(plan,("schema","operations"))
    require(type(plan["schema"]) is int and plan["schema"]==2,"Contrat de réorganisation invalide")
    ops=plan["operations"]
    require(isinstance(ops,list) and 1<=len(ops)<=MAX_MEDIA,"Opérations invalides")
    doc=copy.deepcopy(before)
    require(not doc["archived"],"Projet archivé")
    eligible={c["id"]:c for c in candidates(before,selected)}
    index={c["id"]:(t,c) for t in doc["tracks"] for c in t["clips"]}
    used=set();seen=set();touched=set()
    limit=min(MAX_TIME,end_ticks(before)+duration)
    for op in ops:
        require(isinstance(op,dict) and op.get("op") in ("move","split"),"Opération interdite")
        fields(op,("op","clip_id","start") if op["op"]=="move" else ("op","clip_id","offset"))
        cid=ident(op["clip_id"])
        require(cid in eligible and cid not in seen,"Clip verrouillé, non sélectionné ou répété")
        seen.add(cid);t,c=index[cid]
        used.add(c["asset_id"]);touched.add(t["id"])
        if op["op"]=="move":
            start=integer(op["start"],0,limit)
            require(start!=c["start"] and start+c["duration"]<=limit,"Déplacement invalide")
            c["start"]=start
        else:
            require(eligible[cid]["can_split"],"Découpage de fondus interdit")
            offset=integer(op["offset"],1,c["duration"]-1)
            right=copy.deepcopy(c)
            right.update(id=uid(),start=c["start"]+offset,duration=c["duration"]-offset)
            if assets[c["asset_id"]]["kind"]!="image":
                right["source_in"]+=offset
            c["duration"]=offset
            t["clips"].insert(t["clips"].index(c)+1,right)
    for t in doc["tracks"]:
        if t["id"] in touched:
            ordered=sorted(t["clips"],key=lambda c:c["start"])
            require(all(a["start"]+a["duration"]<=b["start"] for a,b in zip(ordered,ordered[1:])),"Chevauchement proposé")
    validate(doc,assets)
    return doc,used


def simulate_edits(context):
    media={a["id"]:a for a in context["media"]}
    for c in context["clips"]:
        occupied=context["occupied"][c["track_id"]]
        previous=max((b for a,b,cid in occupied if cid!=c["id"] and b<=c["start"]),default=0)
        if previous<c["start"] and all(cid==c["id"] or previous+c["duration"]<=a or previous>=b for a,b,cid in occupied):
            return {"schema":2,"operations":[{"op":"move","clip_id":c["id"],"start":previous}]}
        if c["can_split"] and c["duration"]>=2:
            video=media[c["asset_id"]]["technical"]["video"]
            offsets=[t-c["source_in"] for t in (video or {}).get("scene_ticks",[])
                     if c["source_in"]<t<c["source_in"]+c["duration"]]
            return {"schema":2,"operations":[{"op":"split","clip_id":c["id"],
                    "offset":offsets[0] if offsets else c["duration"]//2}]}
    return {"schema":2,"operations":[]}
