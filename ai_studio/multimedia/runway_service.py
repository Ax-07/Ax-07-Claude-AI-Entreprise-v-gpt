"""Explicit Runway simulation on the SAME persistent queue as demo.
No real transport, no paid path, no second ledger. Local trusted callers only.
"""
import json

from .contracts import Conflict, PaidDisabled, Request, State
from .media import _root, _digest, TOKEN
from .runway import RunwayAdapter


class RunwaySimulationService:
    def __init__(self, repository, adapter):
        if type(adapter) is not RunwayAdapter:
            raise PaidDisabled("runway_live_disabled")
        self.repository = repository
        self.adapter = adapter

    def create(self, request_key, request):
        return self.repository.create_runway_simulation(request_key,request)

    def submit_next(self, job_id=None):
        with self.repository.operation_lock():
            row = self.repository.claim(runway_only=True,job_id=job_id)
            if row is None:
                return None
            try:
                request = Request(**json.loads(row["request_json"]))
                self.repository.runway_simulation(row["id"])
                if row["upper_microusd"] != 0:
                    raise PaidDisabled("runway_live_disabled")
                remote = self.adapter.submit(row["id"],request)
            except Exception:
                return self.repository.finish_submission(row["id"],row["claim_token"],State.UNCERTAIN,
                                                         code="submission_unconfirmed")
            return self.repository.finish_submission(row["id"],row["claim_token"],State.ACCEPTED,remote_id=remote)

    def poll(self, job_id):
        with self.repository.operation_lock():
            row = self.repository.get(job_id)
            self.repository.runway_simulation(job_id)
            if row["state"] not in ("accepted","running"):
                return row
            row = self.repository.begin_runway_poll(job_id)
            task = self.adapter.poll(row["remote_id"])
            return self.repository.record_runway_poll(job_id,row["revision"],task)

    def cancel(self, job_id):
        with self.repository.operation_lock():
            row = self.repository.begin_runway_cancel(job_id)
            try:
                result = self.adapter.cancel(row["remote_id"],prior_state=State(row["state"]))
                acknowledged = result.acknowledged
            except Exception:
                acknowledged = False
            return self.repository.finish_runway_cancel(job_id,acknowledged)

    def download(self, job_id):
        with self.repository.operation_lock():
            row = self.repository.get(job_id)
            self.repository.runway_simulation(job_id)
            if row["state"] != "succeeded":
                raise Conflict("media_not_available")
            history = self.repository.media_history(job_id)
            if history and history[-1]["state"] == "verified":
                result = history[-1]
                try:
                    root = _root(self.repository)
                    token = result["token"]
                    if not TOKEN.fullmatch(token):
                        raise Conflict("media_integrity")
                    folder = root/token
                    final = folder/"result.mp4"
                    if folder.is_symlink() or final.is_symlink() or not final.is_file():
                        raise Conflict("media_integrity")
                    if _digest(final) != (result["sha256"],result["size_bytes"]):
                        raise Conflict("media_integrity")
                except Exception:
                    raise Conflict("media_integrity") from None
                return result
            # Reserve the poll before any request; refresh ephemeral output only by GET.
            self.repository.begin_runway_poll(job_id,result_refresh=True)
            attempt = self.repository.begin_media(job_id,runway_simulated=True)
            if attempt is None:
                raise Conflict("download_attempt_limit")
            try:
                task = self.adapter.refresh_result(row["remote_id"])
                if task.state != State.SUCCEEDED:
                    raise Conflict("output_unavailable")
                request = Request(**json.loads(row["request_json"]))
                metadata = self.adapter.download(row["remote_id"],request,_root(self.repository),
                                                 token=attempt["token"])
            except Exception:
                return self.repository.finish_media(attempt["token"],code="runway_download_failed")
            return self.repository.finish_media(attempt["token"],metadata=metadata)
