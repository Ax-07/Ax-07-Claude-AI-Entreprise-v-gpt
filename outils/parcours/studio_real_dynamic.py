"""Recette indépendante du Tractor dynamique, sans modifier le moniteur."""
import argparse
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
from ai_studio.studio.project_dynamic import DynamicGraph,prepare_rotation
initialize=runpy.run_path(str(HERE/"studio_real_mlt.py"))["initialize"]


def check_video():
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


def check_png():
    ffmpeg=shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("FFmpeg absent")
    with tempfile.TemporaryDirectory(prefix="studio-dynamic-png-") as name:
        folder=Path(name)
        for file,color in (("black.mp4","black"),("red.mp4","red")):
            subprocess.run([ffmpeg,"-nostdin","-v","error","-f","lavfi","-i",
                            f"color={color}:s=320x180:r=25:d=2","-an","-c:v","libx264",
                            "-g","1","-threads","1","-pix_fmt","yuv420p",str(folder/file)],check=True,timeout=30)
        # Three zones with exact straight alpha: transparent, half, opaque.
        import struct
        import zlib
        def chunk(tag,data):
            return struct.pack(">I",len(data))+tag+data+struct.pack(">I",zlib.crc32(tag+data)&0xffffffff)
        row=bytes([0,0,255,0])*80+bytes([0,0,255,128])*80+bytes([0,0,255,255])*80
        png=b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",240,120,8,6,0,0,0))
        png+=chunk(b"IDAT",zlib.compress((b"\x00"+row)*120))+chunk(b"IEND",b"")
        (folder/"alpha.png").write_bytes(png)
        layout={"width":320,"height":180,"fps_num":25,"fps_den":1,"total":50,"clips":[
            {"id":"base","file":"red.mp4","width":320,"height":180,"start":0,"source_in":0,"duration":50},
            {"id":"top","file":"alpha.png","kind":"image","width":240,"height":120,"start":10,"source_in":0,"duration":20,
             "effects":{"scale":75}}]}
        graph=DynamicGraph(initialize(folder),layout,folder,folder/"black.mp4")
        def pixel(raw,x,y):
            i=(y*320+x)*3
            return tuple(raw[i:i+3])
        def expect(raw,x,y,alpha):
            rgb=pixel(raw,x,y)
            expected=(254*(1-alpha),0,254*alpha)
            if max(abs(a-b) for a,b in zip(rgb,expected))>35:
                raise RuntimeError(f"PNG alpha divergent à ({x},{y}), alpha attendu {alpha}: {rgb}")
        timings=[]
        try:
            for pos in (0,9,10,19,29,30,49,10,0):
                raw=graph.frame(pos)
                active=10<=pos<30
                for x,alpha in ((80,0),(160,.5),(240,1)):
                    expect(raw,x,90,alpha if active else 0)
                expect(raw,5,5,0)
            for x in (-20,20,-20,20):
                start=time.perf_counter()
                raw=graph.frame(15,("top",{"x":x,"opacity":50}))
                timings.append(round((time.perf_counter()-start)*1000,2))
                center=160+round(320*x/100)
                expect(raw,center-80,90,0)
                expect(raw,center,90,.25)
                expect(raw,center+80,90,.5)
            expect(graph.frame(15),240,90,1)
        finally:
            del graph
            gc.collect()
        print(json.dumps({"status":"ok","scope":"MLT native PNG alpha 0/50/100%, clip opacity, X override, cuts and seeks",
                          "override_ms":timings,"max_ms":max(timings)}))


