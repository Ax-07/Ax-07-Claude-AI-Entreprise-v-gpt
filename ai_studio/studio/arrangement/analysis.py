"""H2: analyse locale échantillonnée, bornée, sans réseau."""
import array
from contextlib import contextmanager
import hashlib
import math
import sqlite3
import subprocess
import sys
import time
from ..file_identity import descriptor_identity
from ..media import FORMATS
from ..models import Conflict, StudioError, TICKS, require
from ..security import checked, directory
from ..render.ffmpeg import tool, audio_present
from ..render.process import managed_process, ProcessUnconfirmed
from ..render.worker import cleanup_inputs

FRAME_BYTES=32*18*3
MAX_VIDEO=120*FRAME_BYTES
MAX_AUDIO=30*8000*2
MAX_ANALYSIS_MEDIA=4
MAX_ANALYSIS_BYTES=128*1024*1024


@contextmanager
def workspace(store):
    root=directory(store.root/"analysis")
    lock=checked(root/"lock.sqlite3","file")
    checked(root/"lock.sqlite3-journal","file")
    conn=sqlite3.connect(lock,timeout=0,isolation_level=None)
    try:
        try:
            conn.execute("BEGIN EXCLUSIVE")
        except sqlite3.OperationalError:
            raise Conflict("Analyse approfondie déjà en cours") from None
        work=checked(root/"work","dir")
        require(not work.exists(),"Analyse précédente à examiner avant reprise")
        work.mkdir(mode=0o700)
        stopped=True
        try:
            yield work
        except ProcessUnconfirmed:
            stopped=False
            raise
        finally:
            if stopped:
                cleanup_inputs(work)
    finally:
        conn.close()


def sample(cfg,asset,path,work,mode,deadline):
    demuxer=FORMATS[asset["suffix"]][0]
    args=[tool(cfg,"ffmpeg"),"-hide_banner","-loglevel","error","-nostdin",
          "-max_alloc","67108864","-protocol_whitelist","file","-format_whitelist",demuxer,
          "-probesize","5000000","-analyzeduration","5000000","-threads","1","-f",demuxer]
    if demuxer=="mov":
        args+=["-enable_drefs","0","-use_absolute_path","0"]
    args+=["-i",str(path),"-t","30","-filter_threads","1"]
    if mode=="video":
        limit=MAX_VIDEO
        args+=["-map","0:v:0","-an","-sn","-dn","-vf","fps=4,scale=32:18,format=rgb24",
               "-frames:v","120","-c:v","rawvideo","-threads","1","-f","rawvideo"]
    else:
        limit=MAX_AUDIO
        args+=["-map","0:a:0","-vn","-sn","-dn","-ac","1","-ar","8000","-c:a","pcm_s16le","-f","s16le"]
    out=work/(asset["id"]+"-"+mode+".raw")
    args+=["-n",str(out.resolve())]
    try:
        with managed_process(args,subprocess.DEVNULL,subprocess.DEVNULL,cwd=work.parent.resolve()) as proc:
            while proc.poll() is None:
                require(time.monotonic()<deadline and (not out.exists() or out.stat().st_size<=limit),
                        "Analyse locale hors délai ou quota")
                time.sleep(.025)
            require(proc.returncode==0,"Décodage local impossible")
        require(0<out.stat().st_size<=limit,"Échantillon local invalide")
        return out.read_bytes()
    except OSError:
        raise StudioError("Analyse locale indisponible") from None


def scenes(raw):
    require(len(raw)%FRAME_BYTES==0,"Échantillon vidéo incomplet")
    frames=[raw[i:i+FRAME_BYTES] for i in range(0,len(raw),FRAME_BYTES)]
    cuts=[i*TICKS//4 for i,(a,b) in enumerate(zip(frames,frames[1:]),1)
          if sum(abs(x-y) for x,y in zip(a,b))>=45*FRAME_BYTES]
    return {"sample_ticks":len(frames)*TICKS//4,"scene_ticks":cuts}


def audio(raw):
    require(len(raw)%2==0,"Échantillon audio incomplet")
    data=array.array("h");data.frombytes(raw)
    if sys.byteorder!="little":
        data.byteswap()
    require(bool(data),"Échantillon audio vide")
    silent=[]
    for start in range(0,len(data)-1999,2000):
        block=data[start:start+2000]
        if sum(x*x for x in block)<=328**2*len(block):
            a=start*TICKS//8000;b=(start+2000)*TICKS//8000
            if silent and silent[-1][1]==a:
                silent[-1][1]=b
            else:
                silent.append([a,b])
    return {"sample_ticks":len(data)*TICKS//8000,"peak":max(abs(x) for x in data),
            "rms":round(math.sqrt(sum(x*x for x in data)/len(data))),"silences":silent}


def analyze(cfg,store,verified):
    require(1<=len(verified)<=MAX_ANALYSIS_MEDIA,"Analyse limitée à quatre médias")
    require(sum(a["size"] for _,a,_ in verified.values())<=MAX_ANALYSIS_BYTES,"Analyse hors quota")
    results={}
    with workspace(store) as work:
        deadline=time.monotonic()+60
        for aid,(source,asset,identity) in verified.items():
            require(time.monotonic()<deadline,"Analyse locale hors délai")
            result={"video":None,"audio":None}
            if asset["kind"]=="image":
                results[aid]=result
                continue
            path=work/(aid+asset["suffix"])
            h=hashlib.sha256();remaining=asset["size"];source.seek(0)
            with path.open("xb") as target:
                while remaining:
                    require(time.monotonic()<deadline,"Analyse locale hors délai")
                    chunk=source.read(min(128*1024,remaining))
                    require(bool(chunk),"Média tronqué")
                    target.write(chunk);h.update(chunk);remaining-=len(chunk)
            require(h.hexdigest()==asset["sha256"] and descriptor_identity(source.fileno())==identity,"Média modifié")
            if asset["kind"]=="video":
                result["video"]=scenes(sample(cfg,asset,path,work,"video",deadline))
            if asset["kind"]=="audio" or audio_present(cfg,asset,path):
                result["audio"]=audio(sample(cfg,asset,path,work,"audio",deadline))
            results[aid]=result
    return results
