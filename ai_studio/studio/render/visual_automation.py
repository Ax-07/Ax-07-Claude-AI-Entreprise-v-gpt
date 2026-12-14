"""First bounded E1 visual automation path, directly from original media.

The same frame evaluator as MLT supplies geometry and alpha. Static layers,
captions and audio retain their existing E1 pipeline. Reject unsupported
cases rather than substituting a static or lower-resolution render.
"""
from fractions import Fraction
import re
from ..models import TICKS, require, Conflict, integer
from ..automation_curves import validate_envelopes
from ..project_dynamic import rect
from .automation import table_expression
from .composition import secs

BLOCK_FRAMES=360
MAX_ANIMATED_FRAMES=3600
MAX_ANIMATED_LAYER_FRAMES=7200
MAX_GRAPH_CHARS=512000


def frame_expression(values, variable):
    """Balanced blocks of bounded numeric tables on one continuous clock."""
    require(0<len(values)<=MAX_ANIMATED_FRAMES,"Table visuelle hors limites")
    blocks=[]
    for start in range(0,len(values),BLOCK_FRAMES):
        part=table_expression(values[start:start+BLOCK_FRAMES],"n")
        # Translate local thresholds to original clip-frame coordinates.
        part=re.sub(r"lt\(n,(\d+)\)",lambda m:f"lt({variable},{start+int(m[1])})",part)
        blocks.append((start,part))
    def build(lo,hi):
        if hi-lo==1:
            return blocks[lo][1]
        mid=(lo+hi)//2
        return f"if(lt({variable},{blocks[mid][0]}),{build(lo,mid)},{build(mid,hi)})"
    return build(0,len(blocks))


def _layout(plan,c):
    s=plan["settings"]
    step=Fraction(TICKS*s["fps_den"],s["fps_num"])
    if step.denominator!=1 or any(c[k]%step for k in ("start","source_in","duration")):
        raise Conflict("Export E1 : automations actives hors grille vidéo qualifiée")
    require(c["kind"] in ("image","video"),"Source visuelle invalide")
    integer(c["width"],2,8192)
    integer(c["height"],2,8192)
    if c.get("effects",{}).get("rotation",0):
        raise Conflict("Export E1 : automations actives avec rotation non qualifiée")
    count=int(c["duration"]/step)
    if not 1<=count<=MAX_ANIMATED_FRAMES:
        raise Conflict("Export E1 : automations actives limitées à 3600 images par clip")
    validate_envelopes(c["automation"],c["duration"],("x","y","scale","opacity"))
    layout={**s,"automation_preview":True}
    clip={**c,"start":0,"duration":count,"native_rotation":True}
    return layout,clip,count


def layer_filters(plan,c,i,n,previous,target):
    layout,clip,count=_layout(plan,c)
    rows=[]
    for pos in range(count):
        x,y,w,h,alpha=rect(layout,clip,pos).split()
        rows.append((int(x),int(y),int(w),int(h),round(float(alpha)*1000000)))
    s=plan["settings"]
    fps=f'({s["fps_num"]}/{s["fps_den"]})'
    tb=f'{s["fps_den"]}/{s["fps_num"]}'
    alpha=frame_expression([r[4] for r in rows],"N")
    fw=frame_expression([r[2] for r in rows],"n")
    fh=frame_expression([r[3] for r in rows],"n")
    start=secs(c["start"])
    end=secs(c["start"]+c["duration"])
    # Overlay uses clip-local frame time, not an array padded to timeline start.
    offset=int(c["start"]*s["fps_num"]//(TICKS*s["fps_den"]))
    var=f"round(t*{fps})-{offset}"
    x=frame_expression([r[0] for r in rows],var)
    y=frame_expression([r[1] for r in rows],var)
    return [
        f"[{i}:v:0]trim=start={secs(c['source_in'])}:duration={secs(c['duration'])},"
        f"setpts=PTS-STARTPTS,fps={fps},trim=end_frame={count},settb={tb},setpts=N,format=gbrap,"
        f"geq=r='r(X,Y)':g='g(X,Y)':b='b(X,Y)':a='alpha(X,Y)*({alpha})/1000000',"
        f"scale=w='{fw}':h='{fh}':eval=frame:flags=bilinear,setsar=1,format=yuva420p,"
        f"settb={tb},setpts=N+{offset}[v{n}]",
        f"[{previous}][v{n}]overlay=x='{x}':y='{y}':eval=frame:eof_action=pass:repeatlast=0:"
        f"enable='gte(t,{start})*lt(t,{end})'[{target}]"
    ]


def validate_plan(plan):
    clips=[c for c in plan["clips"] if c.get("automation") and c["kind"]!="audio"]
    if not clips:
        return
    s=plan["settings"]
    if s["width"]*s["height"]>1920*1080:
        raise Conflict("Export E1 : automations actives limitées au Full HD")
    total=chars=0
    for n,c in enumerate(clips):
        _,_,count=_layout(plan,c)
        total+=count
        if total>MAX_ANIMATED_LAYER_FRAMES:
            raise Conflict("Export E1 : automations actives hors budget de rendu")
        chars+=sum(map(len,layer_filters(plan,c,n+1,n,"base","next")))
        if chars>MAX_GRAPH_CHARS:
            raise Conflict("Export E1 : automations actives hors budget de graphe")
