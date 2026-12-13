"""Shared FFmpeg rotation prefix. Cardinal angles retain their exact old path."""
from .models import integer

def rotation_filter(angle):
    integer(angle,0,359)
    cardinal={0:"",90:"transpose=clock,",180:"hflip,vflip,",270:"transpose=cclock,"}
    if angle in cardinal:
        return cardinal[angle]
    # Rotate before fitting into the scaled project rectangle. Preserve alpha
    # and expand the bounding box so no corner is cropped.
    a=f"{angle}*PI/180"
    return f"format=rgba,rotate={a}:ow=ceil(rotw({a})/2)*2:oh=ceil(roth({a})/2)*2:c=black@0,"
