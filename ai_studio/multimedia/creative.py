"""Owner-session Creative API facade, simulation ONLY. No dormant HTTPS import."""
from contextlib import contextmanager, ExitStack
from dataclasses import asdict
from time import monotonic, sleep
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from uuid import UUID

from .catalog import list_models, estimate_local, VERSION, IMAGE_VERSION, IMAGE_MODEL, IMAGE_SIZES, is_image, is_audio, is_local_fixture, AUDIO_VERSION, AUDIO_MODELS, AUDIO_REFERENCES, AUDIO_RATE, TRANSCRIPT_VERSION, TRANSCRIPT_MODEL, is_transcript, is_elevenlabs_fixture
from .contracts import Conflict, InvalidRequest, PaidDisabled, Request, State
from .locking import operation_lock
from .media import MAX_FILE, TOKEN, _root, _tool, media_filename, media_content_type
from .repository import Repository
from .runway import (DownloadReply, FixtureTransport, Reply, RunwayAdapter,
                     RATIOS, PRICE_VERSION, PRICE_CHECKED, estimate_runway)
from .runway_service import RunwaySimulationService
from .service import Service

PROVIDERS=("demo","runway","elevenlabs")
PREF="creative_preferred_provider"
JOB_ID=re.compile(r"[0-9a-f]{32}\Z")
FIXTURE_URL="https://dnznrvs05pmza.cloudfront.net/creative-fixture.mp4"
FIXTURE_IP="93.184.216.34"
FIELDS={"provider","model","mode","prompt","duration","ratio","reference_id"}


def _exact(body,fields):
    if type(body) is not dict or set(body)!=set(fields):
        raise InvalidRequest("invalid_fields")


def _request(body):
    _exact(body,FIELDS)
    if type(body["prompt"]) is not str:
        raise InvalidRequest("invalid_prompt")
    try:
        if len(body["prompt"].encode("utf-16-le"))>2000:
            raise InvalidRequest("invalid_prompt")
    except UnicodeError:
        raise InvalidRequest("invalid_prompt") from None
    if body["provider"] not in PROVIDERS:
        raise PaidDisabled("paid_generation_disabled")
    if body["mode"] in ("image_to_video","image_to_image") and body["reference_id"]!="fixture-image":
        raise InvalidRequest("fixture_reference_required")
    request=Request(**body)
    _quote(request)
    return request


def _quote(request):
    if request.provider=="runway":
        quote=estimate_runway(request)
        return {"estimated_microusd":quote.microusd,"version":quote.version,"payable_microusd":0,"simulated":True}
    quote=estimate_local(request)
    return {"estimated_microusd":0,"version":quote.catalog_version,"payable_microusd":0,"simulated":True,
            "unit":"image" if is_image(request) else "second","quantity":request.duration,
            **({"commercial_price":None,"characters":len(request.prompt)} if is_elevenlabs_fixture(request) else {})}


def _catalog():
    result=[]
    for m in list_models():
        # Mode-specific restrictions follow the exact validators, not free-text metadata.
        for mode in m.modes:
            ratios=[r for r in m.ratios if not (m.provider=="runway" and mode=="text_to_video" and r=="1:1")]
            transcript=m.id==TRANSCRIPT_MODEL
            audio=m.provider=="elevenlabs"
            result.append({"provider":m.provider,"model":m.id,"mode":mode,
                           "durations":list(m.durations),"ratios":ratios,
                           "microusd_per_second":m.microusd_per_second,
                           "unit":"image" if m.id==IMAGE_MODEL else "second",
                           "microusd_per_image":0 if m.id==IMAGE_MODEL else None,
                           "dimensions":{r:list(IMAGE_SIZES[r]) for r in ratios} if m.id==IMAGE_MODEL else None,
                           "media_kind":"text" if transcript else "audio" if audio else "image" if m.id==IMAGE_MODEL else "video",
                           "reference_ids":list(AUDIO_REFERENCES.get(mode,())) if audio else ["fixture-image"] if mode.startswith("image_to_") else [],
                           "sample_rate":AUDIO_RATE if audio and not transcript else None,
                           "commercial_price":None if audio else m.microusd_per_second,
                           "price_version":PRICE_VERSION if m.provider=="runway" else TRANSCRIPT_VERSION if transcript else AUDIO_VERSION if audio else IMAGE_VERSION if m.id==IMAGE_MODEL else VERSION,
                           "simulation_available":True,"live_enabled":False})
    return result


def _settings(db):
    value=db.kv_get(PREF)
    from ai_studio.tts import EL_MODEL
    return {"preferred_provider":value if value in PROVIDERS else "demo",
            "providers":[{"id":"demo","simulation_available":True,"live_enabled":False},
                         {"id":"runway","simulation_available":True,"live_enabled":False,
                          "secret_configured":bool(os.environ.get("RUNWAYML_API_SECRET"))},
                         {"id":"elevenlabs","simulation_available":True,"live_enabled":False,"secret_required":False}],
            "price_checked":PRICE_CHECKED,"live_enabled":False,
            "existing_tts_model":EL_MODEL,"audio_capabilities":[{"mode":mode,"simulation_available":True,"output":"audio/wav"} for mode in AUDIO_MODELS.values()]+[
                {"mode":"speech_to_text","simulation_available":True,"output":"application/json","schema":"creative.transcript.fixture.v1"},
                {"mode":"voice_cloning","simulation_available":False,"reason":"authorized_voice_required"},
                {"mode":"image_video","simulation_available":False,"reason":"optional_not_enabled"}]}


