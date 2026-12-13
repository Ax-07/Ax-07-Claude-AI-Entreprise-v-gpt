"""Bounded stereo peak envelopes from verified immutable audio sources."""
from array import array
from collections import OrderedDict
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
from .models import TICKS, StudioError, require
from .file_identity import descriptor_identity
from .media import FORMATS
from .stream import verified_blob, CHUNK
from .render.ffmpeg import tool

RATE=8000
MAX_SECONDS=600
MAX_BINS=8192
CACHE=OrderedDict()
LOCK=threading.Lock()
SLOTS=threading.BoundedSemaphore(2)


def peaks(raw,bins):
    require(len(raw)%4==0 and len(raw)>0,"PCM invalide")
    samples=array("h")
    samples.frombytes(raw)
    if sys.byteorder!="little":
        samples.byteswap()
    frames=len(samples)//2
    bins=min(bins,frames)
    result=[]
    for i in range(bins):
        start=i*frames//bins
        end=(i+1)*frames//bins
        l=samples[2*start:2*end:2]
        r=samples[2*start+1:2*end:2]
        result.append([min(l),max(l),min(r),max(r)])
    return result


def waveform(cfg,store,aid):
    with verified_blob(store,aid) as (source,asset,identity):
        require(asset["kind"]=="audio","Source audio indépendante requise")
        duration=asset["duration_ticks"]
        require(0<duration<=MAX_SECONDS*TICKS,"Forme d’onde limitée à 10 minutes")
        key=(asset["sha256"],duration)
        with LOCK:
            cached=CACHE.get(key)
            if cached is not None:
                CACHE.move_to_end(key)
                return {**cached,"asset_id":aid}
        with tempfile.TemporaryDirectory(prefix="studio-wave-") as directory:
            path=Path(directory)/("source"+asset["suffix"])
            output=Path(directory)/"pcm.raw"
            digest=hashlib.sha256()
            with path.open("xb") as target:
                remaining=asset["size"]
                while remaining:
                    data=source.read(min(CHUNK,remaining))
                    require(bool(data),"Média tronqué")
                    digest.update(data)
                    target.write(data)
                    remaining-=len(data)
            require(digest.hexdigest()==key[0] and descriptor_identity(source.fileno())==identity,"Média altéré")
            demuxer=FORMATS[asset["suffix"]][0]
            args=[tool(cfg,"ffmpeg"),"-v","error","-nostdin","-n","-max_alloc","67108864",
                  "-protocol_whitelist","file","-format_whitelist",demuxer,"-threads","1","-f",demuxer,
                  "-i",str(path),"-map","0:a:0","-vn","-sn","-dn","-filter_threads","1",
                  "-ac","2","-ar",str(RATE),"-c:a","pcm_s16le","-f","s16le",
                  "-t",str(MAX_SECONDS),"-fs",str(MAX_SECONDS*RATE*4+4096),str(output)]
            try:
                subprocess.run(args,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=30,check=True)
                require(0<output.stat().st_size<=MAX_SECONDS*RATE*4,"PCM hors limites")
                raw=output.read_bytes()
            except (OSError,subprocess.SubprocessError):
                raise StudioError("Forme d’onde indisponible") from None
        frames=len(raw)//4
        require(abs(frames/RATE-duration/TICKS)<=.25,"Durée audio divergente")
        result={"schema":1,"sha256":key[0],"duration_ticks":duration,"peaks":peaks(raw,MAX_BINS)}
        with LOCK:
            CACHE[key]=result
            CACHE.move_to_end(key)
            while len(CACHE)>16:
                CACHE.popitem(last=False)
        return {**result,"asset_id":aid}


def serve(handler,cfg,store,aid):
    if (handler.headers.get("Sec-Fetch-Site") or "same-origin") not in ("same-origin","none") or handler.headers.get("Origin") not in (None,"http://"+handler.headers.get("Host","")):
        return handler._send(403,{"error":"Origine refusée"})
    if not SLOTS.acquire(blocking=False):
        return handler._send(503,{"error":"Calcul de formes d’onde occupé"})
    try:
        return handler._send(200,waveform(cfg,store,aid))
    finally:
        SLOTS.release()
