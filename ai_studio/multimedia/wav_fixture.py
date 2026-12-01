"""Canonical bounded PCM fixture; not speech synthesis, music AI or voice cloning."""
import hashlib
import struct

from .catalog import AUDIO_RATE, is_audio, validate_local

# Single RIFF/WAVE PCM header, no extra chunks, metadata, codecs or executable content.
HEADER = struct.Struct("<4sI4s4sIHHIIHH4sI")
MAX_DURATION = 10
MAX_BYTES = HEADER.size + AUDIO_RATE * MAX_DURATION * 2


def render_wav(request):
    validate_local(request)
    if not is_audio(request):
        raise ValueError("not_audio_fixture")
    seed=hashlib.sha256((request.mode+"\0"+request.prompt+"\0"+(request.reference_id or "")).encode("utf-8")).digest()
    count=AUDIO_RATE*request.duration
    raw=bytearray(count*2)
    for i in range(count):
        # Integer-only deterministic original tones with a short fade; no voice or song imitation.
        beat=i//(AUDIO_RATE//4)
        period=40+seed[beat%len(seed)]%60
        if request.mode=="sound_effects":
            period=20+seed[(i//400)%len(seed)]%100
        elif request.mode=="text_to_music":
            period=(61,49,41,33)[beat%4]
        elif request.mode=="dubbing":
            period=40+(beat%2)*30+seed[0]%10
        elif request.mode=="text_to_dialogue":
            period=110+(beat%2)*30+seed[0]%10
        triangle=4*abs((i%period)-period//2)-period
        fade=min(160,i,count-1-i)
        envelope=fade*(100 if request.mode=="text_to_music" else 60+40*(beat%2))
        value=triangle*4500*envelope//(period*160*100)
        struct.pack_into("<h",raw,2*i,value)
    return HEADER.pack(b"RIFF",36+len(raw),b"WAVE",b"fmt ",16,1,1,AUDIO_RATE,AUDIO_RATE*2,2,16,b"data",len(raw))+raw


def inspect_wav(data, duration):
    if type(data) is not bytes or type(duration) is not int or duration not in (2,5,10):
        raise ValueError("invalid_wav")
    expected=AUDIO_RATE*duration*2
    if len(data)!=HEADER.size+expected or len(data)>MAX_BYTES:
        raise ValueError("invalid_wav_size")
    if HEADER.unpack_from(data)!=(b"RIFF",36+expected,b"WAVE",b"fmt ",16,1,1,AUDIO_RATE,AUDIO_RATE*2,2,16,b"data",expected):
        raise ValueError("invalid_wav_header")
    return {"sample_rate":AUDIO_RATE,"channels":1,"bits_per_sample":16,"duration_ms":duration*1000}