def _fixture(row,action,download=None):
    req=Request(**json.loads(row["request_json"]))
    remote=str(UUID(row["id"])) if not row["remote_id"] else row["remote_id"]
    path="/v1/tasks/"+remote
    replies={}
    if action=="submit":
        replies[("POST","/v1/"+req.mode)]=[Reply(200,{"id":remote})]
    elif action=="poll":
        value={"id":remote,"status":"RUNNING","progress":.5} if row["state"]=="accepted" else {
            "id":remote,"status":"SUCCEEDED","output":[FIXTURE_URL]}
        replies[("GET",path)]=[Reply(200,value)]
    elif action=="cancel":
        replies[("GET",path)]=[Reply(200,{"id":remote,"status":"RUNNING"})]
        replies[("DELETE",path)]=[Reply(204)]
    elif action=="download":
        replies[("GET",path)]=[Reply(200,{"id":remote,"status":"SUCCEEDED","output":[FIXTURE_URL]})]
    return RunwayAdapter(FixtureTransport(replies,{FIXTURE_URL:download} if download else None))


def _fake_video(request):
    width,height=map(int,RATIOS[request.ratio].split(":"))
    with tempfile.TemporaryDirectory(prefix="creative-fixture-") as temp:
        path=Path(temp)/"fixture.mp4"
        subprocess.run([_tool("ffmpeg"),"-nostdin","-v","error","-f","lavfi","-i",
                        f"color=c=blue:s={width}x{height}:r=12","-t",str(request.duration),
                        "-an","-c:v","libx264","-threads","1","-pix_fmt","yuv420p",
                        "-movflags","+faststart","-fs",str(MAX_FILE),"-f","mp4",str(path)],
                       check=True,timeout=30,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        with path.open("rb") as stream:
            data=stream.read(MAX_FILE+1)
        if not 0<len(data)<=MAX_FILE:
            raise Conflict("fixture_size")
    return DownloadReply(200,(FIXTURE_IP,),FIXTURE_IP,"video/mp4",len(data),
                         tuple(data[i:i+65536] for i in range(0,len(data),65536)))


def _safe_code(value):
    # Stable codes only, not arbitrary provider errors or paths.
    return value if type(value) is str and re.fullmatch(r"[a-z0-9_]{1,64}",value) else None


class Creative:
    def __init__(self,cfg,db):
        self.db=db
        self.repo=Repository(cfg.data_dir/"multimedia"/"jobs.sqlite3")

    def _job(self,job_id):
        if type(job_id) is not str or not JOB_ID.fullmatch(job_id):
            raise InvalidRequest("invalid_job_id")
        row=self.repo.get(job_id)
        req=Request(**json.loads(row["request_json"]))
        if req.provider not in PROVIDERS or row["upper_microusd"]!=0:
            raise PaidDisabled("paid_generation_disabled")
        if req.provider=="runway":
            self.repo.runway_simulation(job_id)
        elif not is_local_fixture(req):
            raise PaidDisabled("paid_generation_disabled")
        return row,req

    def _public(self,row):
        row,req=self._job(row["id"])
        sim=self.repo.runway_simulation(row["id"]) if req.provider=="runway" else {}
        media=self.repo.media_history(row["id"])
        last=media[-1] if media else None
        return {"id":row["id"],"request":{k:getattr(req,k) for k in FIELDS},
                "state":row["state"],"request_hash":row["request_hash"],
                "catalog_version":row["catalog_version"],"created_at":row["created_at"],
                "updated_at":row["updated_at"],"progress":sim.get("progress"),
                "error_code":_safe_code(row["error_code"]),
                "estimated_microusd":sim.get("estimated_microusd",0),"payable_microusd":0,
                "simulated":True,"media_kind":"text" if is_transcript(req) else "audio" if is_audio(req) else "image" if is_image(req) else "video",
                "audio_format":{"sample_rate":AUDIO_RATE,"channels":1,"bits_per_sample":16} if is_audio(req) else None,
                "media_content_type":media_content_type(req),"media_state":last["state"] if last else None,
                "media_error":_safe_code(last["error_code"]) if last else None,
                "preview_url":"/api/creative/jobs/"+row["id"]+"/preview"
                    if row["state"]=="succeeded" and last and last["state"]=="verified" else None}

    def status(self,offset=0):
        return {"settings":_settings(self.db),"catalog":_catalog(),
                "jobs":[self._public(r) for r in self.repo.list_recent(offset=offset)],
                "offset":offset,"simulated":True}

    def settings(self,body):
        _exact(body,{"preferred_provider"})
        if body["preferred_provider"] not in PROVIDERS:
            raise InvalidRequest("invalid_provider")
        self.db.kv_set(PREF,body["preferred_provider"])
        return _settings(self.db)

    def estimate(self,body):
        return _quote(_request(body))

    def create(self,body):
        _exact(body,FIELDS|{"request_key"})
        request=_request({k:body[k] for k in FIELDS})
        row=(self.repo.create_runway_simulation(body["request_key"],request) if request.provider=="runway"
             else Service(self.repo).create(body["request_key"],request))
        if row["state"]=="draft":
            try:
                row=self.repo.request_approval(row["id"])
            except Conflict:
                row=self.repo.get(row["id"])
        return self._public(row)

    def action(self,job_id,action,body):
        row,request=self._job(job_id)
        if action=="approve":
            _exact(body,{"confirmed","request_hash"})
            if body["confirmed"] is not True:
                raise Conflict("confirmation_required")
            self.repo.approve_demo(job_id,body["request_hash"],"creative-"+job_id)
            return self._public(row)
        if action in ("cancel","resolve","recover"):
            _exact(body,{"confirmed"})
            if body["confirmed"] is not True:
                raise Conflict("confirmation_required")
        else:
            _exact(body,set())
        service=Service(self.repo) if is_local_fixture(request) else RunwaySimulationService(self.repo,_fixture(row,action))
        if action=="submit":
            if row["state"]!="ready":
                raise Conflict("invalid_transition")
            if service.submit_next(job_id) is None:
                raise Conflict("queue_busy")
        elif action=="poll":
            if is_local_fixture(request):
                with self.repo.operation_lock():
                    service.poll(job_id)
            else:
                service.poll(job_id)
        elif action=="cancel":
            if row["state"] in ("draft","awaiting_approval","ready","cancelled"):
                self.repo.cancel_local(job_id)
            elif is_local_fixture(request):
                self.repo.cancel_active_demo(job_id)
            else:
                service.cancel(job_id)
        elif action=="resolve":
            self.repo.resolve_demo_uncertain(job_id,confirmed=True)
        elif action=="recover":
            self.repo.recover_submission(job_id,worker_stopped=True)
        elif action=="download":
            if row["state"]!="succeeded":
                raise Conflict("media_not_available")
            if is_local_fixture(request):
                service.download(job_id)
            else:
                # Bound local FFmpeg preparation across HTTP workers; no network.
                with operation_lock(self.repo.path.with_name(self.repo.path.name+".creative-render.lock")):
                    history=self.repo.media_history(job_id)
                    fixture=None if history and history[-1]["state"]=="verified" else _fake_video(request)
                    RunwaySimulationService(self.repo,_fixture(row,action,fixture)).download(job_id)
        else:
            raise InvalidRequest("unknown_action")
        return self._public(row)

    def preview(self,job_id):
        return self.preview_asset(job_id)[0]

    @contextmanager
    def _preview_lock(self):
        """Wait briefly for an existing read/write mutex, never bypass it.

        Browsers open several media previews simultaneously after rendering a
        page. Retry only acquisition of this existing mutex, never a generation,
        SQL transaction, validation error, P0 veto or the protected body.
        """
        deadline = monotonic() + 2.0
        with ExitStack() as stack:
            while True:
                try:
                    stack.enter_context(self.repo.operation_lock())
                except Conflict as exc:
                    remaining = deadline - monotonic()
                    if str(exc) != "operation_busy" or remaining <= 0:
                        raise
                    sleep(min(0.025, remaining))
                else:
                    break
            yield

    def preview_asset(self,job_id):
        with self._preview_lock():
            row,request=self._job(job_id)
            history=self.repo.media_history(job_id)
            if row["state"]!="succeeded" or not history or history[-1]["state"]!="verified":
                raise Conflict("media_not_available")
            result=history[-1]
            token=result["token"]
            if not TOKEN.fullmatch(token):
                raise Conflict("media_integrity")
            root=_root(self.repo)
            folder=root/token
            path=folder/media_filename(request)
            if folder.is_symlink() or path.is_symlink() or not path.is_file():
                raise Conflict("media_integrity")
            with path.open("rb") as stream:
                data=stream.read(MAX_FILE+1)
            if not 0<len(data)<=MAX_FILE or len(data)!=result["size_bytes"] or hashlib.sha256(data).hexdigest()!=result["sha256"]:
                raise Conflict("media_integrity")
            if is_transcript(request):
                from .transcript_fixture import inspect_transcript
                try:
                    inspect_transcript(data,request)
                except ValueError:
                    raise Conflict("media_integrity") from None
            return data,media_content_type(request)

    def history(self,job_id):
        row,_=self._job(job_id)
        return {"job":self._public(row),"events":[{"state":e["state"],"code":_safe_code(e["code"]),"at":e["at"]}
                for e in self.repo.history(job_id)],
                "media":[{k:m[k] for k in ("attempt","state","size_bytes","width","height","duration_ms")}
                         for m in self.repo.media_history(job_id)]}
