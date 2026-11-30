"""Runway API contract adapter (offline fixtures ONLY; no HTTP client, no API key)."""
from dataclasses import dataclass
import math
import time
from threading import RLock
from uuid import UUID

from .catalog import MODELS, SAFE_ID
from .contracts import Conflict, InvalidRequest, PaidDisabled, Request, State, UncertainSubmission

API_VERSION = "2024-11-06"
PRICE_VERSION = "2026-11-30.runway.standard.1"
PRICE_SOURCE = "https://docs.dev.runwayml.com/guides/pricing/"
PRICE_CHECKED = "2026-11-30"
RATIOS = {"16:9":"1280:720", "9:16":"720:1280", "1:1":"960:960"}
ACTIVE = (State.ACCEPTED, State.RUNNING)
REFERENCE_FIXTURES = {"fixture-image": "https://fixture.invalid/reference.png"}


@dataclass(frozen=True)
class Estimate:
    model: str
    credits: int
    microusd: int
    version: str = PRICE_VERSION
    checked_at: str = PRICE_CHECKED
    actual_microusd: None = None
    simulated: bool = True


@dataclass(frozen=True)
class Reply:
    status: int
    payload: object = None


@dataclass(frozen=True)
class DownloadReply:
    status: int
    addresses: tuple[str, ...]
    peer: str
    content_type: str
    content_length: int
    chunks: tuple[bytes, ...]


class FixtureTransport:
    """Scripted responses; no socket, credential storage, SDK or fallback."""
    def __init__(self, replies=None, downloads=None):
        self._replies = {k:list(v) for k,v in (replies or {}).items()}
        self._downloads = dict(downloads or {})
        self.calls = []
        self.headers = []

    def request(self, method, path, body=None, *, headers=None):
        if headers != {"X-Runway-Version":API_VERSION,"Content-Type":"application/json",
                       "Authorization":"Bearer fixture-only"}:
            raise OSError("fixture_headers_invalid")
        self.headers.append(dict(headers))
        self.calls.append((method,path,body))
        entries = self._replies.get((method,path),[])
        if not entries:
            raise OSError("fixture_missing")
        response = entries.pop(0)
        if isinstance(response, Exception):
            raise response
        if type(response) is not Reply:
            raise OSError("fixture_invalid")
        return response

    def download(self, url):
        # No Authorization header and no redirect handling.
        self.calls.append(("DOWNLOAD","fixture",None))
        response = self._downloads.get(url)
        if type(response) is not DownloadReply:
            raise OSError("fixture_missing")
        return response


def _validate(request):
    if type(request) is not Request or request.provider != "runway":
        raise InvalidRequest("invalid_provider")
    if not all(type(v) is str for v in (request.model,request.mode,request.prompt,request.ratio,request.scenario)):
        raise InvalidRequest("invalid_type")
    model = MODELS.get(("runway",request.model))
    if model is None or request.mode not in model.modes or request.ratio not in model.ratios:
        raise InvalidRequest("unsupported_parameters")
    if type(request.duration) is not int or request.duration not in model.durations:
        raise InvalidRequest("unsupported_duration")
    if request.mode == "text_to_video" and request.ratio == "1:1":
        raise InvalidRequest("unsupported_ratio")
    if not request.prompt.strip() or "\x00" in request.prompt:
        raise InvalidRequest("invalid_prompt")
    try:
        if len(request.prompt.encode("utf-16-le")) > 2000:
            raise InvalidRequest("invalid_prompt")
    except UnicodeError:
        raise InvalidRequest("invalid_prompt") from None
    if request.scenario != "success":
        raise InvalidRequest("use_transport_fixture")
    if request.mode == "image_to_video":
        if type(request.reference_id) is not str or request.reference_id not in REFERENCE_FIXTURES:
            raise InvalidRequest("unapproved_fixture_reference")
    elif request.reference_id is not None:
        raise InvalidRequest("unexpected_reference")
    return model


