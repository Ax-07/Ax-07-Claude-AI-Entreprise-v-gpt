"""Commandes locales bornées, sans shell, et validation FFprobe."""
import json
import math
import re
import subprocess
from fractions import Fraction
from pathlib import Path

from ...video import _which
from ..media import FORMATS
from ..models import StudioError, TICKS, require
from .composition import secs, video_filters
from .audio import audio_filters

MAX_OUTPUT = 1024*1024*1024


def tool(cfg, name):
    value = _which(cfg, name)
    require(value, name+" introuvable")
    return str(Path(value).absolute())


def graph_file_option(binary):
    """Select the file-loading syntax for the actual configured FFmpeg binary."""
    try:
        result=subprocess.run([binary,"-version"],stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                              check=True,timeout=10)
        require(len(result.stdout)<=128000,"Version FFmpeg invalide")
    except (OSError,subprocess.SubprocessError):
        raise StudioError("Impossible de déterminer la version FFmpeg") from None
    match=re.search(rb"ffmpeg version (?:n)?(\d+)",result.stdout)
    require(match is not None,"Version FFmpeg non reconnue")
    return "-/filter_complex" if int(match[1])>=7 else "-filter_complex_script"


def input_options(clip, path, fps):
    demuxer = FORMATS[clip["suffix"]][0]
    args = ["-protocol_whitelist","file","-max_alloc","67108864"]
    if clip["kind"] == "image":
        args += ["-f","image2","-pattern_type","none","-loop","1","-framerate",fps,
                 "-t",secs(clip["duration"])]
    else:
        args += ["-f",demuxer]
        if demuxer == "mov":
            args += ["-enable_drefs","0","-use_absolute_path","0"]
    return args+["-i",str(path)]


def probe_json(cfg, args):
    try:
        proc = subprocess.run([tool(cfg,"ffprobe"),"-v","error","-max_alloc","67108864",
                               "-protocol_whitelist","file",*args,"-of","json"],
                              stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                              check=True,timeout=25)
        require(len(proc.stdout)<=128000,"Métadonnées de rendu trop volumineuses")
        return json.loads(proc.stdout)
    except (OSError,ValueError,subprocess.SubprocessError) as exc:
        if isinstance(exc,StudioError):
            raise
        raise StudioError("FFprobe : média illisible") from None


def audio_present(cfg, clip, path):
    if clip["kind"] == "image":
        return False
    demuxer = FORMATS[clip["suffix"]][0]
    args = ["-f",demuxer]
    if demuxer == "mov":
        args += ["-enable_drefs","0","-use_absolute_path","0"]
    result = probe_json(cfg,args+["-i",str(path),"-select_streams","a:0","-show_entries","stream=codec_type"])
    present = any(s.get("codec_type")=="audio" for s in result.get("streams",[]))
    require(present or clip["kind"]!="audio","Piste audio source absente")
    return present


def command(cfg, plan, paths, has_audio, output, *, controls=None, graph_path=None):
    s=plan["settings"]
    fps=f'{s["fps_num"]}/{s["fps_den"]}'
    duration=secs(plan["duration_ticks"])
    args=[tool(cfg,"ffmpeg"),"-hide_banner","-loglevel","error","-nostdin","-n",
          "-filter_complex_threads","1","-f","lavfi","-i",
          f'color=c=black:s={s["width"]}x{s["height"]}:r={fps}:d={duration}']
    indexes={}
    for n,c in enumerate(plan["clips"]):
        if c["kind"] in ("text","subtitle"):
            continue
        indexes[n]=len(indexes)+1
        args+=input_options(c,paths[c["asset_id"]].resolve(),fps)
    gain_indexes={}
    for n,path in sorted((controls or {}).items()):
        require(has_audio[n],"Source audio animée absente")
        gain_indexes[n]=len(indexes)+1+len(gain_indexes)
        args+=["-protocol_whitelist","file","-format_whitelist","f32le","-f","f32le","-ar","48000","-ac","2","-i",str(path.resolve())]
    graph=";".join(video_filters(plan,indexes)+audio_filters(plan,indexes,has_audio,gain_indexes))
    if graph_path is not None:
        # Private, exclusively created graph file: avoid the Windows command-line limit.
        with graph_path.open("x",encoding="ascii") as target:
            target.write(graph)
        graph_args=[graph_file_option(args[0]),str(graph_path.resolve())]
    else:
        require(len(graph)<=16000,"Graphe long : fichier de filtres privé requis")
        graph_args=["-filter_complex",graph]
    return args+graph_args+["-map","[vout]","-map","[aout]",
                 "-t",duration,"-r",fps,"-c:v","libx264","-preset",s["preset"],"-crf",str(s["crf"]),
                 "-threads","2","-pix_fmt","yuv420p","-c:a","aac","-b:a",s["audio_bitrate"],
                 "-ar","48000","-ac","2","-movflags","+faststart","-fs",str(MAX_OUTPUT),
                 "-progress","pipe:1","-nostats","-f","mp4",str(output.resolve())]


def validate_output(cfg, plan, output):
    from ..security import checked,digest
    path=checked(output,"file")
    require(path.is_file() and 0<path.stat().st_size<=MAX_OUTPUT,"Export vide ou hors quota")
    result=probe_json(cfg,["-f","mov","-enable_drefs","0","-use_absolute_path","0","-i",str(path),
                           "-show_entries","stream=codec_type,codec_name,width,height,avg_frame_rate,sample_rate,channels:format=duration"])
    streams=result.get("streams",[])
    v=[s for s in streams if s.get("codec_type")=="video"]
    a=[s for s in streams if s.get("codec_type")=="audio"]
    s=plan["settings"]
    try:
        require(len(streams)==2 and len(v)==len(a)==1,"Flux de sortie invalides")
        require(v[0]["codec_name"]=="h264" and a[0]["codec_name"]=="aac","Codecs de sortie invalides")
        require((v[0]["width"],v[0]["height"])==(s["width"],s["height"]),"Dimensions de sortie invalides")
        require(Fraction(v[0]["avg_frame_rate"])==Fraction(s["fps_num"],s["fps_den"]),"Cadence de sortie invalide")
        require(a[0]["sample_rate"]=="48000" and a[0]["channels"]==2,"Audio de sortie invalide")
        duration=float(result["format"]["duration"])
        require(math.isfinite(duration) and abs(duration-plan["duration_ticks"]/TICKS)<=max(.1,2*s["fps_den"]/s["fps_num"]),
                "Durée de sortie invalide")
    except (KeyError,ValueError,ZeroDivisionError,TypeError) as exc:
        if isinstance(exc,StudioError):
            raise
        raise StudioError("Métadonnées de sortie invalides") from None
    return {"sha256":digest(path),"size":path.stat().st_size,"duration":duration,
            "width":s["width"],"height":s["height"],"fps_num":s["fps_num"],"fps_den":s["fps_den"]}
