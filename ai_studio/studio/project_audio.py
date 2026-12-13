"""08A.2.4.2 : mixage PCM de qualification et horloge audio rationnelle."""
from array import array
from fractions import Fraction
from pathlib import Path
import math
import shutil
import sys
import time

from .models import TICKS, require
from .effects import AUDIO, DEFAULTS
from .project_proxies import input_args, run
from .project_media_transport import _check

RATE=48000
TICK_SAMPLE=TICKS//RATE
MAX_CLIPS=24
MAX_PCM=300*RATE*4
MAX_DECODE=300*RATE*4
BLOCK=65536


def frame_sample(layout,pos):
    """Plancher de la position de trame en échantillons, sans cumul d'arrondi."""
    return pos*RATE*layout["fps_den"]//layout["fps_num"]


def total_samples(layout):
    n=layout["total"]*RATE*layout["fps_den"]
    return (n+layout["fps_num"]-1)//layout["fps_num"]


def audio_position(layout,origin,elapsed_us):
    sample=frame_sample(layout,origin)+max(0,elapsed_us)*RATE//1_000_000
    return min(layout["total"]-1,max(origin,sample*layout["fps_num"]//(RATE*layout["fps_den"])))


def audio_plan(snapshot,proxies,*,automation=None):
    clips=[]
    for track in snapshot["document"]["tracks"]:
        if track["hidden"] or track["muted"]:
            continue
        for c in track["clips"]:
            aid=c["asset_id"]
            p=proxies.get(aid)
            if p is None or not (p["kind"]=="audio" or p["kind"]=="video" and p["audio"]):
                continue
            effects={k:v for k,v in c.get("effects",{}).items() if k in AUDIO and v!=DEFAULTS[k]}
            curves={k:v for k,v in (automation or {}).get(c.get("id"),{}).items() if k in ("volume","gain_db")}
            require(automation is not None or not effects,"Effets audio non neutres non qualifiés")
            require(all(c[k]%TICK_SAMPLE==0 for k in ("start","source_in","duration")),
                    "Coupe audio hors grille PCM 48 kHz")
            clips.append({"asset_id":aid,"kind":p["kind"],"start":c["start"]//TICK_SAMPLE,
                          "source_in":c["source_in"]//TICK_SAMPLE,"duration":c["duration"]//TICK_SAMPLE,
                          **({"effects":effects} if effects else {}),**({"automation":curves} if curves else {})})
    require(len(clips)<=MAX_CLIPS,"Mixage limité à 24 clips audio actifs")
    return clips


def _decode(binary,root,folder,clips,cancel,deadline):
    """Décode une fois par média : longueur réelle contrôlée avant tout mixage."""
    sources={}
    remaining=MAX_DECODE
    for c in clips:
        aid=c["asset_id"]
        if aid in sources:
            continue
        source=root/(aid+(".wav" if c["kind"]=="audio" else ".mp4"))
        target=folder/(aid+".wav")
        require(remaining>4096,"Quota de décodage PCM atteint")
        run([binary,"-nostdin","-v","error","-n","-max_alloc","67108864",*input_args(source),
             "-map","0:a:0","-vn","-sn","-dn","-map_metadata","-1","-c:a","pcm_s16le",
             "-ar",str(RATE),"-ac","2","-f","wav","-fs",str(remaining),str(target)],
             cancel,deadline,target=target,limit=remaining)
        import wave
        with wave.open(str(target),"rb") as wav:
            require((wav.getframerate(),wav.getnchannels(),wav.getsampwidth())==(RATE,2,2),
                    "Source PCM divergente")
            samples=wav.getnframes()
            require(target.stat().st_size>=samples*4+44,"Source PCM tronquée")
        sources[aid]=(target,samples)
        remaining-=target.stat().st_size
    for c in clips:
        require(c["source_in"]+c["duration"]<=sources[c["asset_id"]][1],"Source audio trop courte")
    return sources


def filter_graph(clips,samples):
    chains=[]
    for i,c in enumerate(clips):
        end=c["source_in"]+c["duration"]
        chains.append(f"[{i}:a:0]atrim=start_sample={c['source_in']}:end_sample={end},"
                      f"asetpts=PTS-STARTPTS,adelay={c['start']}S:all=1[a{i}]")
    labels="".join(f"[a{i}]" for i in range(len(clips)))
    chains.append(f"{labels}amix=inputs={len(clips)}:duration=longest:normalize=0,"
                  f"apad=whole_len={samples},atrim=end_sample={samples}[out]")
    return ";".join(chains)


def mix(layout,root,folder,cancel,deadline):
    clips=layout.get("audio",[])
    samples=total_samples(layout)
    require(0<samples*4<=MAX_PCM,"Durée PCM hors limites")
    if not clips:
        return None
    require(all(c["start"]+c["duration"]<=samples for c in clips),"Clip audio hors montage")
    binary=shutil.which("ffmpeg")
    require(binary,"FFmpeg requis")
    sources=_decode(binary,root,folder,clips,cancel,deadline)
    target=folder/"mix-float.pcm"
    args=[binary,"-nostdin","-v","error","-n","-max_alloc","67108864","-filter_complex_threads","1"]
    animated=any(c.get("effects") or c.get("automation") for c in clips)
    if animated:
        from .render.automation_audio import write_controls,audio_filters
        # The render compiler expects ticks, whereas native transport uses samples.
        entries=[{**c,**{k:c[k]*TICK_SAMPLE for k in ("start","source_in","duration")}} for c in clips]
        controls=write_controls(entries,samples*TICK_SAMPLE,folder,check=lambda:_check(cancel,deadline))
        for c,gain in zip(clips,controls):
            args+=input_args(sources[c["asset_id"]][0])+["-protocol_whitelist","file","-f","f32le","-ar",str(RATE),"-ac","2","-i",str(gain)]
        graph=";".join(audio_filters(entries,samples*TICK_SAMPLE))
        label="[aout]"
    else:
        for c in clips:
            args+=input_args(sources[c["asset_id"]][0])
        graph=filter_graph(clips,samples)
        label="[out]"
    args+=["-filter_complex",graph,"-map",label,"-c:a","pcm_f32le",
           "-ar",str(RATE),"-ac","2","-f","f32le","-fs",str(samples*8+4096),str(target)]
    run(args,cancel,deadline,target=target,limit=samples*8+4096)
    require(target.stat().st_size==samples*8,"Durée du mixage divergente")
    # Refus de l'écrêtage : pas de normalisation silencieuse des niveaux.
    with target.open("rb") as source:
        while raw:=source.read(BLOCK):
            _check(cancel,deadline)
            values=array("f")
            values.frombytes(raw)
            if sys.byteorder!="little":
                values.byteswap()
            require(all(math.isfinite(v) and abs(v)<=1 for v in values),"Mixage écrêté ou invalide")
    output=folder/"mix.pcm"
    run([binary,"-nostdin","-v","error","-n","-protocol_whitelist","file","-format_whitelist","f32le",
         "-f","f32le","-ar",str(RATE),"-ac","2","-i",str(target),"-c:a","pcm_s16le",
         "-f","s16le",str(output)],cancel,deadline,target=output,limit=samples*4+4096)
    require(output.stat().st_size==samples*4,"Longueur PCM divergente")
    _check(cancel,deadline)
    return output.read_bytes()
