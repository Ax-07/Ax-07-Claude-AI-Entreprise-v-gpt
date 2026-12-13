"""Bounded visual candidate blocks. No production job or audio integration.

Evaluate original clip-local time, including fades, before rebasing a block.
Never slice/requantize envelopes at block boundaries.
"""
from fractions import Fraction
from copy import deepcopy
from ..models import integer, require, TICKS
from ..effects import validate_effects
from ..project_dynamic import validate_animation_layout, rect
from .automation import MAX_FRAMES, MAX_ROTATED_FRAMES, MAX_LAYER_FRAMES, _visual_filters

MAX_SECONDS=600
MAX_CLIPS=24


def validate_long_layout(layout):
    require(layout.get("dynamic") is True and layout.get("automation_preview") is True,
            "Export candidat non activé")
    w,h=integer(layout["width"],2,960),integer(layout["height"],2,960)
    require(w%2==h%2==0 and w*h<=960*540,"Dimensions non qualifiées")
    num,den=integer(layout["fps_num"],1,60000),integer(layout["fps_den"],1,1001)
    step=Fraction(TICKS*den,num)
    require(step.denominator==1,"Cadence non qualifiée")
    total=integer(layout["total"],1,int(Fraction(MAX_SECONDS*num,den)))
    clips=layout["clips"]
    require(isinstance(clips,list) and 0<len(clips)<=MAX_CLIPS,"Couches invalides")
    for c in clips:
        require(c.get("kind") in ("video","image"),"Source visuelle requise")
        start=integer(c["start"],0,total-1)
        count=integer(c["duration"],1,total-start)
        integer(c["source_in"],0,360000)
        require(c["kind"]!="image" or c["source_in"]==0,"Entrée image invalide")
        integer(c["width"],2,4096)
        integer(c["height"],2,4096)
        angle=integer(c.get("effects",{}).get("rotation",0),0,359)
        require(c.get("prepared_rotation",0)==0 and (not angle or c.get("native_rotation") is True),
                "Rotation native requise")
        validate_effects(c.get("effects",{}),count*int(step),c["kind"])
    validate_animation_layout(layout)


def blocks(layout, *, max_frames=MAX_FRAMES):
    """Yield independent graphs and source ranges, with global frame offsets.

    Input zero is a black block of exactly count frames. Inputs 1..n are
    the original normalized proxies; trim offsets remain source-relative.
    Empty blocks are black. Only one graph need be retained at a time.
    """
    validate_long_layout(layout)
    integer(max_frames,1,MAX_FRAMES)
    start=0
    while start<layout["total"]:
        # Bound total layer work and rotated branch count even with 24 overlays.
        end=min(start+max_frames,layout["total"])
        def cost(stop,rotated=False):
            return sum(max(0,min(stop,c["start"]+c["duration"])-max(start,c["start"]))
                       for c in layout["clips"] if not rotated or c.get("effects",{}).get("rotation",0))
        while cost(end)>MAX_LAYER_FRAMES or cost(end,True)>MAX_ROTATED_FRAMES:
            end=start+max(1,(end-start)//2)
        count=end-start
        local={k:v for k,v in layout.items() if k!="clips"}
        local.update(total=count,clips=[])
        rows=[]
        inputs=[]
        for index,c in enumerate(layout["clips"]):
            a,b=max(start,c["start"]),min(end,c["start"]+c["duration"])
            if a>=b:
                continue
            table=[]
            for pos in range(a,b):
                x,y,w,h,alpha=rect(layout,c,pos).split()
                table.append((int(x),int(y),int(w),int(h),round(float(alpha)*1000000)))
            # The compiler consumes pre-evaluated rows; strip envelopes/fades
            # from the temporary clip, never from the original document.
            item=deepcopy(c)
            item.pop("automation",None)
            item["effects"]={k:v for k,v in c.get("effects",{}).items() if k not in ("video_in","video_out")}
            source=0 if c["kind"]=="image" else c["source_in"]+a-c["start"]
            # Inputs are trimmed/seeked by the caller to the declared source range.
            item.update(start=a-start,duration=b-a,source_in=0)
            local["clips"].append(item)
            rows.append(table)
            inputs.append({"index":index,"source_in":source,"count":b-a})
        yield {"start":start,"count":count,"inputs":inputs,
               "filters":_visual_filters(local,frame_rows=rows)}
        start=end
