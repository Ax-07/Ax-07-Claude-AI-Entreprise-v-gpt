"""Composition MLT affine sur proxies qualifiés, sans export intermédiaire."""
from copy import deepcopy
from fractions import Fraction
from math import gcd
import shutil
from .project_proxies import input_args,run,probe
from .effects import DEFAULTS
from .automation_curves import evaluate, validate_envelopes, UNIT, MAX_DOCUMENT_POINTS, VISUAL as ANIMATED_VISUAL
from .models import require, integer, TICKS


def validate_animation_layout(layout):
    """Candidate-only envelopes on dynamic visual layers, in clip-local ticks."""
    step=Fraction(TICKS*layout["fps_den"],layout["fps_num"])
    count=0
    for clip in layout["clips"]:
        if "automation" not in clip:
            continue
        require(layout.get("automation_preview") is True and layout.get("dynamic") is True,
                "Automation dynamique non activée")
        require(step.denominator==1 and clip.get("kind") in ("video","image"),
                "Automation dynamique incompatible")
        require(isinstance(clip["automation"],dict) and bool(clip["automation"]),
                "Automation vide")
        count+=validate_envelopes(clip["automation"],clip["duration"]*int(step),ANIMATED_VISUAL)
        require(count<=MAX_DOCUMENT_POINTS,"Trop de points d'automation")


def frame_effects(layout,clip,pos,override=None):
    e={**DEFAULTS,**clip.get("effects",{})}
    if "automation" in clip:
        require(layout.get("automation_preview") is True,"Automation dynamique non activée")
        offset=(pos-clip["start"])*Fraction(TICKS*layout["fps_den"],layout["fps_num"])
        for key,curve in clip["automation"].items():
            e[key]=evaluate(curve,offset)/UNIT
    e.update(override or {})
    return e


