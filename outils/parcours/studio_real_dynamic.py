"""Recette indépendante du Tractor dynamique, sans modifier le moniteur."""
import gc
import json
import runpy
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[1]))
from ai_studio.studio.project_dynamic import DynamicGraph
initialize=runpy.run_path(str(HERE/"studio_real_mlt.py"))["initialize"]


def main():
    ffmpeg=shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("FFmpeg absent")
    with tempfile.TemporaryDirectory(prefix="studio-dynamic-check-") as name:
        folder=Path(name)
        for file,color in (("black.mp4","black"),("red.mp4","red"),("blue.mp4","blue")):
            subprocess.run([ffmpeg,"-nostdin","-v","error","-f","lavfi","-i",
                            f"color={color}:s=320x180:r=25:d=2","-an","-c:v","libx264",
                            "-g","1","-threads","1","-pix_fmt","yuv420p",str(folder/file)],check=True,timeout=30)
        layout={"width":320,"height":180,"fps_num":25,"fps_den":1,"total":50,"clips":[
            {"id":"base","file":"red.mp4","width":320,"height":180,"start":0,"source_in":0,"duration":50},
            {"id":"top","file":"blue.mp4","width":320,"height":180,"start":10,"source_in":0,"duration":20,
             "effects":{"scale":50,"opacity":50}}]}
        graph=DynamicGraph(initialize(folder),layout,folder,folder/"black.mp4")
        timings=[]
        def pixel(raw,x,y):
            i=(y*320+x)*3
            return tuple(raw[i:i+3])
        def red(rgb):
            return rgb[0]>180 and max(rgb[1:])<45
        def purple(rgb):
            return rgb[0]>70 and rgb[2]>70 and rgb[1]<45
        try:
            for pos in (0,9,10,29,30,49,10,0):
                raw=graph.frame(pos)
                center=pixel(raw,160,90)
                if not (purple(center) if 10<=pos<30 else red(center)) or not red(pixel(raw,4,4)):
                    raise RuntimeError(f"Composition dynamique divergente à {pos}: {center}")
            for x in (-30,30,-30,30):
                start=time.perf_counter()
                raw=graph.frame(15,("top",{"x":x}))
                timings.append(round((time.perf_counter()-start)*1000,2))
                a,b=(64,256) if x<0 else (256,64)
                if not purple(pixel(raw,a,90)) or not red(pixel(raw,b,90)):
                    raise RuntimeError(f"Déplacement dynamique divergent : {x}")
            if not purple(pixel(graph.frame(15),160,90)):
                raise RuntimeError("Restauration de la transformation divergente")
        finally:
            del graph
            gc.collect()
        print(json.dumps({"status":"ok","scope":"MLT Tractor, scale, opacity, X override, cuts and seeks; no re-encoding",
                          "override_ms":timings,"max_ms":max(timings)}))


if __name__=="__main__":
    main()
