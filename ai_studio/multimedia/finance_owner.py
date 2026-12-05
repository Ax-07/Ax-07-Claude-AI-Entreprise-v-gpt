"""Owner-facing metadata/reconciliation boundary. No reservation or transport route."""
from dataclasses import asdict
from ai_studio import auth
from .contracts import Conflict, InvalidRequest
from .finance import FinanceAdapter
from .repository import Repository


def dispatch(cfg,db,session,job_id,action,body):
    if type(session) is not str or not auth.valid(cfg,session):
        raise Conflict("owner_session_required")
    shapes = {"prepare":{"task_id"},"authorize":{"fingerprint","confirmed"},
              "revoke":{"fingerprint","confirmed"},"status":{"fingerprint"},"view":set(),
              "reconcile":{"fingerprint","actual_microusd","invoice_checked"}}
    if action not in shapes or type(body) is not dict or set(body)!=shapes[action]:
        raise InvalidRequest("invalid_finance_action")
    # Legacy contract rejected even when the owner is authenticated.
    adapter=FinanceAdapter(cfg,db,Repository(cfg.data_dir/"multimedia"/"jobs.sqlite3"))
    if action=="prepare":
        q=adapter.prepare(job_id,body["task_id"])
        return {"quote":asdict(q),"fingerprint":q.fingerprint,**adapter.status(job_id,q.fingerprint),"live_enabled":False}
    if action=="view":
        q,state=adapter.view(job_id,session=session)
        return {"quote":asdict(q),"fingerprint":q.fingerprint,**state,"live_enabled":False}
    fp=body["fingerprint"]
    if action=="authorize":
        adapter.authorize(job_id,fp,confirmed=body["confirmed"],session=session)
    elif action=="revoke":
        adapter.revoke(job_id,fp,confirmed=body["confirmed"],session=session)
    elif action=="reconcile":
        adapter.reconcile(job_id,fp,body["actual_microusd"],invoice_checked=body["invoice_checked"],session=session)
    return {**adapter.status(job_id,fp),"live_enabled":False}
