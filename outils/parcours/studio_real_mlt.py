"""Processus MLT isolé pour 08A.2.3 ; --check utilise deux sources synthétiques."""
import argparse
import json
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import time

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[1]))
from ai_studio.studio import project_mlt as pm


def initialize(folder):
    runpy.run_path(str(HERE/"studio_native_poc.py"))["isolate_audio_plugins"](folder)
    import mlt7
    return mlt7


def render(folder,proxy_root):
    layout=json.loads((folder/"plan.json").read_text(encoding="utf-8"))
    black=folder/"background-black.mp4" if pm.longest_gap(layout) else None
    graph=pm.Graph(initialize(folder),layout,proxy_root,black)
    for pos in pm.samples(layout):
        (folder/f"frame-{pos}.rgb").write_bytes(graph.frame(pos))


def check():
    ffmpeg=shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("FFmpeg absent")
    with tempfile.TemporaryDirectory(prefix="studio-mlt-check-") as name:
        folder=Path(name)
        for aid,color in (("a"*32,"red"),("b"*32,"blue")):
            subprocess.run([ffmpeg,"-nostdin","-v","error","-f","lavfi","-i",
                            f"color=c={color}:s=320x180:r=25:d=2","-an","-c:v","libx264",
                            "-g","1","-threads","1","-pix_fmt","yuv420p",str(folder/(aid+".mp4"))],
                           check=True,timeout=30)
        layout={"width":320,"height":180,"fps_num":25,"fps_den":1,"total":110,"segments":[
            {"asset_id":"a"*32,"start":5,"source_in":10,"duration":25},
            {"asset_id":"b"*32,"start":55,"source_in":5,"duration":25}]}
        black=pm.prepare_black(layout,folder,None,time.monotonic()+90)
        graph=pm.Graph(initialize(folder),layout,folder,black)
        def pixel(pos):
            raw=graph.frame(pos)
            i=(90*320+160)*3
            return tuple(raw[i:i+3])
        for pos in (0,4,30,54,80,109):
            rgb=pixel(pos)
            if max(rgb)>12:
                raise RuntimeError(f"Trou non noir : image {pos}, RGB {rgb}, maximum attendu 12")
        for pos in (5,29):
            r,g,b=pixel(pos)
            if r<180 or max(g,b)>45:
                raise RuntimeError(f"Coupe rouge divergente : image {pos}, RGB {(r,g,b)}")
        for pos in (55,79):
            r,g,b=pixel(pos)
            if b<180 or max(r,g)>45:
                raise RuntimeError(f"Coupe bleue divergente : image {pos}, RGB {(r,g,b)}")
        del graph
        import gc
        gc.collect()
        print(json.dumps({"status":"ok","frames":110,"fps":25,"checks":10,"scope":"MLT RGB, no audio"}))


def check_still():
    ffmpeg=shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("FFmpeg absent")
    with tempfile.TemporaryDirectory(prefix="studio-still-check-") as name:
        folder=Path(name)
        aid="a"*32
        source=folder/(aid+".png")
        subprocess.run([ffmpeg,"-v","error","-f","lavfi","-i","color=red:s=90x160",
                        "-frames:v","1","-threads","1",str(source)],check=True,timeout=15)
        layout={"width":320,"height":180,"fps_num":25,"fps_den":1,"total":25,
                "segments":[{"asset_id":aid,"kind":"image","start":0,"source_in":0,"duration":25}]}
        pm.prepare_stills(layout,{aid:{"path":source}},None,time.monotonic()+60)
        graph=pm.Graph(initialize(folder),layout,folder)
        for pos in (0,24,12,0):
            raw=graph.frame(pos)
            center=(90*320+160)*3
            if raw[center]<180 or max(raw[center+1:center+3])>45 or max(raw[:3])>16:
                raise RuntimeError("Cadrage ou couleur image fixe incorrect")
        del graph
        import gc
        gc.collect()
        print(json.dumps({"status":"ok","frames":25,"scope":"MLT still RGB, black padding"}))


