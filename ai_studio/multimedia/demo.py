"""Deterministic, offline provider. No HTTP, secrets, timers or charges."""
from .contracts import DefinitiveRefusal, RemoteStatus, Request, State, UncertainSubmission


class DemoProvider:
    def check_connection(self):
        return True

    def list_models(self):
        return ("demo-video",)

    def submit(self, job_id: str, request: Request) -> str:
        if request.provider != "demo" or request.model != "demo-video":
            raise DefinitiveRefusal("demo_only")
        if request.scenario in ("auth", "balance", "limit", "rate_limit"):
            raise DefinitiveRefusal(request.scenario)
        if request.scenario in ("network", "lost_response"):
            raise UncertainSubmission("submission_unknown")
        return "demo-" + job_id

    def status(self, remote_id, request, polls):
        if not remote_id.startswith("demo-"):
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
