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
    ("runway", "gen4.5"): Model("runway", "gen4.5", ("text_to_video", "image_to_video"),
        tuple(range(2, 11)), ("16:9", "9:16", "1:1"), False, 120000,
        "https://docs.dev.runwayml.com/guides/pricing/", "verified pricing; simulation only"),
    ("runway", "gen4_turbo"): Model("runway", "gen4_turbo", ("image_to_video",),
        (5, 10), ("16:9", "9:16", "1:1"), False, 50000,
        "https://docs.dev.runwayml.com/guides/pricing/", "verified pricing; simulation only"),
})


def list_models() -> tuple[Model, ...]:
    return tuple(MODELS.values())


def validate(request: Request) -> Model:
    if not isinstance(request, Request):
        raise InvalidRequest("invalid_request")
    if not all(type(v) is str for v in (request.provider, request.model, request.mode,
                                       request.prompt, request.ratio, request.scenario)):
        raise InvalidRequest("invalid_type")
    model = MODELS.get((request.provider, request.model))
    if model is None or not model.enabled:
        raise InvalidRequest("model_unavailable")
    if request.mode not in model.modes or request.ratio not in model.ratios:
        raise InvalidRequest("unsupported_parameters")
    if type(request.duration) is not int or request.duration not in model.durations:
        raise InvalidRequest("unsupported_duration")
    if not request.prompt.strip() or len(request.prompt) > 1000 or "\x00" in request.prompt:
        raise InvalidRequest("invalid_prompt")
    if request.scenario not in SCENARIOS:
        raise InvalidRequest("invalid_scenario")
    if request.mode == "image_to_image":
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
