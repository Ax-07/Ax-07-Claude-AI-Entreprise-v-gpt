"""Graphe généré uniquement à partir de valeurs numériques et labels internes."""
from ..models import TICKS


def secs(ticks):
    return f"{ticks/TICKS:.9f}"


def video_filters(plan, indexes):
    s = plan["settings"]
    w,h = s["width"],s["height"]
    fps = f'{s["fps_num"]}/{s["fps_den"]}'
    filters = [f"[0:v]setpts=PTS-STARTPTS,setsar=1,format=yuv420p[base0]"]
    previous = "base0"
    for n,c in enumerate(plan["clips"]):
        if c["kind"] == "audio":
            continue
        i = indexes[n]
        start,end = secs(c["start"]),secs(c["start"]+c["duration"])
        trim = f'trim=start={secs(c["source_in"])}:duration={secs(c["duration"])}'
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
