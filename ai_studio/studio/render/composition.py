"""Graphe généré uniquement à partir de valeurs numériques et labels internes."""
from ..models import TICKS
from ..effects import DEFAULTS
from ..rotation import scaled_rotation_filter


def secs(ticks):
    return f"{ticks/TICKS:.9f}"


def video_filters(plan, indexes):
    s = plan["settings"]
    w,h = s["width"],s["height"]
    fps = f'{s["fps_num"]}/{s["fps_den"]}'
    filters = ["[0:v]setpts=PTS-STARTPTS,setsar=1,format=yuv420p[base0]"]
    previous = "base0"
    for n,c in enumerate(plan["clips"]):
        if c["kind"] == "audio":
            continue
        start,end = secs(c["start"]),secs(c["start"]+c["duration"])
        target = f"base{n+1}"
        if c["kind"] in ("text","subtitle"):
            # Le texte reste dans un fichier UTF-8 privé, jamais dans le graphe.
            size=max(10,round(h*(.08 if c["kind"]=="text" else .05)))
            y="h*0.1" if c["kind"]=="text" else "h-text_h-h*0.08"
            filters.append(f"[{previous}]drawtext=fontfile=inputs-work/caption-font.ttf:textfile=inputs-work/caption-{n}.txt:"
                           f"expansion=none:fontsize={size}:fontcolor=white:box=1:boxcolor=black@0.65:"
                           f"x=(w-text_w)/2:y={y}:enable='gte(t,{start})*lt(t,{end})'[{target}]")
            previous=target
            continue
        i = indexes[n]
        trim = f'trim=start={secs(c["source_in"])}:duration={secs(c["duration"])}'
        e={**DEFAULTS,**c.get("effects",{})}
        if c.get("automation"):
            from .visual_automation import layer_filters
            filters.extend(layer_filters(plan,c,i,n,previous,target))
            previous=target
            continue
        if any(e[k]!=DEFAULTS[k] for k in ("scale","x","y","rotation","opacity","video_in","video_out")):
            sw,sh=max(2,w*e["scale"]//200*2),max(2,h*e["scale"]//200*2)
            geometry=scaled_rotation_filter(sw,sh,e["rotation"])
            fx=f"colorchannelmixer=aa={e['opacity']/100:.6f},"
            if e["video_in"]:
                fx+=f"fade=t=in:st=0:d={secs(e['video_in'])}:alpha=1,"
            if e["video_out"]:
                fx+=f"fade=t=out:st={secs(c['duration']-e['video_out'])}:d={secs(e['video_out'])}:alpha=1,"
            filters.append(f"[{i}:v:0]{trim},setpts=PTS-STARTPTS,fps={fps},{geometry}"
                           +fx+f"setpts=PTS+{start}/TB[v{n}]")
            x,y=round(w*e["x"]/100),round(h*e["y"]/100)
            filters.append(f"[{previous}][v{n}]overlay=x=(W-w)/2+({x}):y=(H-h)/2+({y}):"
                           f"eof_action=pass:repeatlast=0:enable='gte(t,{start})*lt(t,{end})'[{target}]")
            previous=target
            continue
        filters.append(f"[{i}:v:0]{trim},setpts=PTS-STARTPTS,fps={fps},"
                       f"scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2,"
                       f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1,format=yuv420p,"
                       f"setpts=PTS+{start}/TB[v{n}]")
        target = f"base{n+1}"
        filters.append(f"[{previous}][v{n}]overlay=eof_action=pass:repeatlast=0:"
                       f"enable='gte(t,{start})*lt(t,{end})'[{target}]")
        previous = target
    filters.append(f"[{previous}]format=yuv420p[vout]")
    return filters
