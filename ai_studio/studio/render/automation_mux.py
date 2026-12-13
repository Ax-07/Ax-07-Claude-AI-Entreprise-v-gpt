"""Isolated candidate MP4 assembly from normalized local proxies.

Not an E1 job or HTTP endpoint. Video is streamed through bounded lossless
FFV1 blocks, then encoded once; audio is mixed on one continuous clock.
"""
from fractions import Fraction
from pathlib import Path
import json
import re
import shutil
import tempfile
import time
import wave
from ..models import TICKS, integer, require
from ..project_proxies import run, probe, input_args
from ..project_media_transport import _check
from ..security import checked
from .automation_blocks import blocks, validate_long_layout
from .automation_audio import plan_audio, write_controls, audio_filters, RATE

MAX_TEMP=2*1024**3
MAX_OUTPUT=1024**3
MAX_BLOCKS=4000


def _graph_args(binary, path, cancel, deadline):
    version=run([binary,"-version"],cancel,deadline).decode("utf-8","replace")
    major=re.search(r"ffmpeg version (?:n)?(\d+)",version)
    return ["-/filter_complex" if major and int(major[1])>=7 else "-filter_complex_script",str(path)]


def _source(path,suffix):
    path=checked(Path(path),"file")
    require(path.is_file() and path.suffix.lower()==suffix,"Proxy local incompatible")
    return path.resolve()


def _seconds(value):
    return f"{float(value):.12f}"


