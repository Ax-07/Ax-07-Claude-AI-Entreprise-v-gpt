"""08A.2.3 : contrat de montage vidéo réel, première qualification MLT."""
from fractions import Fraction
from math import gcd
from pathlib import Path
import importlib.util
import json
import shutil
import sys
import tempfile
import time

from .models import TICKS, ident, require
from .effects import DEFAULTS, VISUAL
from .project_local_transport import _snapshot
from .project_media_transport import manifest, _check
from .project_proxies import prepared_proxies, run

MAX_DURATION=300*TICKS
MAX_CLIPS=24
MAX_FRAMES=8


def profile(settings):
    w,h=settings["width"],settings["height"]
    divisor=gcd(w,h)
    a,b=w//divisor,h//divisor
    factor=min(w//a,h//b,960//a,540//b)
    if a*factor%2 or b*factor%2:
        factor-=1
    require(factor>0,"Ratio du projet non qualifié pour le moniteur")
    return a*factor,b*factor


def plan(snapshot):
    _snapshot(snapshot,ident(snapshot["id"]))
    doc=snapshot["document"]
    fps=Fraction(doc["settings"]["fps_num"],doc["settings"]["fps_den"])
    tick=Fraction(TICKS,1)/fps
    require(tick.denominator==1,"Cadence non alignable")
    step=int(tick)
    end=max((c["start"]+c["duration"] for t in doc["tracks"] for c in t["clips"]),default=0)
    require(end<=MAX_DURATION,"Aperçu limité à 300 secondes")
    if not end:
        return None
    require(end%step==0,"Fin du montage hors grille image")
    width,height=profile(doc["settings"])
    segments=[]
    layers={}
    for layer,track in enumerate(doc["tracks"]):
        if track["hidden"]:
            continue
        for c in track["clips"]:
            aid=c["asset_id"]
            require(aid is not None,"Texte et sous-titres non qualifiés")
            kind=snapshot["assets"][aid]["kind"]
            if kind=="audio":
                continue # Moniteur explicitement muet.
            require(kind in ("video","image"),"Source visuelle non qualifiée")
            effects={k:v for k,v in c.get("effects",{}).items() if k in VISUAL and v!=DEFAULTS[k]}
            require(all(c[k]%step==0 for k in ("start","source_in","duration")),
                    "Clip hors grille image")
            segment={"asset_id":aid,"start":c["start"]//step,
                             "source_in":c["source_in"]//step,"duration":c["duration"]//step,
                             **({"kind":"image"} if kind=="image" else {}),
                             **({"effects":effects} if effects else {})}
            segments.append(segment)
            layers.setdefault(layer,[]).append(segment)
    require(0<len(segments)<=MAX_CLIPS,"Aperçu : 1 à 24 clips vidéo visibles")
    segments.sort(key=lambda c:c["start"])
    for clips in layers.values():
        clips.sort(key=lambda c:c["start"])
        cursor=0
        for c in clips:
            require(c["start"]>=cursor,"Superpositions sur une même piste interdites")
            cursor=c["start"]+c["duration"]
    layout={"width":width,"height":height,"fps_num":fps.numerator,"fps_den":fps.denominator,
            "total":end//step,"segments":segments}
    cursor=0
    for c in segments:
        if c["start"]<cursor:
            # Même ordre que le plan d'export : la dernière piste est au-dessus.
            layout["layers"]=[layers[k] for k in sorted(layers)]
            break
        cursor=c["start"]+c["duration"]
    if any(c.get("effects") or c.get("kind")=="image" for c in segments):
        layout["visual_layers"]=[layers[k] for k in sorted(layers)]
    return layout


def samples(layout):
    total=layout["total"]
    positions={0,total//2,total-1}
    for c in layout["segments"]:
        positions.update((c["start"],c["start"]+c["duration"]-1))
        if c["start"]:
            positions.add(c["start"]-1)
        if c["start"]+c["duration"]<total:
            positions.add(c["start"]+c["duration"])
    ordered=sorted(positions)
    if len(ordered)>MAX_FRAMES:
        ordered=[ordered[i*(len(ordered)-1)//(MAX_FRAMES-1)] for i in range(MAX_FRAMES)]
    return ordered


def validate_sources(layout,proxies):
    for c in layout["segments"]:
        aid=c["asset_id"]
        p=proxies.get(aid)
        if c.get("kind")=="image":
            require(p is not None and p["kind"]=="image" and p["path"].name==aid+".png"
                    and p["alpha"] is True and c["source_in"]==0,"Proxy image hors contrat")
            continue
        require(p is not None and p["kind"]=="video" and
                (p["fps_num"],p["fps_den"])==(layout["fps_num"],layout["fps_den"]) and
                p["frames"]>=c["source_in"]+c["duration"],"Proxy vidéo hors contrat")
        require(type(p["width"]) is int and type(p["height"]) is int and
                2<=p["width"]<=960 and 2<=p["height"]<=540,"Dimensions de proxy invalides")
        if p["width"]*layout["height"]!=p["height"]*layout["width"] and "layers" not in layout:
            layout["layers"]=[layout["segments"]]
        require(p["path"].name==aid+".mp4","Nom interne de proxy divergent")


def prepare_stills(layout,proxies,cancel,deadline):
    """Image fixe -> proxy vidéo opaque cadré, sans toucher aux originaux.

    La playlist existante conserve ses coupes exactes et son transport RGB.
    Les superpositions et la transparence entre pistes restent hors contrat.
    """
    needed={}
    for c in layout["segments"]:
        if c.get("kind")=="image":
            needed[c["asset_id"]]=max(needed.get(c["asset_id"],0),c["duration"])
    if not needed:
        return
    binary=shutil.which("ffmpeg")
    require(binary,"FFmpeg requis pour les images fixes")
    remaining=128*1024*1024
    for aid,frames in sorted(needed.items()):
        source=proxies[aid]["path"]
        target=source.with_suffix(".mp4")
        w,h=layout["width"],layout["height"]
        fps=f'{layout["fps_num"]}/{layout["fps_den"]}'
        require(remaining>4096,"Quota des images fixes atteint")
        # Fond noir explicite : alpha composé avant conversion YUV.
        graph=(f"[0:v]scale={w}:{h}:force_original_aspect_ratio=decrease:"
               f"force_divisible_by=2,format=rgba[fg];[1:v][fg]"
               "overlay=(W-w)/2:(H-h)/2:shortest=1,setsar=1[out]")
        run([binary,"-nostdin","-v","error","-n","-max_alloc","67108864",
             "-protocol_whitelist","file","-format_whitelist","image2","-f","image2",
             "-pattern_type","none","-loop","1","-framerate",fps,"-i",str(source),
             "-f","lavfi","-i",f"color=c=black:s={w}x{h}:r={fps}",
             "-filter_complex_threads","1","-filter_complex",graph,"-map","[out]",
             "-frames:v",str(frames),"-an","-c:v","libx264","-preset","ultrafast",
             "-g","1","-threads","1","-pix_fmt","yuv420p","-fs",str(remaining),str(target)],
            cancel,deadline,target=target,limit=remaining)
        remaining-=target.stat().st_size


def visible_segments(layout):
    """Composition neutre opaque : dernière piste visible prioritaire, comme l'export.
    Une coupe source est calculée pour chaque intervalle, sans décoder les pistes cachées.
    Le Tractor reste nécessaire pour la future composition alpha/effets.
    """
    if layout.get("composed"):
        return [{"asset_id":"0"*32,"start":0,"source_in":0,"duration":layout["total"]}]
    if "layers" not in layout:
        return layout["segments"]
    ordered=[c for layer in layout["layers"] for c in layer]
    edges=sorted({x for c in ordered for x in (c["start"],c["start"]+c["duration"])})
    result=[]
    for start,end in zip(edges,edges[1:]):
        clip=next((c for c in reversed(ordered) if c["start"]<=start<c["start"]+c["duration"]),None)
        if clip is None:
            continue
        segment={**clip,"start":start,"source_in":clip["source_in"]+start-clip["start"],"duration":end-start}
        result.append(segment)
    return result


def prepare_framing(layout,proxies,cancel,deadline):
    """Normalise les ratios dans une copie visuelle ; l'audio original du proxy reste intact."""
    binary=shutil.which("ffmpeg")
    remaining=128*1024*1024
    w,h=layout["width"],layout["height"]
    for aid,proxy in proxies.items():
        if proxy["kind"]!="video" or proxy["width"]*h==proxy["height"]*w:
            continue
        require(binary and remaining>4096,"Cadrage vidéo indisponible ou hors quota")
        source=proxy["path"]
        target=source.with_name(aid+".visual.mp4")
        run([binary,"-nostdin","-v","error","-n","-max_alloc","67108864",
             "-protocol_whitelist","file","-format_whitelist","mov","-f","mov",
             "-enable_drefs","0","-use_absolute_path","0","-i",str(source),
             "-map","0:v:0","-an","-sn","-dn","-filter_threads","1","-vf",
             f"scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1",
             "-c:v","libx264","-preset","ultrafast","-g","1","-threads","1",
             "-pix_fmt","yuv420p","-fs",str(remaining),str(target)],
            cancel,deadline,target=target,limit=remaining)
        from .project_proxies import probe
        ffprobe=shutil.which("ffprobe")
        require(ffprobe,"FFprobe requis")
        streams=probe(ffprobe,target,cancel,deadline)
        require(len(streams)==1 and streams[0].get("width")==w and streams[0].get("height")==h
                and int(streams[0].get("nb_frames",0))==proxy["frames"]
                and Fraction(streams[0]["avg_frame_rate"])==Fraction(layout["fps_num"],layout["fps_den"]),
                "Proxy cadré divergent")
        remaining-=target.stat().st_size
    layout["framed_assets"]=[aid for aid,p in proxies.items()
                             if p["kind"]=="video" and p["width"]*h!=p["height"]*w]


def prepare_visual(layout,proxies,cancel,deadline):
    if "visual_layers" in layout:
        from .project_visual import compose
        compose(layout,proxies,cancel,deadline)
    else:
        prepare_stills(layout,proxies,cancel,deadline)
        prepare_framing(layout,proxies,cancel,deadline)


def longest_gap(layout):
    if layout.get("dynamic"):
        return layout["total"]
    cursor=0
    longest=0
    for c in visible_segments(layout):
        longest=max(longest,c["start"]-cursor)
        cursor=c["start"]+c["duration"]
    return max(longest,layout["total"]-cursor)


def prepare_black(layout,folder,cancel,deadline):
    """Source noire explicite, même principe que le graphe du POC multipiste."""
    frames=longest_gap(layout)
    if not frames:
        return None
    ffmpeg=shutil.which("ffmpeg")
    require(ffmpeg,"FFmpeg requis pour les espaces noirs")
    target=folder/"background-black.mp4"
    source=f"color=c=black:s={layout['width']}x{layout['height']}:r={layout['fps_num']}/{layout['fps_den']}"
    limit=128*1024*1024
    run([ffmpeg,"-nostdin","-hide_banner","-loglevel","error","-n","-f","lavfi","-i",source,
         "-frames:v",str(frames),"-an","-c:v","libx264","-preset","ultrafast","-g","1",
         "-threads","2","-pix_fmt","yuv420p","-fs",str(limit),str(target)],
        cancel,deadline,target=target,limit=limit)
    return target


class Graph:
    """Playlist MLT réelle à coupes exactes, avec source noire explicite."""
    def __init__(self,mlt,layout,folder,black_path=None):
        self.mlt=mlt
        self.layout=layout
        self.repository=mlt.Factory().init(None)
        p=self.profile=mlt.Profile()
        p.set_explicit(1)
        p.set_width(layout["width"])
        p.set_height(layout["height"])
        p.set_frame_rate(layout["fps_num"],layout["fps_den"])
        p.set_progressive(1)
        p.set_sample_aspect(1,1)
        divisor=gcd(layout["width"],layout["height"])
        p.set_display_aspect(layout["width"]//divisor,layout["height"]//divisor)
        p.set_colorspace(709)
        self.playlist=mlt.Playlist(p)
        self.refs=[]
        required=longest_gap(layout)
        black=None
        if required:
            require(black_path is not None,"Source noire requise pour les espaces vides")
            black=mlt.Producer(p,"avformat",black_path.as_posix())
            require(black.is_valid() and black.get_length()>=required,"Source noire MLT invalide ou trop courte")
            black.set("audio_index",-1)
            self.refs.append(black)

        def append_black(count):
            if count:
                require(black is not None and self.playlist.append(black,0,count-1)==0,
                        "Espace noir MLT refusé")

        cursor=0
        for c in visible_segments(layout):
            append_black(c["start"]-cursor)
            suffix=".visual.mp4" if c["asset_id"] in layout.get("framed_assets",[]) else ".mp4"
            path=folder/("visual-composition.mp4" if layout.get("composed") else c["asset_id"]+suffix)
            source=mlt.Producer(p,"avformat",path.as_posix())
            require(source.is_valid() and source.get_length()>=c["source_in"]+c["duration"],
                    "Source MLT indisponible ou trop courte")
            source.set("audio_index",-1)
            require(self.playlist.append(source,c["source_in"],c["source_in"]+c["duration"]-1)==0,
                    "Coupe MLT refusée")
            self.refs.append(source)
            cursor=c["start"]+c["duration"]
        append_black(layout["total"]-cursor)
        require(self.playlist.get_length()==layout["total"],"Durée MLT divergente")

    def frame(self,pos):
        require(type(pos) is int and 0<=pos<self.layout["total"],"Image hors timeline")
        self.playlist.seek(pos)
        frame=self.playlist.get_frame()
        require(frame is not None and frame.is_valid(),"Image MLT indisponible")
        w,h=self.layout["width"],self.layout["height"]
        raw=bytes(frame.get_image(self.mlt.mlt_image_rgb,w,h))
        require(len(raw)==w*h*3,"Taille RGB divergente")
        return raw


def preview(session,snapshot,cancel=None):
    layout=plan(snapshot)
    first=manifest(session,snapshot)
    if layout is None:
        return {"revision":snapshot["revision"],"frames":[]}
    require(importlib.util.find_spec("mlt7") is not None,"MLT 7 requis dans le Python UCRT64")
    script=Path(__file__).resolve().parents[2]/"outils"/"parcours"/"studio_real_mlt.py"
    with prepared_proxies(session,snapshot,cancel=cancel) as proxies, tempfile.TemporaryDirectory(prefix="studio-real-mlt-") as directory:
        validate_sources(layout,proxies)
        prepare_visual(layout,proxies,cancel,time.monotonic()+120)
        folder=Path(directory)
        proxy_root=next(iter(proxies.values()))["path"].parent
        require(all(p["path"].parent==proxy_root for p in proxies.values()),"Dossier proxy divergent")
        (folder/"plan.json").write_text(json.dumps(layout),encoding="utf-8")
        deadline=time.monotonic()+90
        prepare_black(layout,folder,cancel,deadline)
        run([sys.executable,"-I",str(script),"--render",str(folder),str(proxy_root)],cancel,deadline)
        frames=[]
        size=layout["width"]*layout["height"]*3
        for pos in samples(layout):
            _check(cancel,deadline)
            path=folder/f"frame-{pos}.rgb"
            require(path.is_file() and path.stat().st_size==size,"Image de recette absente ou tronquée")
            frames.append((pos,path.read_bytes()))
        require(manifest(session,snapshot)==first,"Projet modifié pendant l'aperçu")
        _check(cancel,deadline)
        return {"revision":snapshot["revision"],"width":layout["width"],"height":layout["height"],
                "fps_num":layout["fps_num"],"fps_den":layout["fps_den"],"total":layout["total"],"frames":frames}
