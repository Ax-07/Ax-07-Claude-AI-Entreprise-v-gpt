"""Immutable, offline catalog. Paid records are informational, never executable."""
from dataclasses import dataclass
from types import MappingProxyType
import re

from .contracts import InvalidRequest, Quote, Request

VERSION = "2026-11-30.phase-b.1"
IMAGE_VERSION = "2026-11-30.phase-f.1"
IMAGE_MODEL = "demo-image"
IMAGE_MODES = ("text_to_image", "image_to_image")
IMAGE_SIZES = MappingProxyType({"16:9": (640,360), "9:16": (360,640), "1:1": (512,512)})
AUDIO_VERSION = "2026-11-30.phase-g.1"
AUDIO_FORMAT = "pcm16_mono_16000"
AUDIO_RATE = 16000
TRANSCRIPT_VERSION = "2026-11-30.phase-g-transcript.1"
TRANSCRIPT_MODEL = "fixture-stt"
TRANSCRIPT_FORMAT = "json_transcript_v1"
TRANSCRIPT_REFERENCES = ("fixture-audio", "fixture-audio-b")
AUDIO_MODELS = MappingProxyType({
    "fixture-tts": "text_to_speech",
    "fixture-sfx": "sound_effects",
    "fixture-music": "text_to_music",
    "fixture-dubbing": "dubbing",
    "fixture-dialogue": "text_to_dialogue",
})
AUDIO_REFERENCES = MappingProxyType({
    "text_to_speech": ("fixture-voice-a", "fixture-voice-b"),
    "dubbing": ("fixture-audio",),
    "text_to_dialogue": ("fixture-dialogue-ab",),
    "speech_to_text": TRANSCRIPT_REFERENCES,
})
SCENARIOS = frozenset(("success", "slow", "queued", "auth", "balance", "limit",
                       "rate_limit", "network", "lost_response", "failed", "unknown",
                       "cancel", "download_failure"))
SAFE_ID = re.compile(r"[A-Za-z0-9_-]{1,128}\Z")


@dataclass(frozen=True)
class Model:
    provider: str
    id: str
    modes: tuple[str, ...]
    durations: tuple[int, ...]
    ratios: tuple[str, ...]
    enabled: bool
    microusd_per_second: int | None
    source: str
    status: str


MODELS = MappingProxyType({
    ("demo", "demo-video"): Model("demo", "demo-video", ("text_to_video", "image_to_video"),
        (2, 5, 10), ("16:9", "9:16", "1:1"), True, 0, "offline fixture", "simulated"),
    ("demo", IMAGE_MODEL): Model("demo", IMAGE_MODEL, IMAGE_MODES,
        (1,), tuple(IMAGE_SIZES), True, None, "offline PNG fixture", "simulated"),
    **{("elevenlabs", model): Model("elevenlabs", model, (mode,), (2,5,10),
        (AUDIO_FORMAT,), False, 0, "offline WAV fixture; no commercial price", "simulation only")
        for model,mode in AUDIO_MODELS.items()},
    ("elevenlabs", TRANSCRIPT_MODEL): Model("elevenlabs", TRANSCRIPT_MODEL, ("speech_to_text",), (2,),
        (TRANSCRIPT_FORMAT,), False, 0, "offline transcript fixture; no commercial price", "simulation only"),
    ("runway", "gen4.5"): Model("runway", "gen4.5", ("text_to_video", "image_to_video"),
        tuple(range(2, 11)), ("16:9", "9:16", "1:1"), False, 120000,
        "https://docs.dev.runwayml.com/guides/pricing/", "verified pricing; simulation only"),
    ("runway", "gen4_turbo"): Model("runway", "gen4_turbo", ("image_to_video",),
        (5, 10), ("16:9", "9:16", "1:1"), False, 50000,
        "https://docs.dev.runwayml.com/guides/pricing/", "verified pricing; simulation only"),
})


def list_models() -> tuple[Model, ...]:
    return tuple(MODELS.values())


def is_audio(request):
    return (isinstance(request, Request) and request.provider == "elevenlabs"
            and type(request.model) is str and type(request.mode) is str
            and AUDIO_MODELS.get(request.model) == request.mode)


def is_transcript(request):
    return (isinstance(request, Request) and request.provider == "elevenlabs"
            and request.model == TRANSCRIPT_MODEL and request.mode == "speech_to_text")


def is_elevenlabs_fixture(request):
    return is_audio(request) or is_transcript(request)


def is_local_fixture(request):
    return isinstance(request, Request) and (request.provider == "demo" or is_elevenlabs_fixture(request))


def validate(request: Request) -> Model:
    return _validate(request, audio_simulation=False)


def validate_local(request: Request) -> Model:
    return _validate(request, audio_simulation=is_elevenlabs_fixture(request))


def _validate(request: Request, *, audio_simulation: bool) -> Model:
    if not isinstance(request, Request):
        raise InvalidRequest("invalid_request")
    if not all(type(v) is str for v in (request.provider, request.model, request.mode,
                                       request.prompt, request.ratio, request.scenario)):
        raise InvalidRequest("invalid_type")
    model = MODELS.get((request.provider, request.model))
    if model is None or not (model.enabled or (audio_simulation and is_elevenlabs_fixture(request))):
        raise InvalidRequest("model_unavailable")
    if request.mode not in model.modes or request.ratio not in model.ratios:
        raise InvalidRequest("unsupported_parameters")
    if type(request.duration) is not int or request.duration not in model.durations:
        raise InvalidRequest("unsupported_duration")
    if not request.prompt.strip() or len(request.prompt) > 1000 or "\x00" in request.prompt:
        raise InvalidRequest("invalid_prompt")
    if request.scenario not in SCENARIOS:
        raise InvalidRequest("invalid_scenario")
    if is_elevenlabs_fixture(request):
        refs=AUDIO_REFERENCES.get(request.mode,())
        if refs:
            if type(request.reference_id) is not str or request.reference_id not in refs:
                raise InvalidRequest("fixture_audio_reference_required")
        elif request.reference_id is not None:
            raise InvalidRequest("unexpected_reference")
        try:
            request.prompt.encode("utf-8")
        except UnicodeError:
            raise InvalidRequest("invalid_prompt") from None
    elif request.mode == "image_to_image":
        if request.reference_id != "fixture-image":
            raise InvalidRequest("fixture_reference_required")
    elif request.mode == "image_to_video":
        if type(request.reference_id) is not str or not SAFE_ID.fullmatch(request.reference_id):
            raise InvalidRequest("invalid_reference_id")
    elif request.reference_id is not None:
        raise InvalidRequest("unexpected_reference")
    return model


def estimate(request: Request) -> Quote:
    model = validate(request)
    if model.id == IMAGE_MODEL:
        return Quote(IMAGE_VERSION, 0)
    rate = model.microusd_per_second
    return Quote(VERSION, None if rate is None else rate * request.duration)


def is_image(request):
    return request.provider == "demo" and request.model == IMAGE_MODEL and request.mode in IMAGE_MODES


def estimate_local(request: Request) -> Quote:
    if is_transcript(request):
        validate_local(request)
        return Quote(TRANSCRIPT_VERSION,0)
    if is_audio(request):
        validate_local(request)
        return Quote(AUDIO_VERSION,0)
    return estimate(request)
