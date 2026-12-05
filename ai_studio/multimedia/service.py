"""Manual offline service. No real provider registry or external transport."""
import json

from .catalog import estimate_local, is_local_fixture
from .contracts import DefinitiveRefusal, PaidDisabled, Request, State, UncertainSubmission
from .demo import local_provider
from .repository import Repository
from .media import download_demo


class Service:
    def __init__(self, repository: Repository):
        self.repository = repository

    def create(self, request_key, request: Request):
        if not is_local_fixture(request):
            raise PaidDisabled("paid_generation_disabled")
        return self.repository.create(request_key, request)

    def submit_next(self, job_id=None):
        with self.repository.operation_lock():
            return self._submit_locked(job_id)

    def _submit_locked(self, job_id=None):
        row = self.repository.claim(job_id=job_id)
        if row is None:
            return None
        try:
            request = Request(**json.loads(row["request_json"]))
            if not is_local_fixture(request) or estimate_local(request).upper_microusd != 0:
                raise PaidDisabled("paid_generation_disabled")
            remote = local_provider(request).submit(row["id"], request)
        except DefinitiveRefusal as exc:
            code = str(exc)
            if code not in ("auth","balance","limit","rate_limit","demo_only"):
                code = "provider_refusal"
            return self.repository.finish_submission(row["id"],row["claim_token"],State.FAILED,code=code)
        except UncertainSubmission:
            return self.repository.finish_submission(row["id"],row["claim_token"],State.UNCERTAIN,
                                                     code="submission_unknown")
        except Exception:
            # No raw response or prompt in error history, no replay.
            return self.repository.finish_submission(row["id"],row["claim_token"],State.UNCERTAIN,
                                                     code="unexpected_submission_error")
        return self.repository.finish_submission(row["id"],row["claim_token"],State.ACCEPTED,remote_id=remote)

    def poll(self, job_id):
        row = self.repository.get(job_id)
        if row["state"] not in ("accepted","running"):
            return row
        request = Request(**json.loads(row["request_json"]))
        if not is_local_fixture(request):
            raise PaidDisabled("paid_generation_disabled")
        status = local_provider(request).status(row["remote_id"],request,row["polls"])
        return self.repository.record_poll(job_id,row["revision"],status.state,status.error_code)

    def download(self, job_id):
        """Explicit local transfer, independent of provider submission."""
        return download_demo(self.repository, job_id)