def check_composite():
    ffmpeg=shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("FFmpeg absent")
    with tempfile.TemporaryDirectory(prefix="studio-composite-check-") as name:
        folder=Path(name)
        for aid,color,size in (("a"*32,"red","320x180"),("b"*32,"blue","90x160")):
            subprocess.run([ffmpeg,"-v","error","-f","lavfi","-i",
                            f"color={color}:s={size}:r=25:d=2","-c:v","libx264",
                            "-threads","1","-pix_fmt","yuv420p",str(folder/(aid+".mp4"))],
                           check=True,timeout=30)
        base={"asset_id":"a"*32,"start":0,"source_in":0,"duration":50}
        top={"asset_id":"b"*32,"start":10,"source_in":0,"duration":20}
        layout={"width":320,"height":180,"fps_num":25,"fps_den":1,"total":50,
                "segments":[base,top],"layers":[[base],[top]]}
        pm.prepare_framing(layout,{"b"*32:{"kind":"video","width":90,"height":160,"frames":50,"path":folder/("b"*32+".mp4")}},None,time.monotonic()+90)
        black=pm.prepare_black(layout,folder,None,time.monotonic()+90)
        graph=pm.Graph(initialize(folder),layout,folder,black)
        try:
            for pos in (0,9,10,29,30,49,10,0):
                raw=graph.frame(pos)
                center=(90*320+160)*3
                r,g,b=raw[center:center+3]
                if 10<=pos<30:
                    if b<180 or max(r,g)>45:
                        raise RuntimeError(f"Superposition divergente à {pos}: {(r,g,b)}")
                elif r<180 or max(g,b)>45:
                    raise RuntimeError(f"Fond divergent à {pos}: {(r,g,b)}")
                if 10<=pos<30 and max(raw[:3])>16:
                    raise RuntimeError("Bandes noires absentes")
        finally:
            del graph
            import gc
            gc.collect()
        print(json.dumps({"status":"ok","frames":50,"scope":"MLT composite center, cuts and seeks"}))


def check_effects():
    ffmpeg=shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("FFmpeg absent")
    with tempfile.TemporaryDirectory(prefix="studio-effects-check-") as name:
        folder=Path(name)
        a,b="a"*32,"b"*32
        subprocess.run([ffmpeg,"-v","error","-f","lavfi","-i","color=red:s=320x180:r=25:d=2",
                        "-c:v","libx264","-threads","1",str(folder/(a+".mp4"))],check=True,timeout=30)
        subprocess.run([ffmpeg,"-v","error","-f","lavfi","-i","color=blue@0.5:s=320x180,format=rgba",
                        "-frames:v","1","-threads","1",str(folder/(b+".png"))],check=True,timeout=30)
        base={"asset_id":a,"start":0,"source_in":0,"duration":50}
        top={"asset_id":b,"kind":"image","start":10,"source_in":0,"duration":20,
             "effects":{"scale":50,"opacity":50}}
        layout={"width":320,"height":180,"fps_num":25,"fps_den":1,"total":50,
                "segments":[base,top],"visual_layers":[[base],[top]]}
        proxies={a:{"path":folder/(a+".mp4")},b:{"path":folder/(b+".png")}}
        pm.prepare_visual(layout,proxies,None,time.monotonic()+120)
        graph=pm.Graph(initialize(folder),layout,folder)
        try:
            for pos in (0,9,10,29,30,49,10,0):
                raw=graph.frame(pos)
                center=(90*320+160)*3
                r,g,blue=raw[center:center+3]
                if 10<=pos<30:
                    if not (160<r<225 and g<35 and 35<blue<95):
                        raise RuntimeError(f"Alpha divergent à {pos}: {(r,g,blue)}")
                elif r<220 or max(g,blue)>35:
                    raise RuntimeError(f"Fond divergent à {pos}: {(r,g,blue)}")
                if raw[0]<220 or max(raw[1:3])>35:
                    raise RuntimeError("Échelle ou fond divergent")
        finally:
            del graph
            import gc
            gc.collect()
        print(json.dumps({"status":"ok","frames":50,"scope":"FFmpeg composition + MLT RGB, scale, PNG alpha, opacity, cuts and seeks"}))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    modes=parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--check",action="store_true")
    modes.add_argument("--check-still",action="store_true")
    modes.add_argument("--check-composite",action="store_true")
    modes.add_argument("--check-effects",action="store_true")
    modes.add_argument("--render",nargs=2,type=Path)
    args=parser.parse_args()
    if args.check:
        check()
    elif args.check_still:
        check_still()
    elif args.check_composite:
        check_composite()
    elif args.check_effects:
        check_effects()
    else:
        render(*args.render)


if __name__=="__main__":
    main()
