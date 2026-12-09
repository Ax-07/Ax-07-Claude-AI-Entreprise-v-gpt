"""Lot 07F.1 : export FFmpeg de qualification, fixtures locales uniquement.

Ce lanceur ne lit aucun projet, ne crée aucun job E1 et ne publie rien.
"""
from array import array
import argparse
import json
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import sys
import tempfile
import time
import wave

native = runpy.run_path(str(Path(__file__).with_name("studio_native_editor.py")))
editor, ac, multi = (native[k] for k in ("editor","ac","multi"))
WIDTH, HEIGHT, FPS, RATE, FRAME, TICKS, SAMPLES = (
    native[k] for k in ("WIDTH","HEIGHT","FPS","RATE","FRAME","TICKS","SAMPLES"))
MAX_OUTPUT = 64*1024*1024


def table_expression(values, variable):
    """Table entière bornée, arbre équilibré de comparaisons FFmpeg.
    Aucun texte du document ne devient une expression.
    """
    if not values or len(values)>native["TOTAL"] or any(type(v) is not int for v in values):
        raise ValueError("Table d'export invalide")
    if variable not in ("n","round(t*30)"):
        raise ValueError("Variable d'export invalide")
    def build(lo,hi):
        if all(v==values[lo] for v in values[lo:hi]):
            return str(values[lo])
        mid=(lo+hi)//2
        return f"if(lt({variable},{mid}),{build(lo,mid)},{build(mid,hi)})"
    return build(0,len(values))


def video_tables(clip):
    start=clip["start"]//FRAME
    count=clip["duration"]//FRAME
    effects=clip.get("effects",{})
    rows=[]
    for i in range(count):
        fx=native["visual_at"](clip,start+i)
        x,y,w,h=native["fitted_rect"](fx)
        alpha=fx["opacity"]/100*native["fade_factor"](
            i,count,effects.get("video_in",0)/FRAME,effects.get("video_out",0)/FRAME)
        rows.append((int(x),int(y),int(w),int(h),max(0,min(255,round(alpha*255)))))
    return rows


def audio_control(clip, cancel_check=lambda: None):
    count=clip["duration"]//FRAME*SAMPLES
    fx=clip.get("effects",{})
    curves=clip.get("automation",{})
    values=zip(native["sample_values"](curves.get("volume"),count,fx.get("volume",100)),
               native["sample_values"](curves.get("gain_db"),count,fx.get("gain_db",0)))
    result=array("f")
    for i,(v,g) in enumerate(values):
        if i%2048 == 0:
            cancel_check()
        alpha=v/100*10**(g/20)*native["fade_factor"](
            i,count,fx.get("audio_in",0)*RATE/TICKS,fx.get("audio_out",0)*RATE/TICKS)
        result.extend((alpha,alpha))
    if sys.byteorder!="little":
        result.byteswap()
    return result.tobytes()


def tool(name):
    exe=shutil.which(name)
    if not exe:
        raise RuntimeError(name+" absent")
    return exe


def run(args, *, capture=False, timeout=120):
    return subprocess.run(args,stdin=subprocess.DEVNULL,check=True,timeout=timeout,
                          stdout=subprocess.PIPE if capture else subprocess.DEVNULL).stdout


def ffmpeg(*args):
    return [tool("ffmpeg"),"-hide_banner","-loglevel","error","-nostdin",*args]


def graph_option(path,runner=run):
    version=runner([tool("ffmpeg"),"-version"],capture=True).decode("utf-8","replace")
    major=re.search(r"ffmpeg version (?:n)?(\d+)",version)
    return ["-/filter_complex" if major and int(major[1])>=7 else "-filter_complex_script",str(path)]


