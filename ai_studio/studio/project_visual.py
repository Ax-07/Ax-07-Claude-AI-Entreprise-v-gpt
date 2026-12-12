"""Composition visuelle préparée, bornée et décodée ensuite par MLT.

Le chemin playlist neutre reste indépendant. Aucun filtre ni chemin utilisateur.
"""
from fractions import Fraction
import shutil
from .models import require, TICKS
from .effects import DEFAULTS
from .project_proxies import input_args, run, probe

LIMIT=128*1024*1024


def filters(layout):
    w,h=layout["width"],layout["height"]
    fps=Fraction(layout["fps_num"],layout["fps_den"])
    chains=["[0:v]setpts=PTS-STARTPTS,setsar=1,format=yuv420p[b0]"]
    for n,c in enumerate((c for layer in layout["visual_layers"] for c in layer),1):
        e={**DEFAULTS,**c.get("effects",{})}
        start,end=c["start"],c["start"]+c["duration"]
        sw,sh=max(2,w*e["scale"]//200*2),max(2,h*e["scale"]//200*2)
        rotation={0:"",90:"transpose=clock,",180:"hflip,vflip,",270:"transpose=cclock,"}[e["rotation"]]
        local=f"trim=start_frame={c['source_in']}:end_frame={c['source_in']+c['duration']},setpts=PTS-STARTPTS,"
        fx=f"colorchannelmixer=aa={e['opacity']/100:.6f},"
        if e["video_in"]:
            fx+=f"fade=t=in:st=0:d={e['video_in']/TICKS:.9f}:alpha=1,"
        if e["video_out"]:
            fx+=f"fade=t=out:st={float(Fraction(c['duration'],1)/fps)-e['video_out']/TICKS:.9f}:d={e['video_out']/TICKS:.9f}:alpha=1,"
        # Un clip vidéo neutre conserve les bandes noires du chemin playlist.
        opaque=c.get("kind")!="image" and not c.get("effects")
        pad="black" if opaque else "black@0"
        chains.append(f"[{n}:v]{local}{rotation}scale={sw}:{sh}:force_original_aspect_ratio=decrease:force_divisible_by=2,"
                      f"format=rgba,pad={sw}:{sh}:(ow-iw)/2:(oh-ih)/2:color={pad},setsar=1,"
                      f"{fx}setpts=PTS+{start}*{fps.denominator}/{fps.numerator}/TB[v{n}]")
        x,y=round(w*e["x"]/100),round(h*e["y"]/100)
        chains.append(f"[b{n-1}][v{n}]overlay=x=(W-w)/2+({x}):y=(H-h)/2+({y}):"
                      f"eof_action=pass:repeatlast=0:enable='gte(t,{float(Fraction(start,1)/fps)-0.000001:.9f})*lt(t,{float(Fraction(end,1)/fps)-0.000001:.9f})'[b{n}]")
    chains.append(f"[b{n}]format=yuv420p[out]")
    return ";".join(chains)


def compose(layout,proxies,cancel,deadline):
    binary,ffprobe=shutil.which("ffmpeg"),shutil.which("ffprobe")
    require(binary and ffprobe,"FFmpeg et FFprobe requis")
    w,h,total=layout["width"],layout["height"],layout["total"]
    fps=f'{layout["fps_num"]}/{layout["fps_den"]}'
    clips=[c for layer in layout["visual_layers"] for c in layer]
    require(0<len(clips)<=24,"Composition hors limites")
    root=next(iter(proxies.values()))["path"].parent
    target=root/"visual-composition.mp4"
    args=[binary,"-nostdin","-v","error","-n","-max_alloc","67108864",
          "-filter_complex_threads","1","-f","lavfi","-i",f"color=black:s={w}x{h}:r={fps}"]
    for c in clips:
        path=proxies[c["asset_id"]]["path"]
        if c.get("kind")=="image":
            args+=["-protocol_whitelist","file","-format_whitelist","image2","-f","image2",
                   "-pattern_type","none","-loop","1","-framerate",fps,"-threads","1","-i",str(path)]
        else:
            args+=["-threads","1",*input_args(path)]
    args+=["-filter_complex",filters(layout),"-map","[out]","-frames:v",str(total),
           "-an","-sn","-dn","-c:v","libx264","-preset","ultrafast","-g","1","-threads","1",
           "-pix_fmt","yuv420p","-fs",str(LIMIT),str(target)]
    run(args,cancel,deadline,target=target,limit=LIMIT)
    streams=probe(ffprobe,target,cancel,deadline)
    require(len(streams)==1 and streams[0].get("width")==w and streams[0].get("height")==h
            and streams[0].get("codec_name")=="h264" and int(streams[0].get("nb_frames",0))==total
            and Fraction(streams[0]["avg_frame_rate"])==Fraction(layout["fps_num"],layout["fps_den"]),
            "Composition visuelle divergente")
    layout["composed"]=True