def assemble(layout,video_paths,audio_clips,audio_paths,output,*,cancel=None,deadline=None,max_frames=360):
    """Output must be absent in an existing private directory.

    Paths are trusted caller-provided normalized proxies, never HTTP values.
    Audio sources are 48 kHz stereo WAV. All intermediate files are private
    and removed even on cancellation. Refuse an incomplete output.
    """
    validate_long_layout(layout)
    integer(max_frames,1,360)
    fps=Fraction(layout["fps_num"],layout["fps_den"])
    duration=Fraction(layout["total"],1)/fps
    total_ticks=int(duration*TICKS)
    samples,budget=plan_audio(audio_clips,total_ticks)
    require(len(video_paths)==len(layout["clips"]) and len(audio_paths)==len(audio_clips),"Sources divergentes")
    output=checked(Path(output),"file")
    require(not output.exists() and output.suffix.lower()==".mp4" and output.parent.is_dir(),"Sortie privée MP4 requise")
    binary,ffprobe=shutil.which("ffmpeg"),shutil.which("ffprobe")
    require(binary and ffprobe,"FFmpeg et FFprobe requis")
    deadline=time.monotonic()+1800 if deadline is None else deadline
    check=lambda:_check(cancel,deadline)
    videos=[]
    for c,path in zip(layout["clips"],video_paths):
        path=_source(path,".png" if c["kind"]=="image" else ".mp4")
        streams=probe(ffprobe,path,cancel,deadline)
        v=[s for s in streams if s.get("codec_type")=="video"]
        require(len(v)==1 and (v[0].get("width"),v[0].get("height"))==(c["width"],c["height"]),"Proxy vidéo divergent")
        if c["kind"]=="video":
            require(v[0].get("codec_name")=="h264" and Fraction(v[0]["avg_frame_rate"])==fps
                    and int(v[0].get("nb_frames",0))>=c["source_in"]+c["duration"],"Cadence ou durée source divergente")
        else:
            require(v[0].get("codec_name")=="png","Proxy PNG requis")
        videos.append(path)
    audios=[]
    for c,path in zip(audio_clips,audio_paths):
        path=_source(path,".wav")
        with wave.open(str(path),"rb") as wav:
            require((wav.getframerate(),wav.getnchannels(),wav.getsampwidth())==(RATE,2,2)
                    and wav.getnframes()>=(c["source_in"]+c["duration"])*RATE//TICKS,"Proxy PCM divergent")
        audios.append(path)
    with tempfile.TemporaryDirectory(prefix="studio-av-candidate-",dir=output.parent) as name:
        folder=Path(name)
        graph=folder/"graph.ffgraph"
        graph_args=_graph_args(binary,graph,cancel,deadline)
        prefix=[binary,"-nostdin","-v","error","-n","-filter_complex_threads","1"]
        used=budget
        names=[]
        fps_text=f"{fps.numerator}/{fps.denominator}"
        for n,block in enumerate(blocks(layout,max_frames=max_frames)):
            check()
            require(n<MAX_BLOCKS,"Trop de blocs de rendu")
            target=folder/f"block-{n:05d}.mkv"
            graph.write_text(";\n".join(block["filters"]),encoding="ascii")
            args=prefix+["-f","lavfi","-i",f"color=black:s={layout['width']}x{layout['height']}:r={fps_text}"]
            for src in block["inputs"]:
                c=layout["clips"][src["index"]]
                if c["kind"]=="image":
                    args+=["-loop","1","-framerate",fps_text]
                else:
                    args+=["-ss",_seconds(Fraction(src["source_in"],1)/fps)]
                args+=input_args(videos[src["index"]])
            remaining=MAX_TEMP-used
            require(remaining>4096,"Quota temporaire atteint")
            run(args+graph_args+["-map","[vout]","-frames:v",str(block["count"]),"-an",
                "-c:v","ffv1","-level","3","-threads","1","-pix_fmt","yuv420p","-fs",str(remaining),str(target)],
                cancel,deadline,target=target,limit=remaining)
            # FFV1 in Matroska has millisecond timestamps. Count decoded frames
            # and reconstruct exact rational timestamps at final encode.
            raw=run([ffprobe,"-v","error","-protocol_whitelist","file","-count_frames","-select_streams","v:0",
                     "-show_entries","stream=nb_read_frames","-of","json",str(target)],cancel,deadline)
            require(int(json.loads(raw)["streams"][0]["nb_read_frames"])==block["count"],"Bloc vidéo incomplet")
            used+=target.stat().st_size
            names.append(target.name)
        controls=write_controls(audio_clips,total_ticks,folder,check=check)
        mix=folder/"mix.f32"
        graph.write_text(";\n".join(audio_filters(audio_clips,total_ticks)),encoding="ascii")
        args=prefix[:]
        for path,gain in zip(audios,controls):
            args+=input_args(path)+["-protocol_whitelist","file","-f","f32le","-ar",str(RATE),"-ac","2","-i",str(gain)]
        remaining=MAX_TEMP-used
        require(samples*8+4096<remaining,"Quota PCM temporaire atteint")
        run(args+graph_args+["-map","[aout]","-c:a","pcm_f32le","-f","f32le","-fs",str(samples*8+4096),str(mix)],
            cancel,deadline,target=mix,limit=samples*8+4096)
        require(mix.stat().st_size==samples*8,"Mixage PCM incomplet")
        used+=mix.stat().st_size
        listing=folder/"blocks.txt"
        listing.write_text("ffconcat version 1.0\n"+"".join(f"file '{n}'\n" for n in names),encoding="ascii")
        candidate=folder/"candidate.mp4"
        limit=min(MAX_OUTPUT,MAX_TEMP-used)
        require(limit>4096,"Quota de sortie atteint")
        run(prefix+["-protocol_whitelist","file","-f","concat","-safe","1","-i",str(listing),
            "-protocol_whitelist","file","-f","f32le","-ar",str(RATE),"-ac","2","-i",str(mix),
            "-map","0:v:0","-map","1:a:0","-vf",f"settb={fps.denominator}/{fps.numerator},setpts=N",
            "-r",fps_text,"-fps_mode","cfr","-frames:v",str(layout["total"]),"-c:v","libx264",
            "-preset","veryfast","-crf","18","-threads","2","-pix_fmt","yuv420p","-c:a","aac","-b:a","192k",
            "-movflags","+faststart","-fs",str(limit),str(candidate)],cancel,deadline,target=candidate,limit=limit)
        streams=probe(ffprobe,candidate,cancel,deadline)
        v=[s for s in streams if s.get("codec_type")=="video"]
        a=[s for s in streams if s.get("codec_type")=="audio"]
        require(len(streams)==2 and len(v)==len(a)==1,"Flux MP4 divergents")
        require(v[0]["codec_name"]=="h264" and int(v[0]["nb_frames"])==layout["total"]
                and Fraction(v[0]["avg_frame_rate"])==fps
                and (v[0]["width"],v[0]["height"])==(layout["width"],layout["height"]),"Vidéo MP4 divergente")
        require(a[0]["codec_name"]=="aac" and a[0]["sample_rate"]==str(RATE) and a[0]["channels"]==2
                and abs(Fraction(a[0]["duration"])-Fraction(samples,RATE))<=Fraction(1024,RATE),"Audio MP4 divergent")
        check()
        # Exclusive publication: never overwrite an existing destination.
        try:
            with output.open("xb") as dst:
                try:
                    with candidate.open("rb") as src:
                        while data:=src.read(1024*1024):
                            check()
                            dst.write(data)
                except BaseException:
                    dst.close()
                    output.unlink(missing_ok=True)
                    raise
        except FileExistsError:
            raise
        return {"frames":layout["total"],"samples":samples,"blocks":len(names),"bytes":output.stat().st_size}
