"""API du tableau de bord : centre de décisions (liste, validation, issues incertaines).

Déplacé de server.py le 06/12/2026 (lot 10), sans changement de comportement."""

from __future__ import annotations

import json
import re

from .common import ApiError, _row


def approvals(cfg, db) -> list[dict]:
    from ..approvals import decision_version
    out = []
    for a in db.q("SELECT * FROM approvals WHERE status='uncertain' ORDER BY id"):  # issue inconnue : le propriétaire vérifie
        d = _row(a)
        d["decision_version"] = decision_version(a)
        d.pop("owner_authorization", None)
        d["payload"] = {k: v for k, v in json.loads(a["payload"]).items() if k != "html"}
        d["uncertain"] = True
        out.append(d)
    for a in db.q("SELECT * FROM approvals WHERE status='review' ORDER BY id"):     # en relecture : visibles, pas encore à décider
        d = _row(a)
        d["decision_version"] = decision_version(a)
        d.pop("owner_authorization", None)
        d["payload"] = {k: v for k, v in json.loads(a["payload"]).items() if k != "html"}
        d["in_review"] = True
        out.append(d)
    from ..legal import ready_for_owner
    for a in db.pending_approvals():
        d = _row(a)
        d["decision_version"] = decision_version(a)
        d.pop("owner_authorization", None)
        d["payload"] = json.loads(a["payload"])
        if not ready_for_owner(cfg, a):
            d["in_review"] = True
            d["review_pending"] = True
        if not d.get("in_review") and d.get("review_task") and not d.get("review"):
            t = db.task(d["review_task"])
            d["review_pending"] = bool(t and t["status"] in ("pending", "running"))
        if "html" in d["payload"]:                     # la page complète est servie à part (aperçu)
            d["payload"]["size"] = len(d["payload"].pop("html").encode("utf-8"))
        out.append(d)
    return out


def _version_argument(body):
    if "expected_version" not in body:
        return {}
    version = body["expected_version"]
    if not isinstance(version, str) or not re.fullmatch(r"[a-f0-9]{64}", version):
        raise ApiError(400, "Version de décision invalide")
    return {"expected_version": version}


def decide_approval(cfg, db, approval_id: int, body: dict) -> dict:
    from ..approvals import decide
    decision = body.get("decision")
    if decision not in ("approve", "reject"):
        raise ApiError(400, "decision doit valoir 'approve' ou 'reject'")
    if not db.approval(approval_id):
        raise ApiError(404, "Demande introuvable")
    from ..approvals import NotReady
    try:
        edits = body.get("edits") if isinstance(body.get("edits"), dict) else None
        msg = decide(cfg, db, approval_id, decision == "approve", str(body.get("note") or "")[:1000], edits,
                     override_legal=body.get("override_legal") is True, **_version_argument(body))
    except NotReady as e:
        raise ApiError(409, str(e))
    except ValueError as e:
        raise ApiError(400, str(e))
    current = db.approval(approval_id)
    return {"ok": True, "message": msg, "status": current["status"] if current else "unknown"}


def resolve_approval(cfg, db, approval_id: int, body: dict) -> dict:
    """Opération à l'issue incertaine : le propriétaire indique si elle a eu lieu (ex. email présent dans Gmail)."""
    from ..approvals import resolve_uncertain, NotReady
    if type(body.get("done")) is not bool:
        raise ApiError(400, "done doit valoir true ou false")
    a = db.approval(approval_id)
    if not a or a["status"] != "uncertain":
        raise ApiError(409, "Cette demande n'est pas dans l'état incertain")
    try:
        msg = resolve_uncertain(cfg, db, approval_id, body["done"], **_version_argument(body))
    except NotReady as e:
        raise ApiError(409, str(e))
    except ValueError as e:
        raise ApiError(400, str(e))
    current = db.approval(approval_id)
    return {"ok": True, "message": msg, "status": current["status"] if current else "unknown"}


def _post_approval(cfg, db, body, approval_id, *, demo_path=None):
    if demo_path is not None:
        row = db.approval(approval_id)
        if row is None or row["action"] != "decision":
            raise ApiError(403, "Seules les décisions fictives sans effet sont ouvertes")
    return decide_approval(cfg, db, approval_id, body)
