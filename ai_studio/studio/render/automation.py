"""Bounded candidate export for qualified dynamic visual proxies, not E1 jobs.

The only graph expressions are generated from validated numeric frame tables.
Static rotation is supported through bounded constant-canvas frame runs.
Audio automation remains deliberately refused at this stage.
"""
from fractions import Fraction
from ..models import integer, require, TICKS
from ..project_dynamic import rect, validate_animation_layout

MAX_FRAMES=360
MAX_LAYER_FRAMES=4096
MAX_ROTATED_FRAMES=120


def table_expression(values, variable):
    require(variable in ("n","N","round(t*FPS)") and isinstance(values,list)
            and 0<len(values)<=MAX_FRAMES,"Table d'automation invalide")
    require(all(type(v) is int and -10000000<=v<=10000000 for v in values),"Valeurs de table invalides")
    # FPS is replaced only by the caller's validated numeric rational.
    def build(lo,hi):
        if all(v==values[lo] for v in values[lo:hi]):
            return str(values[lo])
        mid=(lo+hi)//2
        return f"if(lt({variable},{mid}),{build(lo,mid)},{build(mid,hi)})"
    return build(0,len(values))


def video_tables(layout,clip):
    """Match the native geometry and fade contract, with alpha in millionths."""
    rows=[]
    for pos in range(clip["start"],clip["start"]+clip["duration"]):
        x,y,w,h,alpha=rect(layout,clip,pos).split()
        rows.append((int(x),int(y),int(w),int(h),round(float(alpha)*1000000)))
    return rows


def visual_filters(layout):
    return _visual_filters(layout)


def _visual_filters(layout, *, frame_rows=None):
    """Input 0: black timeline; inputs 1..n: qualified proxies in layer order."""
    require(layout.get("dynamic") is True and layout.get("automation_preview") is True,
            "Export candidat non activé")
    w,h=integer(layout["width"],2,960),integer(layout["height"],2,960)
    require(w%2==h%2==0 and w*h<=960*540,"Dimensions de qualification invalides")
    num=integer(layout["fps_num"],1,60000)
    den=integer(layout["fps_den"],1,1001)
    require(Fraction(TICKS*den,num).denominator==1,"Cadence non qualifiée")
    total=integer(layout["total"],1,MAX_FRAMES)
    clips=layout["clips"]
    require(isinstance(clips,list) and (0 if frame_rows is not None else 1)<=len(clips)<=24,"Nombre de couches invalide")
    budget=0
    rotated_budget=0
    for c in clips:
        require(c.get("kind") in ("video","image"),"Source visuelle requise")
        start=integer(c["start"],0,total-1)
        count=integer(c["duration"],1,total-start)
        integer(c["source_in"],0,MAX_FRAMES*100)
        integer(c["width"],2,4096)
        integer(c["height"],2,4096)
        angle=integer(c.get("effects",{}).get("rotation",0),0,359)
        require(c.get("prepared_rotation",0)==0 and (not angle or c.get("native_rotation") is True),
                "Rotation native requise pour cet export animé")
        if angle:
            rotated_budget+=count
        from ..effects import validate_effects
        validate_effects(c.get("effects",{}),count*int(Fraction(TICKS*den,num)),c["kind"])
        budget+=count
    require(rotated_budget<=MAX_ROTATED_FRAMES,"Budget de rotation animée dépassé")
    require(budget<=MAX_LAYER_FRAMES,"Budget d'images par couche dépassé")
    validate_animation_layout(layout)
    tb=f"{den}/{num}"
    fps=f"({num}/{den})"
    filters=[f"[0:v]settb={tb},setpts=N,setsar=1,format=yuv420p[base0]"]
    for i,c in enumerate(clips,1):
        start,count,source=c["start"],c["duration"],c["source_in"]
        rows=video_tables(layout,c) if frame_rows is None else frame_rows[i-1]
        angle=c.get("effects",{}).get("rotation",0)
        if angle:
            # One independent static-size branch per frame. A constant transparent
            # canvas avoids rotate/pad reinitialization as animated scale changes.
            # Bounded by MAX_ROTATED_FRAMES; no long-timeline qualification here.
            from math import ceil,hypot
            # Fixed across every partition, with stable chroma alignment.
            side=4*ceil(hypot(2*w,2*h)/4)
            require(side<=4400,"Surface de rotation excessive")
            inputs="".join(f"[rot{i}_{j}]" for j in range(count))
            filters.append(f"[{i}:v]trim=start_frame={source}:end_frame={source+count},"
                           f"settb={tb},setpts=N,format=gbrap"+(f",split={count}" if count>1 else "")+inputs)
            labels=[]
            for j,(x,y,fw,fh,a) in enumerate(rows):
                label=f"rotout{i}_{j}"
                labels.append(f"[{label}]")
                filters.append(f"[rot{i}_{j}]trim=start_frame={j}:end_frame={j+1},setpts=PTS-STARTPTS,"
                    f"geq=r='r(X,Y)':g='g(X,Y)':b='b(X,Y)':a='alpha(X,Y)*{a}/1000000',"
                    f"scale={fw}:{fh}:flags=bilinear,setsar=1,format=rgba,"
                    f"pad={side}:{side}:(ow-iw)/2:(oh-ih)/2:color=black@0,"
                    f"rotate={angle}*PI/180:ow=iw:oh=ih:c=black@0,"
                    f"format=yuva420p[{label}]")
            filters.append("".join(labels)+(f"concat=n={count}:v=1:a=0," if count>1 else "")+f"settb={tb},setpts=N+{start}[layer{i}]")
            # Center of the rotated layer must be identical to native rect center.
            rows=[(x+(fw-side)//2,y+(fh-side)//2,fw,fh,a) for x,y,fw,fh,a in rows]
        else:
            # Apply opacity before animated resizing, at constant input geometry.
            # Multiplication preserves the alpha channel of transparent PNGs.
            alpha=table_expression([row[4] for row in rows],"N")
            fw=table_expression([row[2] for row in rows],"n")
            fh=table_expression([row[3] for row in rows],"n")
            filters.append(f"[{i}:v]trim=start_frame={source}:end_frame={source+count},"
                           f"settb={tb},setpts=N,format=gbrap,"
                           f"geq=r='r(X,Y)':g='g(X,Y)':b='b(X,Y)':a='alpha(X,Y)*({alpha})/1000000',"
                           f"scale=w='{fw}':h='{fh}':eval=frame:flags=bilinear,setsar=1,"
                           f"format=yuva420p,settb={tb},setpts=N+{start}[layer{i}]")
        # Offset tables use global frame numbers; prepend the first value.
        x=table_expression([rows[0][0]]*start+[row[0] for row in rows],"round(t*FPS)").replace("FPS",fps)
        y=table_expression([rows[0][1]]*start+[row[1] for row in rows],"round(t*FPS)").replace("FPS",fps)
        filters.append(f"[base{i-1}][layer{i}]overlay=x='{x}':y='{y}':eval=frame:"
                       f"eof_action=pass:repeatlast=0:"
                       f"enable='gte(round(t*{fps}),{start})*lt(round(t*{fps}),{start+count})'[base{i}]")
    filters.append(f"[base{len(clips)}]format=yuv420p[vout]")
    return filters
