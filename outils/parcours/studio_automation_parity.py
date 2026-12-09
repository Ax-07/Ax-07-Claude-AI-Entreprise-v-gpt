"""Recette 07F.2 : comparaison MLT / MP4 FFmpeg sur fixtures, sans publication.

--ffmpeg-only vérifie le rendu de chaque scénario sans prétendre tester MLT.
"""
import argparse
import gc
import json
from pathlib import Path
import runpy
import shutil
import sys
import tempfile
import time
import subprocess

HERE=Path(__file__).resolve().parent
export=runpy.run_path(str(HERE/"studio_automation_export.py"))
native,editor,ac=(export[k] for k in ("native","editor","ac"))
FRAME,TICKS,WIDTH,HEIGHT,SAMPLES=(export[k] for k in ("FRAME","TICKS","WIDTH","HEIGHT","SAMPLES"))
# Seuils de qualification proposés, jamais adaptés aux résultats mesurés.
RGB_MAE_LIMIT=12.0
TILE_MAE_LIMIT=55.0
LARGE_ERROR_FRACTION=.10
TONE_LIMIT=.014
STEP=4


def scenarios():
    yield "six_parameters", export["demo_document"]()
    doc,assets=editor["fixture"]()
    # Une mire non uniforme dans l'incrustation : la rotation a un effet observable.
    top,base,a2,a1=doc["tracks"]
    top["clips"][0]["asset_id"],base["clips"][0]["asset_id"]=(
        base["clips"][0]["asset_id"],top["clips"][0]["asset_id"])
    vid,aud=top["clips"][0]["id"],a2["clips"][0]["id"]
    model=editor["Timeline"](doc,assets,automation_enabled=True)
    mixed={"interpolation":"mixed","points":[
        {"offset":i*15*FRAME,"value":v,"in_value":v,"out_value":v,"segment":mode}
        for i,(v,mode) in enumerate(((25000,"linear"),(85000,"hold"),(40000,"bezier"),
                                      (100000,"linear"),(70000,"linear")))]}
    model.set_envelope(vid,"opacity",mixed)
    model.set_envelope(aud,"volume",mixed)
    model.set_envelope(vid,"x",{"interpolation":"linear","points":[
        {"offset":0,"value":28000},{"offset":2*TICKS,"value":-28000}]})
    model.transform(vid,dict(scale=60,x=28,y=-22,opacity=100,rotation=90))
    # Coupe volontairement hors seconde entière, déplace les morceaux droits,
    # puis raccourcit à gauche : décalage source et courbes locales sont sollicités.
    split=3*TICKS+FRAME
    right=model.split(vid,split)
    audio_right=model.split(aud,split)
    model.move([right,audio_right],5*TICKS,magnet=False)
    model.transform(right,dict(scale=60,x=28,y=-22,opacity=100,rotation=270))
    model.trim(right,"left",split+5*TICKS+2*FRAME,magnet=False)
    model.trim(audio_right,"left",split+5*TICKS+2*FRAME,magnet=False)
    # Une troisième orientation, copie profonde et horizon prolongé à ~11 s.
    copied=model.copy_clips([vid])
    last=model.paste_clips(copied,10*TICKS)[0]
    model.transform(last,dict(scale=60,x=28,y=-22,opacity=100,rotation=180))
    yield "mixed_rotated_split",model.document
    model.toggle_track(top["id"],"hidden")
    model.toggle_track(a2["id"],"muted")
    yield "hidden_muted",model.document


def positions_for(doc,end):
    """Les images aux frontières et aux points, plus une grille régulière."""
    positions=set(range(0,end,15))|{end-1}
    def around(tick):
        n=tick//FRAME
        positions.update(p for p in (n-1,n,n+1) if 0<=p<end)
    for track in doc["tracks"]:
        for c in track["clips"]:
            around(c["start"])
            around(c["start"]+c["duration"])
            for curve in c.get("automation",{}).values():
                for point in curve["points"]:
                    around(c["start"]+point["offset"])
    return sorted(positions)


