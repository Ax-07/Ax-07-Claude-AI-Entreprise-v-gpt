"""Versioned, deterministic text result. No speech recognition or arbitrary input files."""
import hashlib
import json
from types import MappingProxyType

from .catalog import AUDIO_FORMAT, TRANSCRIPT_REFERENCES, is_transcript, validate_local
from .contracts import Request
from .wav_fixture import render_wav, inspect_wav

SCHEMA="creative.transcript.fixture.v1"
MAX_BYTES=4096
# Fixed source identities; the waveform is a non-vocal test signal.
REFERENCES=MappingProxyType({
    "fixture-audio": ("fr","fixture-voice-a","Segment fictif A.","Segment fictif B."),
    "fixture-audio-b": ("en","fixture-voice-b","Fictional segment A.","Fictional segment B."),
})


def source_wav(reference_id):
    if type(reference_id) is not str or reference_id not in TRANSCRIPT_REFERENCES:
        raise ValueError("invalid_fixture_audio_reference")
    _,voice,_,_=REFERENCES[reference_id]
    source=Request("elevenlabs","fixture-tts","text_to_speech","Fixed source "+reference_id,2,AUDIO_FORMAT,voice)
    return render_wav(source)


def _canonical(value):
    return json.dumps(value,ensure_ascii=True,sort_keys=True,separators=(",",":")).encode("ascii")


def render_transcript(request):
    validate_local(request)
    if not is_transcript(request):
        raise ValueError("not_transcript_fixture")
    language,_,first,second=REFERENCES[request.reference_id]
    source=source_wav(request.reference_id)
    info=inspect_wav(source,2)
    result={"schema":SCHEMA,"simulated":True,"recognized_speech":False,
            "source":{"id":request.reference_id,"sha256":hashlib.sha256(source).hexdigest(),
                      "size_bytes":len(source),"duration_ms":info["duration_ms"],
                      "content_type":"audio/wav"},
            "language":language,"text":first+" "+second,
            "segments":[{"start_ms":0,"end_ms":1000,"text":first},
                        {"start_ms":1000,"end_ms":2000,"text":second}]}
    return _canonical(result)


def inspect_transcript(data,request):
    # Exact canonical fixture verifies schema, references, source hash, timing,
    # encoding, duplicate keys, type confusion, and excludes any injected text.
    if type(data) is not bytes or not 0<len(data)<=MAX_BYTES or data!=render_transcript(request):
        raise ValueError("invalid_transcript")
    return json.loads(data)
