"""08A.2.2 : proxies temporaires qualifiés, indépendants de Qt et MLT."""
from contextlib import contextmanager
from fractions import Fraction
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import wave

from .models import TICKS, StudioError, ident, require
from .media import FORMATS
from .project_local_transport import _snapshot
from .project_media_transport import prepared_media, manifest, _check
from .render.process import managed_process

MAX_SECONDS = 120
MAX_TOTAL_SECONDS = 300
MAX_OUTPUT = 512*1024*1024
MAX_LOG = 256*1024
DEADLINE = 300
RATE = 48000


def plan(snapshot):
    _snapshot(snapshot,ident(snapshot["id"]))
    doc=snapshot["document"]
    fps=Fraction(doc["settings"]["fps_num"],doc["settings"]["fps_den"])
    used={}
    for track in doc["tracks"]:
        for clip in track["clips"]:
            aid=clip["asset_id"]
            if aid is not None:
                used[aid]=max(used.get(aid,0),clip["source_in"]+clip["duration"])
    assets=snapshot["assets"]
    durations=[assets[aid]["duration_ticks"] for aid in used if assets[aid]["kind"]!="image"]
    require(all(t<=MAX_SECONDS*TICKS for t in durations)
            and sum(durations)<=MAX_TOTAL_SECONDS*TICKS,
            "Qualification : 120 s par média, 300 s cumulées maximum")
    return fps,used


def input_args(path):
    suffix=path.suffix.lower()
    require(suffix in FORMATS,"Format source incompatible")
    demuxer,_=FORMATS[suffix]
    args=["-protocol_whitelist","file","-format_whitelist",demuxer,
          "-probesize","5000000","-analyzeduration","5000000","-f",demuxer]
    if demuxer=="mov":
        args += ["-enable_drefs","0","-use_absolute_path","0"]
    return args+["-i",str(path)]


def run(args,cancel,deadline,*,target=None,limit=MAX_OUTPUT):
    _check(cancel,deadline)
    with tempfile.TemporaryFile() as stdout:
        try:
            with managed_process(args,stdout,subprocess.DEVNULL) as proc:
                while proc.poll() is None:
                    _check(cancel,deadline)
                    if stdout.tell()>MAX_LOG:
                        raise StudioError("Sortie outil trop volumineuse")
                    if target is not None and target.exists() and target.stat().st_size>=limit:
                        raise StudioError("Quota de proxy atteint")
                    time.sleep(.05)
                require(proc.returncode==0,"FFmpeg/FFprobe : média incompatible ou conversion échouée")
            _check(cancel,deadline)
            stdout.seek(0)
            raw=stdout.read(MAX_LOG+1)
            require(len(raw)<=MAX_LOG,"Sortie outil trop volumineuse")
            if target is not None:
                require(target.is_file() and 0<target.stat().st_size<limit,"Proxy vide ou hors quota")
            return raw
        except OSError:
            raise StudioError("Outil multimédia local indisponible") from None


def probe(binary,path,cancel,deadline):
    raw=run([binary,"-v","error","-max_alloc","67108864",*input_args(path),
             "-show_entries","stream=codec_type,codec_name,width,height,sample_aspect_ratio,avg_frame_rate,nb_frames,duration,sample_rate,channels,pix_fmt",
             "-of","json"],cancel,deadline)
    try:
        streams=json.loads(raw)["streams"]
        require(isinstance(streams,list) and 0<len(streams)<=16 and all(isinstance(s,dict) for s in streams),
                "Flux invalides")
        return streams
    except (KeyError,TypeError,ValueError,RecursionError):
        raise StudioError("Métadonnées multimédia invalides") from None


