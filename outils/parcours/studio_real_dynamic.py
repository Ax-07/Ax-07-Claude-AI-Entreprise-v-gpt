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
            k=min(320*scale/w,180*scale/h)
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


def check_rotation_matrix():
    """Qualify native rotation against FFmpeg on multiple source formats."""
    import math
    import struct
    import zlib
    from statistics import median
    from ai_studio.studio.rotation import scaled_rotation_filter
    ffmpeg=shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("FFmpeg absent")
    colors=((255,0,0),(0,255,0),(0,0,255),(255,255,0))
    def chunk(tag,data):
        return struct.pack(">I",len(data))+tag+data+struct.pack(">I",zlib.crc32(tag+data)&0xffffffff)
    def png(path,w,h,alphas):
        rows=[]
        for y in range(h):
            row=bytearray()
            for x in range(w):
                q=(y>=h//2)*2+(x>=w//2)
                row.extend((*colors[q],alphas[q]))
            rows.append(b"\x00"+row)
        path.write_bytes(b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",w,h,8,6,0,0,0))+
                         chunk(b"IDAT",zlib.compress(b"".join(rows)))+chunk(b"IEND",b""))
    def video(args,target):
        subprocess.run([ffmpeg,"-nostdin","-v","error",*args,"-an","-c:v","libx264",
                        "-g","1","-threads","1","-pix_fmt","yuv420p",str(target)],check=True,timeout=30)
    def pixel(raw,x,y):
        i=(y*320+x)*3
        return tuple(raw[i:i+3])
    def expect(raw,x,y,expected,case,tolerance=45):
        actual=pixel(raw,x,y)
        if max(abs(a-b) for a,b in zip(actual,expected))>tolerance:
            raise RuntimeError(f"{case}: ({x},{y}) attendu {expected}, obtenu {actual}")
    with tempfile.TemporaryDirectory(prefix="studio-native-rotation-matrix-") as name:
        folder=Path(name)
        for file,color in (("black.mp4","black"),("white.mp4","white")):
            video(["-f","lavfi","-i",f"color={color}:s=320x180:r=25:d=2"],folder/file)
        cases=[]
        for label,w,h,alphas in (("landscape",160,90,(255,)*4),
                                  ("portrait",90,160,(255,)*4),
                                  ("square",120,120,(255,)*4),
                                  ("alpha",160,90,(0,128,255,255))):
            file=label+".png"
            png(folder/file,w,h,alphas)
            cases.append((file,w,h,alphas))
            if label in ("landscape","portrait"):
                target=label+".mp4"
                video(["-loop","1","-framerate","25","-i",str(folder/file),"-frames:v","50"],folder/target)
                cases.append((target,w,h,alphas))
        mlt=initialize(folder)
        timings=[]
        results=[]
        for file,w,h,alphas in cases:
            top={"id":"top","file":file,"kind":"image" if file.endswith(".png") else "video",
                 "width":w,"height":h,"start":10,"source_in":0,"duration":20,
                 "native_rotation":True,"effects":{"scale":60}}
            layout={"width":320,"height":180,"fps_num":25,"fps_den":1,"total":50,"dynamic":True,"clips":[
                {"id":"base","file":"white.mp4","width":320,"height":180,"start":0,"source_in":0,"duration":50},top]}
            graph=DynamicGraph(mlt,layout,folder,folder/"black.mp4")
            values_list=[{"rotation":a,"scale":60} for a in (0,15,30,45,90,135,180,270,359)]
            values_list += [{"rotation":a,"scale":50,"x":x,"y":y,"opacity":opacity}
                            for a,x,y,opacity in ((30,-15,10,50),(135,15,-10,75),(270,0,0,100))]
            try:
                baseline=graph.frame(15)
                for values in values_list:
                    case=f"{file} {values}"
                    start=time.perf_counter()
                    raw=graph.preview(15,{"clip":"top","values":values})
                    timings.append(round((time.perf_counter()-start)*1000,3))
                    a=math.radians(values["rotation"])
                    c,s=math.cos(a),math.sin(a)
                    scale=values["scale"]/100
                    k=min(320*scale/w,180*scale/h)
                    xoff=round(320*values.get("x",0)/100)
                    yoff=round(180*values.get("y",0)/100)
                    cx,cy=160+xoff,90+yoff
                    opacity=values.get("opacity",100)/100
                    sw,sh=int(320*scale)//2*2,int(180*scale)//2*2
                    f=scaled_rotation_filter(sw,sh,values["rotation"])+f"colorchannelmixer=aa={opacity:.6f}"
                    ffraw=subprocess.check_output([ffmpeg,"-nostdin","-v","error","-filter_complex_threads","1",
                        "-f","lavfi","-i","color=white:s=320x180:r=25","-i",str(folder/file),
                        "-filter_complex",f"[1:v]{f}[top];[0:v][top]overlay=x=(W-w)/2+({xoff}):y=(H-h)/2+({yoff}),format=rgb24[out]",
                        "-map","[out]","-frames:v","1","-threads","1","-f","rawvideo","-"],timeout=20)
                    if len(ffraw)!=320*180*3:
                        raise RuntimeError(f"FFmpeg RGB divergent : {case}")
                    for q,(dx,dy) in enumerate(((-w/4,-h/4),(w/4,-h/4),(-w/4,h/4),(w/4,h/4))):
                        x,y=round(cx+k*(dx*c-dy*s)),round(cy+k*(dx*s+dy*c))
                        alpha=alphas[q]/255*opacity
                        expected=tuple(round(255*(1-alpha)+v*alpha) for v in colors[q])
                        expect(raw,x,y,expected,"MLT "+case)
                        expect(ffraw,x,y,expected,"FFmpeg "+case)
                        expect(raw,x,y,pixel(ffraw,x,y),"Parité "+case,50)
                    expect(raw,5,5,(255,255,255),case)
                    expect(ffraw,5,5,(255,255,255),case)
                if graph.frame(15)!=baseline or top["effects"]!={"scale":60}:
                    raise RuntimeError(f"Restauration divergente : {file}")
                for pos in (9,30):
                    expect(graph.frame(pos),160,90,(255,255,255),f"{file} coupe {pos}")
                committed={"x":0,"y":0,"scale":60,"opacity":100,"rotation":45}
                expected=graph.preview(15,{"clip":"top","values":committed})
                graph.apply_updates({"top":committed})
                if graph.frame(15)!=expected:
                    raise RuntimeError(f"Révision native divergente : {file}")
                graph.apply_updates({"top":{**committed,"rotation":0}})
                if graph.frame(15)!=baseline:
                    raise RuntimeError(f"Annulation native divergente : {file}")
                results.append({"source":file,"cases":len(values_list),"live_revision":True})
            finally:
                del graph
                gc.collect()
        print(json.dumps({"status":"ok","scope":"native rotation and FFmpeg sampled pixel parity; not full frame equivalence",
                          "sources":results,"cases":len(timings),"median_ms":round(median(timings),3),"max_ms":max(timings)}))


def check_automation(*,export=False):
    """Candidate v3: actual MLT frames, local time, reverse seeks and overrides."""
    from statistics import median
    from ai_studio.studio.models import TICKS
    from copy import deepcopy
    ffmpeg=shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("FFmpeg absent")
    step=TICKS//25
    def curve(a,b,mode="linear"):
        return {"interpolation":mode,"points":[{"offset":0,"value":a},{"offset":10*step,"value":b}]}
    with tempfile.TemporaryDirectory(prefix="studio-native-automation-") as name:
        folder=Path(name)
        for file,color in (("black.mp4","black"),("red.mp4","red"),("blue.mp4","blue")):
            subprocess.run([ffmpeg,"-nostdin","-v","error","-f","lavfi","-i",
                            f"color={color}:s=320x180:r=25:d=2","-an","-c:v","libx264",
                            "-g","1","-threads","1","-pix_fmt","yuv420p",str(folder/file)],check=True,timeout=30)
        top={"id":"top","file":"blue.mp4","kind":"video","width":320,"height":180,
             "start":10,"source_in":5,"duration":20,"native_rotation":True,
             "effects":{"x":90,"scale":25,"opacity":10},"automation":{
             "x":curve(-20000,20000),"y":curve(-10000,10000),
             "scale":curve(40000,60000),"opacity":curve(25000,75000)}}
        layout={"width":320,"height":180,"fps_num":25,"fps_den":1,"total":50,
                "dynamic":True,"automation_preview":True,"clips":[
                {"id":"base","file":"red.mp4","kind":"video","width":320,"height":180,
                 "start":0,"source_in":0,"duration":50},top]}
        original=deepcopy(layout)
        exported=None
        if export:
            from ai_studio.studio.render.automation import visual_filters
            graph_file=folder/"automation.ffgraph"
            graph_file.write_text(";\n".join(visual_filters(layout)),encoding="ascii")
            output=folder/"automation.mp4"
            # Small bounded graph: direct argument avoids FFmpeg version-specific script flags.
            subprocess.run([ffmpeg,"-nostdin","-v","error","-filter_complex_threads","1",
                "-i",str(folder/"black.mp4"),"-i",str(folder/"red.mp4"),"-i",str(folder/"blue.mp4"),
                "-filter_complex",graph_file.read_text(encoding="ascii"),"-map","[vout]",
                "-frames:v","50","-an","-c:v","libx264","-crf","18","-threads","1",
                "-pix_fmt","yuv420p",str(output)],check=True,timeout=60)
            exported=subprocess.check_output([ffmpeg,"-nostdin","-v","error","-i",str(output),
                "-an","-threads","1","-pix_fmt","rgb24","-f","rawvideo","-"],timeout=30)
            if len(exported)!=50*320*180*3:
                raise RuntimeError("Export : nombre d'images RGB divergent")
        graph=DynamicGraph(initialize(folder),layout,folder,folder/"black.mp4")
        timings=[]
        metrics=[]
        def expect(raw,x,y,alpha):
            i=(y*320+x)*3
            expected=(254*(1-alpha),0,254*alpha)
            actual=raw[i:i+3]
            if max(abs(a-b) for a,b in zip(actual,expected))>40:
                raise RuntimeError(f"Automation pixel ({x},{y}): {tuple(actual)} != {expected}")
        try:
            for pos in (9,10,12,15,18,20,29,30,49,20,15,10,9):
                start=time.perf_counter()
                raw=graph.frame(pos)
                timings.append(round((time.perf_counter()-start)*1000,3))
                if not 10<=pos<30:
                    expect(raw,160,90,0)
                    continue
                u=min(1,(pos-10)/10)
                cx=160+round(320*(-.2+.4*u))
                cy=90+round(180*(-.1+.2*u))
                alpha=.25+.5*u
                expect(raw,cx,cy,alpha)
                half=320*(.4+.2*u)/2
                expect(raw,round(cx-half+8),cy,alpha)
                if cx+half+8<320:
                    expect(raw,round(cx+half+8),cy,0)
                expect(raw,5,5,0)
            if exported is not None:
                size=320*180*3
                for pos in reversed(range(50)):
                    actual=exported[pos*size:(pos+1)*size]
                    native=graph.frame(pos)
                    # Compare all RGB components, and reject gross localized differences.
                    error=sum(abs(a-b) for a,b in zip(actual,native))/size
                    large=sum(max(abs(actual[i+j]-native[i+j]) for j in range(3))>48
                              for i in range(0,size,3))/(320*180)
                    if error>12 or large>.10:
                        raise RuntimeError(f"Parité dynamique à {pos}: MAE {error:.3f}, pixels {large:.3f}")
                    metrics.append((error,large))
            baseline=graph.frame(15)
            raw=graph.preview(15,{"clip":"top","values":{"x":30}})
            expect(raw,256,90,.5)
            expect(raw,160,90,0)
            if graph.frame(15)!=baseline or layout!=original:
                raise RuntimeError("Le geste a modifié la courbe persistante")
        finally:
            del graph
            gc.collect()
        report={"status":"ok","scope":"candidate v3 native visual curves, seeks and transient overrides",
                "frames":len(timings),"median_ms":round(median(timings),3),"max_ms":max(timings)}
        if metrics:
            report.update(export_frames=len(metrics),max_rgb_mae=round(max(v[0] for v in metrics),4),
                          max_large_error_fraction=round(max(v[1] for v in metrics),5),
                          scope="candidate H264 export vs dynamic MLT; full RGB comparison on synthetic fixture")
        print(json.dumps(report))



def check_rotated_automation():
    """Real MLT / FFmpeg parity on a transparent, asymmetric PNG with mixed curves."""
    from ai_studio.studio.models import TICKS
    from ai_studio.studio.render.automation import visual_filters
    from copy import deepcopy
    ffmpeg=shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("FFmpeg absent")
    step=TICKS//25
    def linear(a,b):
        return {"interpolation":"linear","points":[{"offset":0,"value":a},{"offset":10*step,"value":b}]}
    def bezier(a,b):
        return {"interpolation":"bezier","points":[
            {"offset":0,"value":a,"in_value":a,"out_value":a},
            {"offset":10*step,"value":b,"in_value":b,"out_value":b}]}
    with tempfile.TemporaryDirectory(prefix="studio-rotated-automation-") as name:
        folder=Path(name)
        for file,color in (("black.mp4","black"),("red.mp4","red")):
            subprocess.run([ffmpeg,"-nostdin","-v","error","-f","lavfi","-i",
                f"color={color}:s=320x180:r=25:d=2","-an","-c:v","libx264","-g","1",
                "-threads","1","-pix_fmt","yuv420p",str(folder/file)],check=True,timeout=30)
        # Standard-library RGBA source, not dependent on Pillow.
        import struct,zlib
        def chunk(tag,data):
            return struct.pack(">I",len(data))+tag+data+struct.pack(">I",zlib.crc32(tag+data)&0xffffffff)
        pixels=b"".join(b"\x00"+b"".join(bytes((0,0,255,0 if x<40 else 128 if y<45 else 255))
                    for x in range(160)) for y in range(90))
        png=b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",160,90,8,6,0,0,0))+chunk(b"IDAT",zlib.compress(pixels))+chunk(b"IEND",b"")
        (folder/"alpha.png").write_bytes(png)
        # Initialize plugin isolation once for this temporary directory.
        mlt=initialize(folder)
        results=[]
        for angle in (0,45,90,135,270,359):
            top={"id":"top","file":"alpha.png","kind":"image","width":160,"height":90,
                 "start":10,"source_in":0,"duration":20,"native_rotation":True,
                 "effects":{"rotation":angle},"automation":{
                 "x":bezier(-20000,20000),"y":{**linear(-10000,10000),"interpolation":"hold"},
                 "scale":linear(40000,60000),"opacity":linear(25000,75000)}}
            layout={"width":320,"height":180,"fps_num":25,"fps_den":1,"total":50,
                    "dynamic":True,"automation_preview":True,"clips":[
                    {"id":"base","file":"red.mp4","kind":"video","width":320,"height":180,
                     "start":0,"source_in":0,"duration":50},top]}
            print(f"Qualification rotation {angle}°",file=sys.stderr,flush=True)
            original=deepcopy(layout)
            graph_file=folder/"automation.ffgraph"
            graph_file.write_text(";\n".join(visual_filters(layout)),encoding="ascii")
            output=folder/f"rotation-{angle}.mp4"
            # Script input avoids Windows command-line length limits.
            version=subprocess.check_output([ffmpeg,"-version"],text=True,timeout=10).splitlines()[0]
            import re
            match=re.search(r"ffmpeg version\s+(\d+)",version)
            option="-/filter_complex" if match and int(match.group(1))>=7 else "-filter_complex_script"
            subprocess.run([ffmpeg,"-nostdin","-v","error","-filter_complex_threads","1",
                "-i",str(folder/"black.mp4"),"-i",str(folder/"red.mp4"),
                "-loop","1","-framerate","25","-i",str(folder/"alpha.png"),
                option,str(graph_file),"-map","[vout]","-frames:v","50","-an",
                "-c:v","libx264","-crf","18","-threads","1","-pix_fmt","yuv420p",str(output)],
                check=True,timeout=120)
            exported=subprocess.check_output([ffmpeg,"-nostdin","-v","error","-i",str(output),
                "-an","-threads","1","-pix_fmt","rgb24","-f","rawvideo","-"],timeout=30)
            size=320*180*3
            if len(exported)!=50*size:
                raise RuntimeError("Nombre d'images divergent")
            graph=DynamicGraph(mlt,layout,folder,folder/"black.mp4")
            metrics=[]
            try:
                for pos in reversed(range(50)):
                    actual=exported[pos*size:(pos+1)*size]
                    native=graph.frame(pos)
                    mae=sum(abs(a-b) for a,b in zip(actual,native))/size
                    large=sum(max(abs(actual[i+j]-native[i+j]) for j in range(3))>48
                              for i in range(0,size,3))/(320*180)
                    if mae>12 or large>.10:
                        raise RuntimeError(f"Rotation {angle}, image {pos}: MAE {mae:.3f}, pixels {large:.3f}")
                    metrics.append((mae,large))
                if layout!=original:
                    raise RuntimeError("Layout modifié")
            finally:
                del graph
                gc.collect()
            results.append({"angle":angle,"frames":len(metrics),"max_rgb_mae":round(max(m[0] for m in metrics),4),
                            "max_large_error_fraction":round(max(m[1] for m in metrics),5)})
        print(json.dumps({"status":"ok","scope":"candidate PNG alpha, animated position/scale/opacity and static rotation","cases":results}))


def check_automation_blocks():
    """Compare exact block joins with a single qualified graph on the same proxies."""
    from ai_studio.studio.render.automation_blocks import blocks
    from ai_studio.studio.render.automation import visual_filters
    from ai_studio.studio.models import TICKS
    ffmpeg=shutil.which("ffmpeg")
    if not ffmpeg:raise RuntimeError("FFmpeg absent")
    with tempfile.TemporaryDirectory(prefix="studio-blocks-") as name:
        folder=Path(name)
        source=folder/"source.mp4"
        subprocess.run([ffmpeg,"-nostdin","-v","error","-f","lavfi","-i",
            "testsrc2=s=160x90:r=25:d=16","-c:v","libx264","-g","1","-threads","1",
            "-pix_fmt","yuv420p",str(source)],check=True,timeout=60)
        step=TICKS//25
        clip={"id":"top","kind":"video","width":160,"height":90,"start":13,"duration":380,
              "source_in":7,"native_rotation":True,"effects":{"rotation":45,"video_in":20*step,"video_out":20*step},
              "automation":{"x":{"interpolation":"linear","points":[{"offset":0,"value":-20000},{"offset":379*step,"value":20000}]},
                            "scale":{"interpolation":"linear","points":[{"offset":0,"value":40000},{"offset":379*step,"value":80000}]}}}
        layout={"width":160,"height":90,"fps_num":25,"fps_den":1,"total":410,"dynamic":True,
                "automation_preview":True,"clips":[clip]}
        import re
        version=subprocess.check_output([ffmpeg,"-version"],text=True,timeout=10).splitlines()[0]
        match=re.search(r"ffmpeg version\s+(\d+)",version)
        option="-/filter_complex" if match and int(match.group(1))>=7 else "-filter_complex_script"
        def render(limit):
            result=bytearray()
            n=0
            for block in blocks(layout,max_frames=limit):
                graph=folder/"block.ffgraph"
                graph.write_text(";\n".join(block["filters"]),encoding="ascii")
                args=[ffmpeg,"-nostdin","-v","error","-filter_complex_threads","1","-f","lavfi","-i",
                      f"color=black:s=160x90:r=25:d={block['count']/25:.8f}"]
                for src in block["inputs"]:
                    args+=["-ss",f"{src['source_in']/25:.8f}","-i",str(source)]
                raw=subprocess.check_output(args+[option,str(graph),"-map","[vout]","-frames:v",str(block["count"]),
                       "-an","-threads","1","-pix_fmt","rgb24","-f","rawvideo","-"],timeout=120)
                if len(raw)!=block["count"]*160*90*3:raise RuntimeError("Bloc incomplet")
                result.extend(raw)
                n+=1
            return result,n
        a,na=render(100)
        b,nb=render(47)
        # Rotation padding can differ across blocks; compare all frames with same thresholds.
        size=160*90*3
        maximum=0
        large_max=0
        for i in range(layout["total"]):
            left,right=a[i*size:(i+1)*size],b[i*size:(i+1)*size]
            mae=sum(abs(x-y) for x,y in zip(left,right))/size
            large=sum(max(abs(left[j+k]-right[j+k]) for k in range(3))>48 for j in range(0,size,3))/(160*90)
            if mae>12 or large>.10:raise RuntimeError(f"Jonction divergente image {i}: {mae}, {large}")
            maximum=max(maximum,mae)
            large_max=max(large_max,large)
        print(json.dumps({"status":"ok","frames":layout["total"],"blocks":[na,nb],
                          "max_rgb_mae":round(maximum,4),"max_large_error_fraction":round(large_max,5),
                          "scope":"two independent block partitions; no audio or final production mux"}))

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    modes=parser.add_mutually_exclusive_group()
    modes.add_argument("--check-png",action="store_true")
    modes.add_argument("--check-formats",action="store_true")
    modes.add_argument("--check-gestures",action="store_true")
    modes.add_argument("--check-rotation-matrix",action="store_true")
    modes.add_argument("--check-automation",action="store_true")
    modes.add_argument("--check-automation-export",action="store_true")
    modes.add_argument("--check-rotated-automation",action="store_true")
    modes.add_argument("--check-automation-blocks",action="store_true")
    args=parser.parse_args()
    if args.check_png:
        check_png()
    elif args.check_formats:
        check_formats()
    elif args.check_gestures:
        check_gestures()
    elif args.check_rotation_matrix:
        check_rotation_matrix()
    elif args.check_automation:
        check_automation()
    elif args.check_automation_export:
        check_automation(export=True)
    elif args.check_rotated_automation:
        check_rotated_automation()
    elif args.check_automation_blocks:
        check_automation_blocks()
    else:
        check_video()


if __name__=="__main__":
    main()
