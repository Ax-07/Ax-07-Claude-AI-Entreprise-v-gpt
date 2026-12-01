"""Deterministic, offline provider. No HTTP, secrets, timers or charges."""
from .contracts import DefinitiveRefusal, RemoteStatus, Request, State, UncertainSubmission
from .catalog import IMAGE_MODEL, AUDIO_MODELS, TRANSCRIPT_MODEL, is_elevenlabs_fixture, validate_local


class DemoProvider:
    provider = "demo"
    prefix = "demo-"

    def check_connection(self):
        return True

    def list_models(self):
        return ("demo-video", IMAGE_MODEL)

    def submit(self, job_id: str, request: Request) -> str:
        if request.provider != self.provider or request.model not in self.list_models():
            raise DefinitiveRefusal("demo_only")
        validate_local(request)
        if request.scenario in ("auth", "balance", "limit", "rate_limit"):
            raise DefinitiveRefusal(request.scenario)
        if request.scenario in ("network", "lost_response"):
            raise UncertainSubmission("submission_unknown")
        return self.prefix + job_id

    def status(self, remote_id, request, polls):
        if request.provider != self.provider or request.model not in self.list_models() or not remote_id.startswith(self.prefix):
            return RemoteStatus(State.UNCERTAIN, "unknown_remote_id")
        if request.scenario == "unknown":
            return RemoteStatus(State.UNCERTAIN, "unknown_remote_state")
        if request.scenario == "queued" and polls < 3:
            return RemoteStatus(State.ACCEPTED)
        if polls < (5 if request.scenario == "slow" else 1):
            return RemoteStatus(State.RUNNING)
        if request.scenario == "failed":
            return RemoteStatus(State.FAILED, "remote_failure")
        if request.scenario == "cancel":
            return RemoteStatus(State.CANCELLED)
        return RemoteStatus(State.SUCCEEDED)


class ElevenLabsFixtureProvider(DemoProvider):
    """No client, key, SDK or real ElevenLabs transport; common deterministic states."""
    provider = "elevenlabs"
    prefix = "elevenlabs-fixture-"

    def list_models(self):
        return (*AUDIO_MODELS,TRANSCRIPT_MODEL)


def local_provider(request):
    if request.provider == "demo":
        return DemoProvider()
    if request.provider == "elevenlabs":
        if is_elevenlabs_fixture(request):
            return ElevenLabsFixtureProvider()
    raise DefinitiveRefusal("demo_only")
