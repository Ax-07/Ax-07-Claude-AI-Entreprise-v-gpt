"""Candidate audio automation, continuous 48 kHz clock, independent of video blocks.

Inputs must already be normalized stereo PCM at 48 kHz. No production API writes.
Gain files are streamed in bounded chunks; the caller owns a private temporary directory.
"""
from array import array
from fractions import Fraction
import math
import sys
from ..models import TICKS, integer, require
from ..effects import validate_effects
from ..automation_curves import AUDIO, UNIT, MAX_DOCUMENT_POINTS, validate_envelopes, evaluate, segment_mode

RATE=48000
STEP=TICKS//RATE
MAX_SAMPLES=600*RATE
MAX_CONTROL_BYTES=512*1024*1024
CHUNK=4096


def validate_clip(clip):
    require(clip.get("kind") in ("audio","video"),"Source audio requise")
    for key in ("start","source_in","duration"):
        n=integer(clip[key],1 if key=="duration" else 0,6*3600*TICKS)
        require(n%STEP==0,"Coupe hors grille PCM")
    require((clip["start"]+clip["duration"])//STEP<=MAX_SAMPLES,"Durée audio hors limites")
    e=validate_effects(clip.get("effects",{}),clip["duration"],clip["kind"])
    curves=clip.get("automation",{})
    require(isinstance(curves,dict),"Automation invalide")
    # Embedded video audio is static under the current v3 schema.
    count=validate_envelopes(curves,clip["duration"],AUDIO if clip["kind"]=="audio" else ())
    return e,curves,count


def _values(curve,default,start,count):
    """Fast linear/hold path; Bézier uses canonical evaluator, with original time."""
    if curve is None:
        for _ in range(count):
            yield default
        return
    points=curve["points"]
    index=0
    for sample in range(start,start+count):
        tick=sample*STEP
        while index+1<len(points) and tick>=points[index+1]["offset"]:
            index+=1
        left=points[index]
        if tick<=left["offset"] or index==len(points)-1:
            yield left["value"]/UNIT
        else:
            right=points[index+1]
            mode=segment_mode(curve,left)
            if mode=="hold":
                yield left["value"]/UNIT
            elif mode=="linear":
                yield (left["value"]+(right["value"]-left["value"])*(tick-left["offset"])/(right["offset"]-left["offset"]))/UNIT
            else:
                yield float(evaluate(curve,tick))/UNIT


def gain_chunks(clip, *, start=0, count=None, chunk=CHUNK, check=lambda:None):
    """Little-endian interleaved stereo float32 gain, not audio samples."""
    e,curves,_=validate_clip(clip)
    total=clip["duration"]//STEP
    integer(start,0,total)
    count=total-start if count is None else integer(count,0,total-start)
    integer(chunk,1,CHUNK)
    for a in range(start,start+count,chunk):
        check()
        n=min(chunk,start+count-a)
        result=array("f")
        for i,(v,g) in enumerate(zip(_values(curves.get("volume"),e["volume"],a,n),
                                    _values(curves.get("gain_db"),e["gain_db"],a,n)),a):
            tick=i*STEP
            fade=min(1,tick/e["audio_in"]) if e["audio_in"] else 1
            if e["audio_out"]:
                fade=min(fade,(clip["duration"]-tick)/e["audio_out"])
            gain=v/100*10**(g/20)*fade
            require(math.isfinite(gain) and 0<=gain<=4,"Gain invalide")
            result.extend((gain,gain))
        if sys.byteorder!="little":
            result.byteswap()
        yield result.tobytes()
    check()


def plan_audio(clips,total_ticks):
    """Caller supplies only audible clips; indexes follow caller input order."""
    integer(total_ticks,STEP,MAX_SAMPLES*STEP)
    total=(total_ticks+STEP-1)//STEP
    require(isinstance(clips,list) and len(clips)<=24,"Nombre de clips audio invalide")
    budget=points=0
    for c in clips:
        _,_,n=validate_clip(c)
        points+=n
        budget+=c["duration"]//STEP*8
        require(c["start"]+c["duration"]<=total_ticks,"Clip audio hors montage")
    require(points<=MAX_DOCUMENT_POINTS and budget<=MAX_CONTROL_BYTES,"Quota automation audio dépassé")
    return total,budget


def write_controls(clips,total_ticks,folder,*,check=lambda:None):
    """Exclusive file creation; remove this invocation's files on any failure."""
    plan_audio(clips,total_ticks)
    paths=[]
    try:
        for i,c in enumerate(clips):
            path=folder/f"automation-gain-{i}.f32"
            with path.open("xb") as target:
                paths.append(path)
                for data in gain_chunks(c,check=check):
                    target.write(data)
            require(path.stat().st_size==c["duration"]//STEP*8,"Contrôle PCM incomplet")
        return paths
    except BaseException:
        for path in paths:
            path.unlink(missing_ok=True)
        raise


def audio_filters(clips,total_ticks,*,limit=True):
    """Inputs alternate normalized PCM source and stereo float32 gain file.

    A single timeline mix preserves sample alignment and limiter state across
    video block boundaries. The non-limited path is for diagnostics only.
    """
    total,_=plan_audio(clips,total_ticks)
    filters=[f"anullsrc=r={RATE}:cl=stereo,atrim=end_sample={total},asetpts=N/SR/TB[silence]"]
    labels=["[silence]"]
    for i,c in enumerate(clips):
        source,count,delay=(c[k]//STEP for k in ("source_in","duration","start"))
        filters.append(f"[{2*i}:a:0]atrim=start_sample={source}:end_sample={source+count},"
                       f"asetpts=N/SR/TB,aformat=sample_fmts=fltp:channel_layouts=stereo[src{i}]")
        filters.append(f"[{2*i+1}:a:0]atrim=end_sample={count},asetpts=N/SR/TB,"
                       f"aformat=sample_fmts=fltp:channel_layouts=stereo[gain{i}]")
        filters.append(f"[src{i}][gain{i}]amultiply,adelay={delay}S:all=1[a{i}]")
        labels.append(f"[a{i}]")
    chain="".join(labels)+f"amix=inputs={len(labels)}:duration=first:normalize=0" if clips else "[silence]anull"
    if clips and limit:
        chain+=",alimiter=limit=0.95:level=0:latency=1"
    filters.append(chain+f",atrim=end_sample={total},asetpts=N/SR/TB[aout]")
    return filters