def check_formats():
    """Orientation discriminée par quatre couleurs, ratios et alpha."""
    import struct
    import zlib
    ffmpeg=shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("FFmpeg absent")
    colors=((255,0,0),(0,255,0),(0,0,255),(255,255,0))
    def chunk(tag,data):
        return struct.pack(">I",len(data))+tag+data+struct.pack(">I",zlib.crc32(tag+data)&0xffffffff)
    def png(path,w,h):
        rows=[]
        for y in range(h):
            row=b"".join(bytes((*colors[(y>=h//2)*2+(x>=w//2)],255)) for x in range(w))
            rows.append(b"\x00"+row)
        path.write_bytes(b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",w,h,8,6,0,0,0))+
                         chunk(b"IDAT",zlib.compress(b"".join(rows)))+chunk(b"IEND",b""))
    with tempfile.TemporaryDirectory(prefix="studio-dynamic-formats-") as name:
        folder=Path(name)
        for file,color in (("black.mp4","black"),("white.mp4","white")):
            subprocess.run([ffmpeg,"-nostdin","-v","error","-f","lavfi","-i",
                            f"color={color}:s=320x180:r=25:d=2","-an","-c:v","libx264",
                            "-g","1","-threads","1","-pix_fmt","yuv420p",str(folder/file)],check=True,timeout=30)
        png(folder/"portrait.png",90,160)
        png(folder/"square.png",120,120)
        png(folder/"landscape.png",160,90)
        subprocess.run([ffmpeg,"-nostdin","-v","error","-loop","1","-framerate","25","-i",str(folder/"landscape.png"),
                        "-frames:v","50","-an","-c:v","libx264","-g","1","-threads","1","-pix_fmt","yuv420p",
                        str(folder/"landscape.mp4")],check=True,timeout=30)
        mlt=initialize(folder)
        timings=[]
        cases=[]
        for file,w,h in (("portrait.png",90,160),("square.png",120,120),("landscape.mp4",160,90)):
            for rotation in (0,90,180,270):
                clip={"id":"top","file":file,"kind":"image" if file.endswith(".png") else "video",
                      "width":w,"height":h,"start":10,"source_in":0,"duration":20,
                      "effects":{"rotation":rotation,"scale":70}}
                top=prepare_rotation(folder,clip,None,time.monotonic()+60)
                layout={"width":320,"height":180,"fps_num":25,"fps_den":1,"total":50,"clips":[
                    {"id":"base","file":"white.mp4","width":320,"height":180,"start":0,"source_in":0,"duration":50},top]}
                graph=DynamicGraph(mlt,layout,folder,folder/"black.mp4")
                order={0:(0,1,2,3),90:(2,0,3,1),180:(3,2,1,0),270:(1,3,0,2)}[rotation]
                def pixel(raw,x,y):
                    i=(y*320+x)*3
                    return tuple(raw[i:i+3])
                def expect(raw,x,y,expected):
                    rgb=pixel(raw,x,y)
                    if max(abs(a-b) for a,b in zip(rgb,expected))>45:
                        raise RuntimeError(f"{file} rotation {rotation}: ({x},{y}) attendu {expected}, obtenu {rgb}")
                try:
                    k=min(224/top["width"],126/top["height"])
                    dx,dy=round(top["width"]*k/4),round(top["height"]*k/4)
                    for pos in (9,10,29,30,10):
                        raw=graph.frame(pos)
                        for (x,y),index in zip(((160-dx,90-dy),(160+dx,90-dy),(160-dx,90+dy),(160+dx,90+dy)),order):
                            expect(raw,x,y,colors[index] if 10<=pos<30 else (255,255,255))
                        expect(raw,5,5,(255,255,255))
                    start=time.perf_counter()
                    raw=graph.frame(15,("top",{"y":15}))
                    timings.append(round((time.perf_counter()-start)*1000,2))
                    expect(raw,160-dx,117-dy,colors[order[0]])
                    cases.append({"source":file,"rotation":rotation})
                finally:
                    del graph
                    gc.collect()
        print(json.dumps({"status":"ok","scope":"MLT mixed aspect ratios, prepared source rotations, dynamic Y, cuts and seeks",
                          "cases":len(cases),"override_ms":timings,"max_ms":max(timings)}))


def check_gestures():
    """Experimental native angle and scale: same graph, no source conversion during gesture."""
    import math
    import struct
    import zlib
    from statistics import median
    ffmpeg=shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("FFmpeg absent")
    colors=((255,0,0),(0,255,0),(0,0,255),(255,255,0))
    def chunk(tag,data):
        return struct.pack(">I",len(data))+tag+data+struct.pack(">I",zlib.crc32(tag+data)&0xffffffff)
    with tempfile.TemporaryDirectory(prefix="studio-native-gestures-") as name:
        folder=Path(name)
        for file,color in (("black.mp4","black"),("white.mp4","white")):
            subprocess.run([ffmpeg,"-nostdin","-v","error","-f","lavfi","-i",
                            f"color={color}:s=320x180:r=25:d=2","-an","-c:v","libx264",
                            "-g","1","-threads","1","-pix_fmt","yuv420p",str(folder/file)],check=True,timeout=30)
        w,h=160,90
        rows=[]
        for y in range(h):
            row=b"".join(bytes((*colors[(y>=h//2)*2+(x>=w//2)],255)) for x in range(w))
            rows.append(b"\x00"+row)
        (folder/"marker.png").write_bytes(b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",w,h,8,6,0,0,0))+
                         chunk(b"IDAT",zlib.compress(b"".join(rows)))+chunk(b"IEND",b""))
        layout={"width":320,"height":180,"fps_num":25,"fps_den":1,"total":50,"clips":[
            {"id":"base","file":"white.mp4","width":320,"height":180,"start":0,"source_in":0,"duration":50},
            {"id":"top","file":"marker.png","kind":"image","width":w,"height":h,"start":10,"source_in":0,"duration":20,
             "native_rotation":True,"effects":{"scale":60}}]}
        graph=DynamicGraph(initialize(folder),layout,folder,folder/"black.mp4")
        timings=[]
        def pixel(raw,x,y):
            i=(y*320+x)*3
            return tuple(raw[i:i+3])
        def expect(raw,x,y,expected,case):
            actual=pixel(raw,x,y)
            if max(abs(a-b) for a,b in zip(actual,expected))>45:
                raise RuntimeError(f"{case}: ({x},{y}) attendu {expected}, obtenu {actual}")
        def check(values):
            start=time.perf_counter()
            raw=graph.frame(15,("top",values))
            timings.append(round((time.perf_counter()-start)*1000,3))
            angle=math.radians(values.get("rotation",0))
            c,s=math.cos(angle),math.sin(angle)
            scale=values.get("scale",60)/100
            k=min(320*scale/(abs(w*c)+abs(h*s)),180*scale/(abs(w*s)+abs(h*c)))
            cx=160+round(320*values.get("x",0)/100)
            cy=90+round(180*values.get("y",0)/100)
            for (dx,dy),color in zip(((-w/4,-h/4),(w/4,-h/4),(-w/4,h/4),(w/4,h/4)),colors):
                expect(raw,round(cx+k*(dx*c-dy*s)),round(cy+k*(dx*s+dy*c)),color,values)
            expect(raw,5,5,(255,255,255),values)
        try:
            baseline=graph.frame(15)
            for angle in (0,15,30,45,60,90,120,180,270,359,0):
                check({"rotation":angle})
            for scale in (25,35,50,75,60):
                check({"scale":scale})
            for x,y in ((-15,0),(15,0),(0,-10),(0,10),(0,0)):
                check({"x":x,"y":y,"rotation":30,"scale":40})
            if graph.frame(15)!=baseline:
                raise RuntimeError("Le geste temporaire a modifié la composition persistante")
            if graph.layout["clips"][1]["effects"]!={"scale":60}:
                raise RuntimeError("Les propriétés persistantes ont changé")
            expect(graph.frame(9),160,90,(255,255,255),"avant clip")
            expect(graph.frame(30),160,90,(255,255,255),"après clip")
        finally:
            del graph
            gc.collect()
        print(json.dumps({"status":"ok","scope":"experimental native affine rotation, scale and XY; transient overrides, same graph",
                          "cases":len(timings),"median_ms":round(median(timings),3),"max_ms":max(timings),"override_ms":timings}))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    modes=parser.add_mutually_exclusive_group()
    modes.add_argument("--check-png",action="store_true")
    modes.add_argument("--check-formats",action="store_true")
    modes.add_argument("--check-gestures",action="store_true")
    args=parser.parse_args()
    if args.check_png:
        check_png()
    elif args.check_formats:
        check_formats()
    elif args.check_gestures:
        check_gestures()
    else:
        check_video()


if __name__=="__main__":
    main()
