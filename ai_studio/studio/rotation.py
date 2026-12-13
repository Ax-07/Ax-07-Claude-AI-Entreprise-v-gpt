"""Shared FFmpeg rotation prefix. Cardinal angles retain their exact old path."""
from .models import integer

def rotation_filter(angle):
    integer(angle,0,359)
    cardinal={0:"",90:"transpose=clock,",180:"hflip,vflip,",270:"transpose=cclock,"}
    if angle in cardinal:
        return cardinal[angle]
    # Rotate the already scaled source. Preserve alpha
    # and expand the bounding box so no corner is cropped.
    a=f"{angle}*PI/180"
    return f"format=rgba,rotate={a}:ow=ceil(rotw({a})/2)*2:oh=ceil(roth({a})/2)*2:c=black@0,"


def scaled_rotation_filter(width,height,angle,*,opaque=False):
    """Fit once, then rotate without changing the source scale or center."""
    prefix=rotation_filter(angle)
    fit=f"scale={width}:{height}:force_original_aspect_ratio=decrease:force_divisible_by=2,format=rgba,"
    if angle:
        return fit+prefix+"setsar=1,"
    pad="black" if opaque else "black@0"
    return fit+f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color={pad},setsar=1,"