def ceil_ratio(value):
    return -(-value.numerator//value.denominator)


def command(binary,source,target,kind,fps,limit,has_audio=False):
    args=[binary,"-nostdin","-hide_banner","-loglevel","error","-n","-max_alloc","67108864",
          "-threads","2",*input_args(source),"-map_metadata","-1","-map_chapters","-1",
          "-filter_threads","1","-sn","-dn"]
    scale="scale=960:540:force_original_aspect_ratio=decrease:force_divisible_by=2,setsar=1"
    if kind=="video":
        args += ["-map","0:v:0","-vf",f"{scale},fps={fps.numerator}/{fps.denominator}",
                 "-c:v","libx264","-preset","ultrafast","-crf","20","-g","1","-bf","0",
                 "-pix_fmt","yuv420p","-maxrate","12M","-bufsize","12M","-threads","2"]
        if has_audio:
            args += ["-map","0:a:0","-c:a","aac","-b:a","192k","-ar",str(RATE),"-ac","2"]
        else:
            args += ["-an"]
        args += ["-f","mp4"]
    elif kind=="audio":
        args += ["-map","0:a:0","-vn","-c:a","pcm_s16le","-ar",str(RATE),"-ac","2","-f","wav"]
    else:
        require(kind=="image","Type inconnu")
        args += ["-map","0:v:0","-an","-vf",scale,"-frames:v","1","-c:v","png",
                 "-pix_fmt","rgba","-threads","1","-f","image2","-update","1"]
    return args+["-fs",str(limit),str(target)]


def validate_proxy(ffprobe,path,kind,fps,needed,duration,has_audio,cancel,deadline):
    streams=probe(ffprobe,path,cancel,deadline)
    videos=[s for s in streams if s.get("codec_type")=="video"]
    audio=[s for s in streams if s.get("codec_type")=="audio"]
    if kind=="audio":
        require(not videos and len(audio)==1 and audio[0].get("codec_name")=="pcm_s16le","Proxy audio divergent")
        try:
            with wave.open(str(path),"rb") as wav:
                require((wav.getframerate(),wav.getnchannels(),wav.getsampwidth())==(RATE,2,2),
                        "Format PCM divergent")
                samples=wav.getnframes()
                require(samples>=ceil_ratio(Fraction(needed*RATE,TICKS)) and
                        abs(Fraction(samples,RATE)-Fraction(duration,TICKS))<=Fraction(1,20),
                        "Durée PCM divergente")
                require(path.stat().st_size>=samples*4+44,"PCM tronqué")
        except (wave.Error,EOFError,OSError):
            raise StudioError("Proxy PCM illisible") from None
        return {"samples":samples,"rate":RATE,"channels":2}
    require(len(videos)==1 and len(audio)==int(has_audio),"Flux du proxy divergents")
    v=videos[0]
    width,height=v.get("width"),v.get("height")
    require(type(width) is int and type(height) is int and 2<=width<=960 and 2<=height<=540
            and width%2==height%2==0 and v.get("sample_aspect_ratio") in ("1:1",None),
            "Dimensions du proxy divergentes")
    if kind=="image":
        require(v.get("codec_name")=="png" and v.get("pix_fmt")=="rgba","Proxy image divergent")
        return {"width":width,"height":height,"alpha":True}
    require(v.get("codec_name")=="h264" and v.get("pix_fmt")=="yuv420p","Proxy vidéo divergent")
    try:
        frames=int(v["nb_frames"])
        actual=Fraction(v["avg_frame_rate"])
        require(actual==fps and frames>=ceil_ratio(Fraction(needed,TICKS)*fps)
                and abs(Fraction(frames,1)/fps-Fraction(duration,TICKS))<=1/fps,
                "Cadence ou durée vidéo divergente")
    except (KeyError,ValueError,TypeError,ZeroDivisionError):
        raise StudioError("Cadence ou durée vidéo divergente") from None
    if has_audio:
        require(audio[0].get("codec_name")=="aac" and audio[0].get("sample_rate")==str(RATE)
                and audio[0].get("channels")==2,"Audio vidéo divergent")
    return {"width":width,"height":height,"frames":frames,"fps_num":fps.numerator,
            "fps_den":fps.denominator,"audio":has_audio}


@contextmanager
def prepared_proxies(session,snapshot,*,cancel=None,cache=None):
    fps,used=plan(snapshot)
    first=manifest(session,snapshot)
    if not used:
        yield {}
        return
    ffmpeg,ffprobe=shutil.which("ffmpeg"),shutil.which("ffprobe")
    require(ffmpeg and ffprobe,"FFmpeg et FFprobe requis dans PATH")
    with prepared_media(session,snapshot,cancel=cancel) as sources, tempfile.TemporaryDirectory(prefix="studio-real-proxy-") as directory:
        folder=Path(directory)
        deadline=time.monotonic()+DEADLINE
        result={}
        remaining=MAX_OUTPUT
        for aid,needed in sorted(used.items()):
            _check(cancel,deadline)
            source=sources[aid]
            asset=snapshot["assets"][aid]
            kind=asset["kind"]
            target=folder/(aid+{"video":".mp4","audio":".wav","image":".png"}[kind])
            row=first["media"].get(aid) if cache is not None else None
            key=("proxy-v1",row["sha256"],row["size"],row["suffix"],kind,asset["duration_ticks"],fps.numerator,fps.denominator,ffmpeg) if cache is not None and row else None
            cached=cache.restore(key,target,cancel,deadline) if key is not None else None
            if cached is not None:
                size=target.stat().st_size
                require(0<size<remaining,"Quota de proxy atteint")
                meta=validate_proxy(ffprobe,target,kind,fps,needed,asset["duration_ticks"],cached.get("audio",False),cancel,deadline)
                remaining-=size
                result[aid]={"path":target,"kind":kind,"bytes":size,**meta}
                continue
            streams=probe(ffprobe,source,cancel,deadline)
            videos=[s for s in streams if s.get("codec_type")=="video"]
            audios=[s for s in streams if s.get("codec_type")=="audio"]
            if kind in ("image","video"):
                require(len(videos)==1 and len(audios)<=int(kind=="video"),"Sources multiples non qualifiées")
                v=videos[0]
                require(v.get("sample_aspect_ratio") in ("1:1","0:1","N/A",None)
                        and type(v.get("width")) is int and type(v.get("height")) is int
                        and 0<v["width"]<=8192 and 0<v["height"]<=8192,
                        "Dimensions ou pixels non carrés non qualifiés")
            else:
                require(len(audios)==1,"Sources audio multiples non qualifiées")
            has_audio=kind=="video" and bool(audios)
            require(remaining>4096,"Quota de proxy atteint")
            run(command(ffmpeg,source,target,kind,fps,remaining,has_audio),cancel,deadline,target=target,limit=remaining)
            meta=validate_proxy(ffprobe,target,kind,fps,needed,asset["duration_ticks"],has_audio,cancel,deadline)
            if key is not None:
                cache.remember(key,target,meta,cancel,deadline)
            size=target.stat().st_size
            remaining-=size
            result[aid]={"path":target,"kind":kind,"bytes":size,**meta}
        _check(cancel,deadline)
        require(manifest(session,snapshot)==first,"Projet modifié pendant la conversion")
        _check(cancel,deadline)
        yield result


def verify_proxies(session,snapshot,cancel=None):
    with prepared_proxies(session,snapshot,cancel=cancel) as result:
        report={"revision":snapshot["revision"],"bytes":sum(r["bytes"] for r in result.values()),
                "count":len(result),"media":[{k:v for k,v in r.items() if k!="path"} for r in result.values()]}
    return report
