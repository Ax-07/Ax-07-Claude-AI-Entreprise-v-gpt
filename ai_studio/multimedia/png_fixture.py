"""Deterministic offline PNG, standard library only. Not a generative AI model."""
import hashlib
import struct
import zlib

from .catalog import IMAGE_SIZES, is_image, validate

SIGNATURE = b"\x89PNG\r\n\x1a\n"


def _chunk(kind, payload):
    return struct.pack(">I",len(payload))+kind+payload+struct.pack(">I",zlib.crc32(kind+payload)&0xffffffff)


def render(request):
    validate(request)
    if not is_image(request):
        raise ValueError("not_image_fixture")
    w,h=IMAGE_SIZES[request.ratio]
    seed=hashlib.sha256(request.prompt.encode("utf-8")).digest()
    # Geometric fixture; image-to-image mirrors and recolors a fixed synthetic reference.
    raw=bytearray()
    for y in range(h):
        raw.append(0)
        row=bytearray()
        for x in range(w):
            if request.mode=="image_to_image":
                xx=w-1-x
                tile=((xx//32)+(y//32))%2
                circle=(xx-w//2)**2+(y-h//2)**2 < (min(w,h)//4)**2
                value=180 if circle else (80 if tile else 30)
            else:
                value=((x//24)*17+(y//24)*23+seed[3])%256
            row.extend(((value+seed[0])%256,(value+seed[1])%256,(value+seed[2])%256))
        raw.extend(row)
    header=struct.pack(">IIBBBBB",w,h,8,2,0,0,0)
    return SIGNATURE+_chunk(b"IHDR",header)+_chunk(b"IDAT",zlib.compress(raw,6))+_chunk(b"IEND",b"")


def inspect_png(data, expected):
    """Strictly verify our own limited RGB PNG format and bounded decoded pixels."""
    if type(data) is not bytes or not data.startswith(SIGNATURE) or len(data)>4*1024*1024:
        raise ValueError("invalid_png")
    offset=len(SIGNATURE)
    chunks=[]
    for kind in (b"IHDR",b"IDAT",b"IEND"):
        if offset+12>len(data):
            raise ValueError("invalid_png")
        size=struct.unpack_from(">I",data,offset)[0]
        if size>len(data)-offset-12 or data[offset+4:offset+8]!=kind:
            raise ValueError("invalid_png")
        payload=data[offset+8:offset+8+size]
        crc=struct.unpack_from(">I",data,offset+8+size)[0]
        if zlib.crc32(kind+payload)&0xffffffff!=crc:
            raise ValueError("invalid_png_crc")
        chunks.append(payload)
        offset+=12+size
    if offset!=len(data) or len(chunks[0])!=13 or chunks[2]:
        raise ValueError("invalid_png")
    w,h,depth,color,comp,filt,interlace=struct.unpack(">IIBBBBB",chunks[0])
    if (w,h)!=expected or (w,h) not in IMAGE_SIZES.values() or (depth,color,comp,filt,interlace)!=(8,2,0,0,0):
        raise ValueError("invalid_png_dimensions")
    limit=h*(1+3*w)
    decoder=zlib.decompressobj()
    try:
        raw=decoder.decompress(chunks[1],limit+1)
    except zlib.error:
        raise ValueError("invalid_png_pixels") from None
    if len(raw)!=limit or not decoder.eof or decoder.unused_data or decoder.unconsumed_tail:
        raise ValueError("invalid_png_pixels")
    if any(raw[i]!=0 for i in range(0,limit,1+3*w)):
        raise ValueError("invalid_png_filter")
    return w,h
