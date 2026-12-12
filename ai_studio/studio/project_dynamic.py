"""Qualification isolée : composition MLT affine, sans export intermédiaire.

Ne pas activer dans le moniteur avant la recette réelle UCRT64.
"""
from fractions import Fraction
from math import gcd
import shutil
from .project_proxies import input_args,run,probe
from .effects import DEFAULTS
from .models import require, TICKS


def rect(layout,clip,pos,override=None):
    e={**DEFAULTS,**clip.get("effects",{}),**(override or {})}
    w,h=layout["width"],layout["height"]
    sw,sh=max(2,w*e["scale"]//200*2),max(2,h*e["scale"]//200*2)
    aw,ah=clip["width"],clip["height"]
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


def prepare_rotation(folder,clip,cancel,deadline):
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
        limit=128*1024*1024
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
    return {**clip,"file":target.name,"width":w,"height":h,"prepared_rotation":rotation}


class DynamicGraph:
    def __init__(self,mlt,layout,folder,black):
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

    def frame(self,pos,override=None):
        require(type(pos) is int and 0<=pos<self.layout["total"],"Image hors timeline")
        for cid,(effect,c) in self.transforms.items():
            if c["start"]<=pos<c["start"]+c["duration"]:
                effect.set("rect",rect(self.layout,c,pos,override[1] if override and override[0]==cid else None))
        self.tractor.seek(pos)
        frame=self.tractor.get_frame()
        require(frame is not None and frame.is_valid(),"Image dynamique indisponible")
        w,h=self.layout["width"],self.layout["height"]
        raw=bytes(frame.get_image(self.mlt.mlt_image_rgb,w,h))
        require(len(raw)==w*h*3,"RGB dynamique divergent")
        return raw