def rect(layout,clip,pos,override=None):
    e=frame_effects(layout,clip,pos,override)
    w,h=layout["width"],layout["height"]
    sw,sh=max(2,int(w*e["scale"]//200)*2),max(2,int(h*e["scale"]//200)*2)
    aw,ah=clip["width"],clip["height"]
    if clip.get("native_rotation"):
        integer(e["rotation"],-360,360)
        k=min(Fraction(sw,aw),Fraction(sh,ah))
    else:
        require(e["rotation"]==clip.get("prepared_rotation",0),"Rotation : proxy source orienté requis")
        k=min(Fraction(sw,aw),Fraction(sh,ah))
    fw,fh=max(2,int(aw*k)//2*2),max(2,int(ah*k)//2*2)
    x=(w-fw)//2+round(w*e["x"]/100)
    y=(h-fh)//2+round(h*e["y"]/100)
    step=Fraction(TICKS*layout["fps_den"],layout["fps_num"])
    local=(pos-clip["start"])*step
    remaining=(clip["start"]+clip["duration"]-pos)*step
    alpha=min(1,max(0,local/e["video_in"])) if e["video_in"] else 1
    if e["video_out"]:
        alpha=min(alpha,max(0,remaining/e["video_out"]))
    return f"{x} {y} {fw} {fh} {float(alpha)*e['opacity']/100:.6f}"

ROTATION_FILTERS={90:"transpose=clock",180:"hflip,vflip",270:"transpose=cclock"}


def prepare_rotation(folder,clip,cancel,deadline,limit=128*1024*1024):
    """Prepare a single oriented source. Never encode the composed timeline."""
    rotation=clip.get("effects",{}).get("rotation",0)
    if not rotation:
        return dict(clip)
    require(rotation in ROTATION_FILTERS,"Rotation non qualifiée")
    source=folder/clip["file"]
    require(source.parent==folder and source.suffix in (".mp4",".png"),"Source rotation invalide")
    binary,ffprobe=shutil.which("ffmpeg"),shutil.which("ffprobe")
    require(binary and ffprobe,"FFmpeg et FFprobe requis")
    target=source.with_name(source.stem+f"-r{rotation}"+source.suffix)
    still=source.suffix==".png"
    if not target.exists():
        args=[binary,"-nostdin","-v","error","-n","-threads","1",*input_args(source),
              "-map","0:v:0","-an","-sn","-dn","-filter_threads","1","-vf",ROTATION_FILTERS[rotation]]
        if still:
            args+=["-frames:v","1","-c:v","png","-pix_fmt","rgba","-threads","1","-f","image2","-update","1"]
        else:
            args+=["-c:v","libx264","-preset","ultrafast","-g","1","-bf","0","-pix_fmt","yuv420p","-threads","1"]
        try:
            run(args+["-fs",str(limit),str(target)],cancel,deadline,target=target,limit=limit)
        except BaseException:
            target.unlink(missing_ok=True)
            raise
    streams=probe(ffprobe,target,cancel,deadline)
    w,h=clip["width"],clip["height"]
    if rotation in (90,270):
        w,h=h,w
    require(len(streams)==1 and streams[0].get("width")==w and streams[0].get("height")==h
            and streams[0].get("pix_fmt")==("rgba" if still else "yuv420p"),
            "Proxy orienté divergent")
    require(0<target.stat().st_size<limit,"Quota de rotation atteint")
    if not still and "frames" in clip:
        v=streams[0]
        require(v.get("codec_name")=="h264" and int(v.get("nb_frames",0))==clip["frames"]
                and Fraction(v["avg_frame_rate"])==Fraction(clip["fps_num"],clip["fps_den"]),
                "Cadence ou durée du proxy orienté divergente")
    return {**clip,"file":target.name,"width":w,"height":h,"prepared_rotation":rotation}

def prepare_layout(layout,snapshot,proxies,cancel,deadline,*,automation=None):
    """Select the qualified affine path, preserving opaque neutral video semantics."""
    from .project_media_transport import _check
    from .effects import VISUAL
    from . import project_mlt as pm
    # Keep the qualified playlist for simple neutral projects.
    automation=automation or {}
    if "visual_layers" not in layout and not automation:
        return False
    clips=[]
    step=Fraction(TICKS*layout["fps_den"],layout["fps_num"])
    for track in snapshot["document"]["tracks"]:
        if track["hidden"]:
            continue
        for c in sorted(track["clips"],key=lambda item:item["start"]):
            aid=c["asset_id"]
            proxy=proxies[aid]
            if proxy["kind"]=="audio":
                continue
            effects={k:v for k,v in c.get("effects",{}).items() if k in VISUAL and v!=DEFAULTS[k]}
            w,h=proxy["width"],proxy["height"]
            # The legacy compositor paints black padding for a neutral video.
            # An affine layer would reveal lower tracks instead. Keep fallback.
            if proxy["kind"]=="video" and not effects and c["id"] not in automation and w*layout["height"]!=h*layout["width"]:
                return False
            clip={"id":c["id"],"file":proxy["path"].name,"kind":proxy["kind"],
                  "width":w,"height":h,"start":int(c["start"]/step),
                  "source_in":int(c["source_in"]/step),"duration":int(c["duration"]/step),
                  "effects":effects}
            if c["id"] in automation:
                clip["automation"]=deepcopy(automation[c["id"]])
            if proxy["kind"]=="video":
                clip.update(frames=proxy["frames"],fps_num=proxy["fps_num"],fps_den=proxy["fps_den"])
            clips.append(clip)
    require(len(clips)==len(layout["segments"]),"Couches dynamiques divergentes")
    for c in clips:
        _check(cancel,deadline)
        c["native_rotation"]=True
    layout["dynamic"]=True
    layout["clips"]=clips
    if automation:
        layout["automation_preview"]=True
        validate_animation_layout(layout)
    return True

LIVE_FIELDS={"x":(-100,100),"y":(-100,100),"scale":(25,200),"opacity":(0,100)}


def live_fields(clip):
    return {**LIVE_FIELDS,"rotation":(0,359)} if clip.get("native_rotation") else LIVE_FIELDS


def revision_delta(before,after,layout):
    """Only static affine properties may cross a live revision boundary."""
    if not layout.get("dynamic") or before["id"]!=after["id"] or before["assets"]!=after["assets"]:
        return None
    a,b=deepcopy(before["document"]),deepcopy(after["document"])
    if b["archived"]:
        return None
    known={c["id"]:c for c in layout["clips"]}
    updates={}
    def strip(doc,collect):
        for track in doc["tracks"]:
            for c in track["clips"]:
                if c["id"] not in known:
                    continue
                fx=c.get("effects",{})
                fields=live_fields(known[c["id"]])
                values={k:fx.get(k,DEFAULTS[k]) for k in fields}
                collect[c["id"]]=values
                remaining={k:v for k,v in fx.items() if k not in fields}
                if remaining:
                    c["effects"]=remaining
                else:
                    c.pop("effects",None)
    old,new={},{}
    strip(a,old)
    strip(b,new)
    if a!=b or old.keys()!=new.keys() or old.keys()!=known.keys():
        return None
    from .effects import VISUAL
    for track in after["document"]["tracks"]:
        for c in track["clips"]:
            if c["id"] not in known:
                continue
            meta=known[c["id"]]
            if meta["kind"]=="video" and not any(c.get("effects",{}).get(k,DEFAULTS[k])!=DEFAULTS[k] for k in VISUAL):
                if meta["width"]*layout["height"]!=meta["height"]*layout["width"]:
                    return None
            if old[c["id"]]!=new[c["id"]]:
                updates[c["id"]]=new[c["id"]]
    return updates


class DynamicGraph:
    def __init__(self,mlt,layout,folder,black):
        validate_animation_layout(layout)
        self.mlt,self.layout=mlt,layout
        self.repository=mlt.Factory().init(None)
        p=self.profile=mlt.Profile()
        w,h=layout["width"],layout["height"]
        total=layout["total"]
        p.set_explicit(1)
        p.set_width(w)
        p.set_height(h)
        p.set_frame_rate(layout["fps_num"],layout["fps_den"])
        p.set_progressive(1)
        p.set_sample_aspect(1,1)
        div=gcd(w,h)
        p.set_display_aspect(w//div,h//div)
        p.set_colorspace(709)
        self.refs=[]
        self.tractor=mlt.Tractor(p)
        self.transforms={}
        self.attach(black,0,0,total,0)
        clips=layout["clips"]
        require(0<len(clips)<=24,"Nombre de couches hors limites")
        for index,c in enumerate(clips,1):
            require(c["id"] not in self.transforms,"Clip en double")
            self.attach(folder/c["file"],c["start"],c["source_in"],c["duration"],index,still=c.get("kind")=="image")
            effect=mlt.Transition(p,"affine")
            require(effect.is_valid(),"Transition affine indisponible")
            effect.set_in_and_out(0,total-1)
            effect.set("rect",rect(layout,c,c["start"]))
            effect.set_in_and_out(c["start"],c["start"]+c["duration"]-1)
            effect.set("distort",0)
            effect.set("fill",1)
            effect.set("halign","left")
            effect.set("valign","top")
            self.tractor.plant_transition(effect,0,index)
            self.refs.append(effect)
            self.transforms[c["id"]]=(effect,c)
        self.tractor.refresh()
        self.tractor.set_in_and_out(0,total-1)
        self.tractor.set_speed(1)
        require(self.tractor.get_length()==total,"Durée Tractor divergente")

    def attach(self,path,start,source_in,duration,index,*,still=False):
        playlist=self.mlt.Playlist(self.profile)
        total=self.layout["total"]
        if start:
            playlist.blank(start-1)
        source=self.mlt.Producer(self.profile,path.as_posix())
        require(source.is_valid(),"Source dynamique invalide")
        if still:
            require(source_in==0,"Image fixe : entrée source non nulle")
            source.set("length",duration)
            source.set_in_and_out(0,duration-1)
        require(source.get_length()>=source_in+duration,"Source dynamique trop courte")
        require(playlist.append(source,source_in,source_in+duration-1)==0,"Coupe dynamique refusée")
        end=start+duration
        if end<total:
            playlist.blank(total-end-1)
        require(playlist.get_length()==total,"Durée couche divergente")
        playlist.set("hide",2)
        require(self.tractor.set_track(playlist,index)==0,"Piste dynamique refusée")
        self.refs.extend((source,playlist))

    def apply_updates(self,updates):
        require(isinstance(updates,dict) and set(updates)<=set(self.transforms),"Clips dynamiques inconnus")
        prepared=[]
        for cid,values in updates.items():
            _,clip=self.transforms[cid]
            fields=live_fields(clip)
            require(isinstance(values,dict) and set(values)==set(fields),"Propriétés dynamiques invalides")
            for k,(lo,hi) in fields.items():
                integer(values[k],lo,hi)
            effects={**clip.get("effects",{}),**values}
            prepared.append((clip,{k:v for k,v in effects.items() if v!=DEFAULTS[k]}))
        for clip,effects in prepared:
            clip["effects"]=effects

    def preview(self,pos,override):
        cid,values=validate_preview(self.layout,pos,override)
        return self.frame(pos,(cid,values))

    def frame(self,pos,override=None):
        require(type(pos) is int and 0<=pos<self.layout["total"],"Image hors timeline")
        for cid,(effect,c) in self.transforms.items():
            if c["start"]<=pos<c["start"]+c["duration"]:
                values=override[1] if override and override[0]==cid else None
                effect.set("rect",rect(self.layout,c,pos,values))
                if c.get("native_rotation"):
                    angle=(values or {}).get("rotation",c.get("effects",{}).get("rotation",0))
                    # MLT affine uses axis X for planar XY rotation (see affine_rotate_x).
                    # Center alignment sets the inverse mapping origin at the clip center.
                    effect.set("fix_rotate_x",angle)
                    effect.set("fix_rotate_y",0)
                    effect.set("fix_rotate_z",0)
                    effect.set("rotate_x",0)
                    effect.set("rotate_y",0)
                    effect.set("rotate_z",0)
                    effect.set("halign","center")
                    effect.set("valign","middle")
                    effect.set("scale",0)
                    effect.set("scale_x",1)
                    effect.set("scale_y",1)
        self.tractor.seek(pos)
        frame=self.tractor.get_frame()
        require(frame is not None and frame.is_valid(),"Image dynamique indisponible")
        w,h=self.layout["width"],self.layout["height"]
        raw=bytes(frame.get_image(self.mlt.mlt_image_rgb,w,h))
        require(len(raw)==w*h*3,"RGB dynamique divergent")
        return raw


PREVIEW_FIELDS={**LIVE_FIELDS,"rotation":(-360,360)}


def validate_preview(layout,pos,override):
    require(layout.get("dynamic") and type(pos) is int and 0<=pos<layout["total"],"Position de geste invalide")
    require(isinstance(override,dict) and set(override)=={"clip","values"},"Geste invalide")
    cid=override["clip"]
    require(isinstance(cid,str) and 0<len(cid)<=32,"Identifiant de geste invalide")
    clip=next((c for c in layout["clips"] if c["id"]==cid),None)
    require(clip is not None and clip["start"]<=pos<clip["start"]+clip["duration"],"Clip absent de cette image")
    values=override["values"]
    require(isinstance(values,dict) and 0<len(values)<=len(PREVIEW_FIELDS) and set(values)<=set(PREVIEW_FIELDS),"Propriétés de geste invalides")
    for key,value in values.items():
        integer(value,*PREVIEW_FIELDS[key])
    if "rotation" in values:
        require(clip.get("native_rotation") or values["rotation"]==clip.get("prepared_rotation",0),"Rotation temporaire non qualifiée")
    return cid,dict(values)