def estimate_runway(request):
    model = _validate(request)
    amount = model.microusd_per_second * request.duration
    return Estimate(model.id, amount // 10000, amount)


def build_request(request):
    _validate(request)
    body = {"model":request.model, "promptText":request.prompt,
            "ratio":RATIOS[request.ratio], "duration":request.duration}
    if request.mode == "image_to_video":
        body["promptImage"] = REFERENCE_FIXTURES[request.reference_id]
    return "/v1/" + request.mode, body


def _id(value):
    if type(value) is not str:
        raise InvalidRequest("invalid_remote_id")
    try:
        parsed = UUID(value)
    except (ValueError,AttributeError):
        raise InvalidRequest("invalid_remote_id") from None
    if parsed.version != 4 or str(parsed) != value:
        raise InvalidRequest("invalid_remote_id")
    return value


@dataclass(frozen=True)
class Task:
    remote_id: str
    state: State
    progress: float | None = None
    error_code: str | None = None
    # Output URL is deliberately not exposed here (potential signed credential).
    actual_microusd: None = None
    simulated: bool = True


@dataclass(frozen=True)
class Cancellation:
    acknowledged: bool
    state: State
    actual_microusd: None = None
    simulated: bool = True


class RunwayAdapter:
    """Only explicit fixture mode is supported. Never registered with paid service."""
    def __init__(self, transport=None, *, clock=time.monotonic):
        if type(transport) is not FixtureTransport:
            raise PaidDisabled("runway_live_disabled")
        self._transport = transport
        self._clock = clock
        self._last_poll = {}
        self._tasks = {}
        self._outputs = {}
        self._cancel_attempted = set()
        self._submissions = {}
        self._requests = {}
        self._lock = RLock()

    def _request(self, method, path, body=None):
        # Literal marker for wire-format fixtures, NOT an API key or live auth.
        return self._transport.request(method,path,body,headers={
            "X-Runway-Version":API_VERSION,"Content-Type":"application/json",
            "Authorization":"Bearer fixture-only"})

    def list_models(self):
        return ("gen4.5","gen4_turbo")

    def check_connection(self):
        try:
            r = self._request("GET","/v1/organization")
            return (r.status == 200 and type(r.payload) is dict
                    and type(r.payload.get("creditBalance")) is int
                    and r.payload["creditBalance"] >= 0)
        except Exception:
            return False

    def submit(self, job_id, request):
        with self._lock:
            return self._submit(job_id,request)

    def _submit(self, job_id, request):
        if type(job_id) is not str or not SAFE_ID.fullmatch(job_id):
            raise InvalidRequest("invalid_job_id")
        # No POST retry, even for malformed success or lost response.
        path,body = build_request(request)
        if job_id in self._submissions:
            previous,remote = self._submissions[job_id]
            if previous != request:
                raise Conflict("request_key_reused")
            if remote is None:
                raise UncertainSubmission("submission_unconfirmed")
            return remote
        self._submissions[job_id] = (request,None)
        try:
            r = self._request("POST",path,body)
            if r.status != 200 or type(r.payload) is not dict:
                raise UncertainSubmission("submission_unconfirmed")
            remote = _id(r.payload.get("id"))
        except Exception:
            raise UncertainSubmission("submission_unconfirmed") from None
        if remote in self._requests:
            raise UncertainSubmission("submission_unconfirmed")
        self._submissions[job_id] = (request,remote)
        self._requests[remote] = request
        self._tasks[remote] = Task(remote,State.ACCEPTED)
        return remote

    def poll(self, remote_id):
        with self._lock:
            return self._poll(remote_id)

    def refresh_result(self, remote_id):
        """Explicit GET for a fresh ephemeral URL; never POST."""
        with self._lock:
            return self._poll(remote_id,refresh=True)

    def _poll(self, remote_id, refresh=False):
        remote = _id(remote_id)
        now = self._clock()
        old = self._tasks.get(remote)
        if old is not None and old.state not in ACTIVE and not refresh:
            return old
        if refresh and old is not None and old.state not in (State.SUCCEEDED,State.UNCERTAIN):
            raise Conflict("media_not_available")
        if remote in self._last_poll and now-self._last_poll[remote] < 5:
            raise Conflict("poll_too_soon")
        self._last_poll[remote] = now
        try:
            r = self._request("GET","/v1/tasks/"+remote)
        except Exception:
            raise Conflict("poll_unavailable") from None
        if r.status in (429,500,502,503,504):
            raise Conflict("poll_unavailable")
        if r.status != 200 or type(r.payload) is not dict or r.payload.get("id") != remote:
            task = Task(remote,State.UNCERTAIN,error_code="remote_state_unknown")
        else:
            p = r.payload
            status = p.get("status")
            if status in ("PENDING","THROTTLED"):
                task = Task(remote,State.ACCEPTED)
            elif status == "RUNNING":
                progress = p.get("progress")
                if type(progress) not in (int,float) or not 0 <= progress <= 1 or not math.isfinite(progress):
                    progress = None
                task = Task(remote,State.RUNNING,progress)
            elif status == "SUCCEEDED":
                output = p.get("output")
                if type(output) is not list or len(output)!=1 or type(output[0]) is not str:
                    task = Task(remote,State.UNCERTAIN,error_code="invalid_output")
                else:
                    from .runway_download import validate_url
                    try:
                        validate_url(output[0])
                    except InvalidRequest:
                        task = Task(remote,State.UNCERTAIN,error_code="unsafe_output")
                    else:
                        self._outputs[remote] = output[0]
                        task = Task(remote,State.SUCCEEDED)
            elif status == "FAILED":
                task = Task(remote,State.FAILED,error_code="remote_failure")
            elif status == "CANCELED":
                task = Task(remote,State.CANCELLED)
            else:
                task = Task(remote,State.UNCERTAIN,error_code="remote_state_unknown")
        if old and old.state == State.RUNNING and task.state == State.ACCEPTED:
            task = Task(remote,State.UNCERTAIN,error_code="remote_state_regression")
        self._tasks[remote] = task
        return task

    def cancel(self, remote_id, *, prior_state=None):
        with self._lock:
            return self._cancel(remote_id,prior_state)

    def _cancel(self, remote_id, prior_state):
        remote = _id(remote_id)
        old = self._tasks.get(remote)
        if old is None and prior_state in ACTIVE:
            old = Task(remote,prior_state)
        if old is None or old.state not in ACTIVE or remote in self._cancel_attempted:
            raise Conflict("cancellation_not_allowed")
        now = self._clock()
        if remote in self._last_poll and now-self._last_poll[remote] < 5:
            raise Conflict("poll_too_soon")
        self._last_poll[remote] = now
        self._cancel_attempted.add(remote)
        # DELETE can delete completed tasks: require a fresh provider poll first.
        # Simulation still cannot eliminate the race between GET and DELETE.
        try:
            r = self._request("GET","/v1/tasks/"+remote)
            if r.status != 200 or type(r.payload) is not dict or r.payload.get("id") != remote:
                raise Conflict("cancel_state_unknown")
            if r.payload.get("status") not in ("PENDING","THROTTLED","RUNNING"):
                raise Conflict("cancel_state_not_active")
        except Exception:
            self._tasks[remote] = Task(remote,State.UNCERTAIN,error_code="cancel_state_unknown")
            return Cancellation(False,State.UNCERTAIN)
        try:
            r = self._request("DELETE","/v1/tasks/"+remote)
            acknowledged = r.status == 204
        except Exception:
            acknowledged = False
        # Acknowledgement is not proof of interruption or refund.
        self._tasks[remote] = Task(remote,State.UNCERTAIN,error_code="cancellation_unreconciled")
        return Cancellation(acknowledged,State.UNCERTAIN)

    def download(self, remote_id, request, storage_root, *, token=None):
        remote = _id(remote_id)
        _validate(request)
        if remote in self._requests and self._requests[remote] != request:
            raise Conflict("request_mismatch")
        task = self._tasks.get(remote)
        if task is None or task.state != State.SUCCEEDED or remote not in self._outputs:
            raise Conflict("media_not_available")
        from .runway_download import download_fixture
        return download_fixture(self._transport,self._outputs[remote],request,storage_root,token=token)