def frame_metrics(a,b,width=WIDTH,height=HEIGHT,step=STEP):
    """MAE RGB et proportion de pixels très différents sur grille régulière.
    Tuiles 8x6 : éviter qu'une incrustation locale soit noyée par le fond.
    """
    if len(a)!=len(b) or len(a)!=width*height*3 or step<=0:
        raise ValueError("Images incompatibles")
    totals=[0]*48
    counts=[0]*48
    large=0
    count=0
    for y in range(0,height,step):
        for x in range(0,width,step):
            k=(y*width+x)*3
            diffs=[abs(a[k+c]-b[k+c]) for c in range(3)]
            tile=min(5,y*6//height)*8+min(7,x*8//width)
            totals[tile]+=sum(diffs)
            counts[tile]+=3
            large+=max(diffs)>48
            count+=1
    return {"rgb_mae":sum(totals)/(3*count),
            "max_tile_mae":max(t/c for t,c in zip(totals,counts) if c),
            "large_error_fraction":large/count}


def assert_video(metrics,pos):
    if (metrics["rgb_mae"]>RGB_MAE_LIMIT or metrics["max_tile_mae"]>TILE_MAE_LIMIT
            or metrics["large_error_fraction"]>LARGE_ERROR_FRACTION):
        raise RuntimeError(f"Écart vidéo MLT/FFmpeg à {pos}: {metrics}")


def check_silence(pcm,positions,frequency=880):
    for pos in positions:
        if native["multi"]["tone"](pcm,frequency,pos,frames=1)>.006:
            raise RuntimeError(f"Tonalité inattendue à {pos}")


def check_extra(name,doc,frames,pcm,end):
    """Assertions indépendantes sur les gaps et les pistes masquées/muettes."""
    if name=="six_parameters":
        return
    if end!=331:
        raise RuntimeError(f"Durée attendue : 331 images, reçue : {end}")
    # Fond bleu jusqu'à 6s, puis noir. Gap après la fin des clips déplacés.
    for pos in (180,300-1):
        frame=frames[pos]
        k=(HEIGHT//2*WIDTH+WIDTH//2)*3
        if max(frame[k:k+3])>10:
            raise RuntimeError(f"Gap vidéo non noir à {pos}")
    check_silence(pcm,(15,180,299))
    if name=="hidden_muted":
        check_silence(pcm,(75,90,105,255,269))
        for pos in (75,90,105,179):
            k=(HEIGHT//2*WIDTH+WIDTH//2)*3
            r,g,b=frames[pos][k:k+3]
            if not (b>170 and r<65 and g<65):
                raise RuntimeError(f"Piste masquée : fond bleu absent à {pos}")
        if max(frames[315])>10:
            raise RuntimeError("Piste masquée : image résiduelle après le fond")
    else:
        # Tonalité 880 Hz présente sur le morceau déplacé, après le nouveau début.
        if native["multi"]["tone"](pcm,880,255,frames=1)<.025:
            raise RuntimeError("Fragment audio déplacé absent")
        # La mire déplacée et la copie doivent être visibles sur fond noir.
        # Mesurer plusieurs pixels intérieurs : le centre seul peut être noir.
        for pos in (255,315):
            clip=next(c for c in doc["tracks"][0]["clips"]
                      if c["start"] <= pos*FRAME < c["start"]+c["duration"])
            x,y,w,h=native["fitted_rect"](native["visual_at"](clip,pos))
            samples=[]
            for px in (x+w//4,x+w//2,x+3*w//4):
                for py in (y+h//4,y+h//2,y+3*h//4):
                    if 0<=px<WIDTH and 0<=py<HEIGHT:
                        k=(py*WIDTH+px)*3
                        samples.extend(frames[pos][k:k+3])
            if not samples or max(samples)<40:
                raise RuntimeError(f"Fragment vidéo animé absent à {pos}")


def qualify(folder,doc,name,mlt):
    start=time.perf_counter()
    command,output,end=export["compile_fixture"](doc,folder)
    export["run"](command)
    render_ms=round((time.perf_counter()-start)*1000,2)
    export["verify_metadata"](output,end)
    positions=positions_for(doc,end)
    if name!="six_parameters":
        positions=sorted(set(positions)|{15,75,90,105,179,180,255,269,299,315})
    frames=export["read_frames"](output,positions)
    pcm=export["decode_pcm"](output,end)
    check_extra(name,doc,frames,pcm,end)
    if name=="six_parameters":
        export["verify"](folder,output,end)
    result={"scenario":name,"frames":end,"render_ms":render_ms,
            "ffmpeg_verified":True,"mlt_compared":False}
    if mlt is None:
        return result
    graph=native["Graph"](mlt,folder,doc)
    reference=graph.pcm()
    video_results=[]
    audio_error=0.0
    # Ordre inverse : la preview doit aussi être correcte après des seeks.
    for pos in reversed(positions):
        metrics=frame_metrics(graph.frame(pos),frames[pos])
        assert_video(metrics,pos)
        video_results.append({"frame":pos,**metrics})
        for hz in (440,880):
            delta=abs(native["multi"]["tone"](pcm,hz,pos,frames=1)-
                      native["multi"]["tone"](reference,hz,pos,frames=1))
            if delta>TONE_LIMIT:
                raise RuntimeError(f"Écart tonalité {hz}Hz à {pos}: {delta:.5f}")
            audio_error=max(audio_error,delta)
    result.update(mlt_compared=True,frames_compared=len(positions),
                  max_rgb_mae=round(max(v["rgb_mae"] for v in video_results),4),
                  max_tile_mae=round(max(v["max_tile_mae"] for v in video_results),4),
                  max_large_error_fraction=round(max(v["large_error_fraction"] for v in video_results),5),
                  max_tone_error=round(audio_error,5),
                  worst_frame=max(video_results,key=lambda v:v["rgb_mae"])["frame"])
    del graph
    gc.collect()
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ffmpeg-only",action="store_true",help="Recette sans comparaison MLT")
    args=parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="studio-parity-",ignore_cleanup_errors=True) as tmp:
        root=Path(tmp)
        media=root/"media"
        media.mkdir()
        mlt=None
        if not args.ffmpeg_only:
            runpy.run_path(str(HERE/"studio_native_poc.py"))["isolate_audio_plugins"](root)
            import mlt7 as mlt
        native["generate"](media)
        if mlt is not None:
            repository = mlt.Factory().init(None)  # conserver le registre pendant les trois graphes
            if repository is None:
                raise RuntimeError("Initialisation MLT impossible")
        reports=[]
        for name,doc in scenarios():
            folder=root/name
            folder.mkdir()
            for filename in [*native["FILES"].values(),native["BLACK"],native["SILENCE"]]:
                shutil.copyfile(media/filename,folder/filename)
            try:
                report=qualify(folder,doc,name,mlt)
            except Exception as exc:
                raise RuntimeError(f"{name}: {exc}") from exc
            reports.append(report)
            print(json.dumps(report),flush=True)
        print(json.dumps({"status":"ok","mlt_compared":mlt is not None,
              "scenarios":len(reports),"scope":"synthetic sampled image and tone parity; not physical AV sync"}))
    return 0


if __name__=="__main__":
    try:
        sys.exit(main())
    except (ValueError,RuntimeError,ImportError,OSError,subprocess.SubprocessError) as exc:
        print("Parité non qualifiée : "+str(exc),file=sys.stderr)
        sys.exit(1)