def compile_fixture(doc, folder, cancel_check=lambda: None, runner=run):
    """Graphe indépendant de MLT, à partir de la fixture validée.
    Les seules sources admises sont les quatre fichiers synthétiques connus.
    """
    cancel_check()
    native["plan"](doc)
    clips={c["id"]:c for track in doc["tracks"] for c in track["clips"]}
    end=max((c["start"]+c["duration"] for c in clips.values()),default=0)//FRAME
    if not 0<end<=native["TOTAL"] or len(clips)>24:
        raise ValueError("Export de qualification : 1 à 360 images, 24 clips maximum")
    duration=f"{end/FPS:.9f}"
    args=ffmpeg("-n","-filter_complex_threads","1","-f","lavfi","-i",
                f"color=c=black:s={WIDTH}x{HEIGHT}:r={FPS}:d={duration}")
    filters=["[0:v]settb=1/30,setpts=N,setsar=1,format=yuv420p[vbase0]"]
    previous="vbase0"
    index=1
    for n,(cid,segment,fx) in enumerate(native["visual_entries"](doc)):
        cancel_check()
        name,start,source,count=segment
        rows=video_tables(clips[cid])
        mask=folder/f"alpha-{n}.raw"
        mask.write_bytes(b"".join(bytes([row[4]])*4 for row in rows))
        args+=["-protocol_whitelist","file","-i",str(folder/name),
               "-f","rawvideo","-pixel_format","gray","-video_size","2x2",
               "-framerate",str(FPS),"-i",str(mask)]
        filters.append(f"[{index}:v]trim=start_frame={source}:end_frame={source+count},"
                       f"settb=1/30,setpts=N,format=yuv420p[src{n}]")
        filters.append(f"[{index+1}:v]scale={WIDTH}:{HEIGHT}:flags=neighbor:"
                       f"in_range=full:out_range=full,format=gray,settb=1/30,setpts=N[alpha{n}]")
        rotate=native["ROTATION_FILTERS"].get(fx["rotation"],"")
        w=table_expression([row[2] for row in rows],"n")
        h=table_expression([row[3] for row in rows],"n")
        filters.append(f"[src{n}][alpha{n}]alphamerge,"+(rotate+"," if rotate else "")+
                       f"scale=w='{w}':h='{h}':eval=frame:flags=bilinear,setsar=1,"
                       f"settb=1/30,setpts=N+{start}[layer{n}]")
        # Table en temps global : les branches hors clip ne sont jamais affichées.
        x=table_expression([rows[0][0]]*start+[row[0] for row in rows],"round(t*30)")
        y=table_expression([rows[0][1]]*start+[row[1] for row in rows],"round(t*30)")
        target=f"vbase{n+1}"
        filters.append(f"[{previous}][layer{n}]overlay=x='{x}':y='{y}':eval=frame:"
                       f"eof_action=pass:repeatlast=0:enable='gte(round(t*30),{start})*lt(round(t*30),{start+count})'[{target}]")
        previous=target
        index+=2
    filters.append(f"[{previous}]format=yuv420p[vout]")
    filters.append(f"anullsrc=r={RATE}:cl=stereo,atrim=end_sample={end*SAMPLES}[silence]")
    labels=["[silence]"]
    n=0
    for track in reversed(doc["tracks"]):
        if track["type"]!="audio" or track["muted"]:
            continue
        for c in sorted(track["clips"],key=lambda item:item["start"]):
            control=folder/f"gain-{n}.raw"
            cancel_check()
            control.write_bytes(audio_control(c,cancel_check))
            args+=["-protocol_whitelist","file","-i",str(folder/native["FILES"][c["asset_id"]]),
                   "-f","f32le","-ar",str(RATE),"-ac","2","-i",str(control)]
            source=c["source_in"]//FRAME*SAMPLES
            count=c["duration"]//FRAME*SAMPLES
            delay=c["start"]//FRAME*SAMPLES
            filters.append(f"[{index}:a]atrim=start_sample={source}:end_sample={source+count},"
                           f"asetpts=N/SR/TB,aformat=sample_fmts=fltp:channel_layouts=stereo[asrc{n}]")
            filters.append(f"[{index+1}:a]aformat=sample_fmts=fltp:channel_layouts=stereo,"
                           f"asetpts=N/SR/TB[gain{n}]")
            filters.append(f"[asrc{n}][gain{n}]amultiply,adelay={delay}S:all=1[a{n}]")
            labels.append(f"[a{n}]")
            n+=1
            index+=2
    filters.append("".join(labels)+f"amix=inputs={len(labels)}:duration=first:normalize=0,"
                   "alimiter=limit=0.95:level=0:latency=1[aout]" if len(labels)>1 else "[silence]anull[aout]")
    graph=folder/"export.ffgraph"
    graph.write_text(";\n".join(filters),encoding="ascii")
    output=folder/"automation.mp4"
    args+=graph_option(graph,runner)+["-map","[vout]","-map","[aout]","-t",duration,
            "-c:v","libx264","-preset","veryfast","-crf","18","-threads","2","-pix_fmt","yuv420p",
            "-c:a","aac","-b:a","192k","-ar",str(RATE),"-ac","2","-movflags","+faststart",
            "-fs",str(MAX_OUTPUT),"-f","mp4",str(output)]
    return args,output,end


