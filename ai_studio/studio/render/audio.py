"""Mixage stéréo à 48 kHz, pistes audio et audio embarqué des clips vidéo visibles."""
from ..models import TICKS
from .composition import secs
from ..effects import DEFAULTS


def audio_filters(plan, indexes, has_audio):
    filters = [f"anullsrc=r=48000:cl=stereo,atrim=duration={secs(plan['duration_ticks'])}[silence]"]
    labels = ["[silence]"]
    for n,c in enumerate(plan["clips"]):
        if c["muted"] or not has_audio[n]:
            continue
        i = indexes[n]
        delay = round(c["start"]*48000/TICKS)
        e={**DEFAULTS,**c.get("effects",{})}
        gain=e["volume"]/100 * 10**(e["gain_db"]/20)
        fx=f"volume={gain:.9f},"
        if e["audio_in"]:
            fx+=f"afade=t=in:st=0:d={secs(e['audio_in'])},"
        if e["audio_out"]:
            fx+=f"afade=t=out:st={secs(c['duration']-e['audio_out'])}:d={secs(e['audio_out'])},"
        filters.append(f"[{i}:a:0]atrim=start={secs(c['source_in'])}:duration={secs(c['duration'])},"
                       f"asetpts=PTS-STARTPTS,aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,"
                       +fx+f"adelay={delay}S:all=1[a{n}]")
        labels.append(f"[a{n}]")
    if len(labels)==1:
        filters.append("[silence]anull[aout]")
    else:
        filters.append("".join(labels)+f"amix=inputs={len(labels)}:duration=first:normalize=0,"
                       "alimiter=limit=0.95:level=0:latency=1[aout]")
    return filters