def demo_document():
    doc,assets=editor["fixture"]()
    model=editor["Timeline"](doc,assets,automation_enabled=True)
    vid,aud=doc["tracks"][0]["clips"][0]["id"],doc["tracks"][2]["clips"][0]["id"]
    def linear(a,b):
        return {"interpolation":"linear","points":[{"offset":0,"value":a},
                                                   {"offset":2*TICKS,"value":b}]}
    free={"interpolation":"bezier","points":[
        {"offset":0,"value":0,"in_value":0,"out_value":0,"out_time":0},
        {"offset":2*TICKS,"value":100000,"in_value":100000,"out_value":100000,
         "in_time":2*ac.DEFAULT_HANDLE}]}
    model.set_envelope(vid,"opacity",free)
    model.set_envelope(vid,"scale",linear(30000,60000))
    model.set_envelope(vid,"x",linear(28000,-20000))
    model.set_envelope(vid,"y",linear(-22000,18000))
    model.set_envelope(aud,"volume",free)
    model.set_envelope(aud,"gain_db",linear(-6000,0))
    model.set_fades(vid,0,TICKS//2)
    model.set_fades(aud,0,TICKS//2)
    return model.document


def read_frames(path,positions):
    expression="+".join(f"eq(n,{n})" for n in positions)
    raw=run(ffmpeg("-i",str(path),"-vf",f"select='{expression}'","-fps_mode","passthrough",
                   "-an","-threads","1","-pix_fmt","rgb24","-f","rawvideo","-"),capture=True)
    size=WIDTH*HEIGHT*3
    if len(raw)!=len(positions)*size:
        raise RuntimeError("Nombre d'images décodées inattendu")
    return {n:raw[i*size:(i+1)*size] for i,n in enumerate(positions)}


def verify_metadata(output,end,runner=run):
    info=json.loads(runner([tool("ffprobe"),"-v","error","-show_streams","-show_format",
                        "-of","json",str(output)],capture=True))
    video=[s for s in info["streams"] if s["codec_type"]=="video"]
    audio=[s for s in info["streams"] if s["codec_type"]=="audio"]
    if len(info["streams"])!=2 or len(video)!=1 or len(audio)!=1:
        raise RuntimeError("Flux d'export incorrects")
    v,a=video[0],audio[0]
    if ((v["codec_name"],v["width"],v["height"],v["avg_frame_rate"])!=("h264",WIDTH,HEIGHT,"30/1")
        or (a["codec_name"],a["sample_rate"],a["channels"])!=("aac",str(RATE),2)
        or abs(float(info["format"]["duration"])-end/FPS)>.1
        or not 0<output.stat().st_size<=MAX_OUTPUT):
        raise RuntimeError("Métadonnées d'export incorrectes")
    return info


def decode_pcm(output,end):
    raw=run(ffmpeg("-i",str(output),"-vn","-f","s16le","-ac","2","-ar",str(RATE),"-"),capture=True)
    pcm=array("h",raw)
    if sys.byteorder!="little":
        pcm.byteswap()
    if abs(len(pcm)//2-end*SAMPLES)>SAMPLES:
        raise RuntimeError("Durée audio décodée incorrecte")
    return pcm


def verify(folder,output,end):
    verify_metadata(output,end)
    positions=[15,60,75,90,105,119,135]
    actual=read_frames(output,positions)
    base=read_frames(folder/"base-proxy.mp4",positions)
    blue=read_frames(folder/"overlay-proxy.mp4",[0])[0]
    pcm=decode_pcm(output,end)
    def pixel(frame,x,y):
        k=(y*WIDTH+x)*3
        return frame[k:k+3]
    def alpha_at(local):
        if not 0<=local<60:
            return 0
        t=(local/60)**.5
        return t*t*(3-2*t)*min(1,(60-local)/15)
    measurements=[]
    for pos in positions:
        local=pos-60
        alpha=alpha_at(local)
        if 0<=local<60:
            f=local/60
            # Référence géométrique indépendante, valeurs entières comme le contrat natif.
            w=max(2,int(WIDTH*(30+30*f)//200)*2)
            h=max(2,int(HEIGHT*(30+30*f)//200)*2)
            x=(WIDTH-w)//2+round(WIDTH*(28-48*f)/100)
            y=(HEIGHT-h)//2+round(HEIGHT*(-22+40*f)/100)
            cx,cy=x+w//2,y+h//2
            samples=[(cx,cy,alpha)]
            for px,py in ((x+10,cy),(x+w-11,cy),(cx,y+10),(cx,y+h-11)):
                if 0<=px<WIDTH and 0<=py<HEIGHT:
                    samples.append((px,py,alpha))
            for px,py in ((x-10,cy),(x+w+10,cy),(cx,y-10),(cx,y+h+10)):
                if 0<=px<WIDTH and 0<=py<HEIGHT:
                    samples.append((px,py,0))
        else:
            samples=[(WIDTH//2,HEIGHT//2,0),(720,140,0)]
        error=0
        for x,y,opacity in samples:
            fg=pixel(blue,WIDTH//2,HEIGHT//2)
            bg=pixel(base[pos],x,y)
            observed=pixel(actual[pos],x,y)
            error=max(error,max(abs(observed[c]-(fg[c]*opacity+bg[c]*(1-opacity))) for c in range(3)))
        if error>35:
            raise RuntimeError(f"Composite export incorrect à {pos}: erreur {error:.2f}")
        expected=0
        if 0<=local<60:
            mid=local+.5
            expected=.08837*alpha_at(mid)*10**((-6+6*mid/60)/20)
        tone=multi["tone"](pcm,880,pos,frames=1)
        if abs(tone-expected)>.014:
            raise RuntimeError(f"Automation audio export incorrecte à {pos}: {tone:.4f} / {expected:.4f}")
        measurements.append({"frame":pos,"alpha":round(alpha,4),"max_rgb_error":round(error,3),
                             "tone_880":round(tone,5),"expected_tone_880":round(expected,5)})
    if abs(multi["tone"](pcm,440,15,frames=1)-.08837)>.012:
        raise RuntimeError("Tonalité de fond absente")
    return measurements


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check",action="store_true",help="Rendre et vérifier les fixtures (mode par défaut)")
    parser.add_argument("--output",type=Path,help="Conserver le MP4 synthétique vérifié (sans écrasement)")
    args=parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="studio-export-auto-") as temp:
        folder=Path(temp)
        multi["generate"](folder)
        start=time.perf_counter()
        command,output,end=compile_fixture(demo_document(),folder)
        run(command)
        elapsed=round((time.perf_counter()-start)*1000,2)
        measurements=verify(folder,output,end)
        if args.output is not None:
            # Ouverture exclusive : ne jamais écraser un fichier existant.
            # Le fichier source est fermé même si l'écriture échoue.
            with output.open("rb") as src, args.output.open("xb") as dest:
                shutil.copyfileobj(src,dest)
        print(json.dumps({"status":"ok","frames":end,"render_ms":elapsed,
                          "size":output.stat().st_size,"measurements":measurements,
                          "scope":"synthetic FFmpeg export; no production job or publication",
                          "output":str(args.output) if args.output else None},indent=2))
    return 0


if __name__=="__main__":
    try:
        sys.exit(main())
    except (ValueError,RuntimeError,OSError,subprocess.SubprocessError) as exc:
        print("Export automation non qualifié : "+str(exc),file=sys.stderr)
        sys.exit(1)
