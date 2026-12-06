"""API locale + tableau de bord Command HQ.

Lancement : python -m ai_studio serveur   →   http://127.0.0.1:8765

Sécurité :
- écoute uniquement sur 127.0.0.1 (jamais sur le réseau) ;
- l'en-tête Host doit être 127.0.0.1 ou localhost (protection contre le « DNS rebinding ») ;
- toute requête qui modifie quelque chose (POST) doit porter l'en-tête X-AI-Studio: 1, qu'une page web
  d'un autre site ne peut pas envoyer sans autorisation CORS : un site malveillant ouvert dans ton
  navigateur ne peut donc pas valider une action à ta place.
"""
from __future__ import annotations

import hashlib
import base64
import json
import os
import re
import sys
import mimetypes
import threading
import logging
import uuid
import io
import time
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .agents import DIVISION_OF, ROLES
from .db import DB, now

WEB_DIR = Path(__file__).resolve().parent / "web"
POLE_COLORS = {"pdg": "#818CF8", "recherche": "#34D399", "marketing": "#60A5FA", "ventes": "#A78BFA",
               "support": "#FBBF24", "data": "#F1F5F9", "finance": "#F472B6",
               "atelier": "#FB923C", "developpement": "#22D3EE", "chef_projet": "#A5B4FC", "juridique": "#CBD5E1",
               "securite": "#F87171", "rh": "#E879F9", "video": "#F43F5E"}
ALLOWED_HOSTS = {"127.0.0.1", "localhost"}


class ApiError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def _incident(exc: Exception, stage: str) -> str:
    """Diagnostic borné : ni message d'exception, ni données HTTP, ni chemins."""
    incident = uuid.uuid4().hex
    frames = []
    tb = exc.__traceback__
    while tb is not None:
        frames.append(f"{tb.tb_frame.f_code.co_name}:{tb.tb_lineno}")
        tb = tb.tb_next
    logging.getLogger(__name__).error(
        "Incident HTTP %s étape=%s type=%s frames=%s",
        incident, stage, type(exc).__name__, ">".join(frames[-12:]))
    return incident


def _query_int(value, default: int) -> int:
    try:
        # Borne compatible SQLite, sans conversion flottante ni valeur brute dans l'erreur.
        n = int(value or default)
        if not -(2**63) <= n < 2**63:
            raise ValueError
        return n
    except (ValueError, TypeError):
        raise ApiError(400, "Paramètre numérique invalide") from None


def _preview_file(cfg, value, directory: str) -> Path:
    base = Path(cfg.data_dir).resolve() / directory
    try:
        path = Path(value or "").resolve()
        if base.resolve() != base or base not in path.parents or not path.is_file():
            raise ApiError(404, "Média hors du répertoire autorisé ou introuvable")
        return path
    except (OSError, RuntimeError, ValueError):
        raise ApiError(404, "Média introuvable") from None


def _dashboard_csp(data: bytes) -> str:
    """Empreinte générée à la construction du cockpit, LF canonique."""
    scripts = re.findall(rb"<script>(.*?)</script>", data.replace(b"\r\n", b"\n"), re.S)
    if len(scripts) != 1:
        raise ApiError(503, "Cockpit non qualifié : script divergent")
    digest = base64.b64encode(hashlib.sha256(scripts[0]).digest()).decode("ascii")
    try:
        expected = (WEB_DIR / "dashboard-csp.sha256").read_text(encoding="ascii").strip()
    except OSError:
        raise ApiError(503, "Empreinte du cockpit indisponible") from None
    if digest != expected:
        raise ApiError(503, "Cockpit non qualifié : empreinte divergente")
    return ("default-src 'self'; script-src 'self' 'sha256-" + digest + "'; "
            "script-src-attr 'none'; style-src 'self' 'unsafe-inline'; font-src 'self'; "
            "img-src 'self' data:; connect-src 'self'; object-src 'none'; "
            "base-uri 'none'; form-action 'self'; frame-ancestors 'none'")


def _row(r) -> dict:
    return {k: r[k] for k in r.keys()}


# ====================================================================== lecture des données
def engine_state(cfg, db) -> dict:
    last = db.kv_get("last_cycle_at")
    alive = False
    if last:
        age = (now() - datetime.fromisoformat(last)).total_seconds()
        alive = age < max(180, int(cfg["runtime"]["cycle_seconds"]) * 3 + 120)
    paused = db.one("SELECT message, ts FROM events WHERE kind='budget' ORDER BY id DESC LIMIT 1")
    return {"last_cycle_at": last, "running": alive,
            "last_budget_event": _row(paused) if paused else None}


def status(cfg, db) -> dict:
    from .llm import models_for, resolve_provider
    import os
    b = cfg["budget"]
    counts = {r["status"]: r["n"] for r in db.q("SELECT status, COUNT(*) n FROM tasks GROUP BY status")}
    done = counts.get("done", 0)
    outcomes = dict(db.q("SELECT COALESCE(outcome,\x27\x27), COUNT(*) FROM tasks WHERE status=\x27done\x27 GROUP BY 1"))
    verified = outcomes.get("verified", 0)
    rejected = outcomes.get("rejected", 0)
    failed = counts.get("failed", 0)
    evaluated = verified + rejected + failed
    approval_counts = dict(db.q("SELECT status, COUNT(*) FROM approvals GROUP BY status"))
    real_revenue = db.one("SELECT COALESCE(SUM(amount),0) FROM sales WHERE livemode=1 AND currency=\x27EUR\x27 AND substr(created_at,1,7)=?", (now().strftime("%Y-%m"),))[0]
    from .business import receipts
    real_revenue += receipts.month_net_eur(db.conn, now().strftime("%Y-%m"))     # factures réglées hors Stripe
    due = db.one("SELECT COUNT(*) FROM sales WHERE stage=\x27a_livrer\x27 AND livemode=1")[0]
    from .config import test_recipients
    # Score indicatif recalculé à partir des résultats actuels, sans récompenser les envois d'emails.
    accepted = db.one("SELECT COUNT(*) FROM objectives WHERE owner_check='ok'")[0]
    customers = db.one("SELECT COUNT(DISTINCT lower(trim(customer_email))) FROM sales WHERE livemode=1 AND trim(COALESCE(customer_email,''))!=''")[0]
    on_time = db.one("SELECT COUNT(*) FROM sales WHERE livemode=1 AND stage='livree' AND due_at IS NOT NULL AND delivered_at IS NOT NULL AND delivered_at<=due_at")[0]
    satisfied = db.one("SELECT COUNT(*) FROM sales WHERE livemode=1 AND stage='livree' AND satisfied=1")[0]
    xp_breakdown = [
        {"label": "Résultats vérifiés", "count": verified, "points": 10},
        {"label": "Objectifs acceptés", "count": accepted, "points": 30},
        {"label": "Clients payants distincts (email)", "count": customers, "points": 100},
        {"label": "Livraisons réelles dans les délais", "count": on_time, "points": 50},
        {"label": "Commandes réelles avec avis positif", "count": satisfied, "points": 50},
    ]
    xp = sum(x["count"] * x["points"] for x in xp_breakdown)
    level = 1 + xp // 100
    today = now().strftime("%Y-%m-%d")
    done_today = db.one("SELECT COUNT(*) FROM tasks WHERE status='done' AND substr(updated_at,1,10)=?", (today,))[0]
    active_agents = db.one("SELECT COUNT(DISTINCT agent) FROM tasks WHERE status IN ('running','pending')")[0]
    objective = db.one("SELECT * FROM objectives WHERE status='active' ORDER BY id DESC LIMIT 1")
    obj = None
    if objective:
        tot = db.one("SELECT COUNT(*) FROM tasks WHERE objective_id=?", (objective["id"],))[0]
        fin = db.one("SELECT COUNT(*) FROM tasks WHERE objective_id=? AND status='done'", (objective["id"],))[0]
        obj = {**_row(objective), "tasks_total": tot, "tasks_done": fin}
    return {
        "company": cfg["company"]["name"],
        "provider": resolve_provider(cfg), "models": models_for(cfg),
        "web_search": "brave" if os.environ.get("BRAVE_API_KEY") else ("anthropic" if resolve_provider(cfg) == "anthropic" else None),
        "engine": engine_state(cfg, db),
        "budget": {"day": round(db.spent("day"), 4), "day_limit": b["daily_usd"],
                   "month": round(db.spent("month"), 4), "month_limit": b["monthly_usd"],
                   "searches": db.searches_today(), "searches_limit": b["web_searches_per_day"]},
        "tasks": {"pending": counts.get("pending", 0), "running": counts.get("running", 0), "done": done,
                  "failed": counts.get("failed", 0), "blocked": counts.get("blocked", 0), "done_today": done_today},
        "active_agents": active_agents, "agents_total": len(ROLES),
        "approvals_pending": len(db.pending_approvals()),
        "approval_counts": approval_counts,
        "verified_rate": round(100 * verified / evaluated) if evaluated else None,
        "evaluated_tasks": evaluated,
        "verified_tasks": verified,
        "test_mode": test_recipients(cfg) is not None,
        "real_revenue_month": round(real_revenue, 2),
        "orders_to_deliver": due,
        "xp": xp, "level": level, "level_progress": xp % 100, "xp_breakdown": xp_breakdown,
        "objective": obj,
        "achievements": achievements(db, verified),
        "stripe": bool(os.environ.get("STRIPE_SECRET_KEY")),
        "revenue": revenue(db),
        "uncertain_spend": _uncertain_spend_count(db),
        "backup_external_problem": _backup_external_problem(cfg),
    }


def _backup_external_problem(cfg) -> str | None:
    """Copie externe configurée mais non chiffrable (phrase secrète ou module absent) : elle est suspendue."""
    try:
        from .backup import external_problem
        return external_problem(cfg)
    except Exception:
        return None


def _uncertain_spend_count(db) -> int:
    """Dépenses d'IA incertaines ; 0 si la base scellée de la distribution P4 interdit la lecture de la table."""
    import sqlite3
    try:
        return db.one("SELECT COUNT(*) FROM budget_operations WHERE state='uncertain'")[0]
    except sqlite3.DatabaseError:
        return 0


def revenue(db) -> dict:
    from .commerce import revenue as rev
    return rev(db)


def sales(cfg, db) -> list[dict]:
    return [_row(r) for r in db.q("SELECT rowid AS n, * FROM sales ORDER BY created_at DESC LIMIT 100")]


def mission_history(db, kind: str, mid: int) -> dict:
    col = "objective_id" if kind == "objectif" else "order_ref"
    # col est choisi dans une liste fermée, jamais fourni librement par le navigateur.
    where = f"t.{col}=?"
    params = (mid,)
    if kind == "commande":
        where += " OR CASE WHEN json_valid(a.payload) THEN CAST(json_extract(a.payload,'$.order') AS TEXT) END=?"
        params += (str(mid),)
    decisions = [_row(r) for r in db.q("SELECT a.id, a.agent, a.action, a.status, a.created_at, a.decided_at, "
                                      "substr(a.result,1,2000) AS result FROM approvals a LEFT JOIN tasks t ON t.id=a.task_id "
                                      f"WHERE {where} ORDER BY a.id DESC LIMIT 100", params)]
    events = [_row(r) for r in db.q("SELECT e.ts, e.agent, e.kind, substr(e.message,1,1000) AS message, e.task_id "
                                   f"FROM events e JOIN tasks t ON t.id=e.task_id WHERE t.{col}=? ORDER BY e.id DESC LIMIT 100", (mid,))]
    return {"decisions": decisions, "events": events}


def order_detail(cfg, db, order_id: int) -> dict:
    row = db.one("SELECT rowid AS n, * FROM sales WHERE rowid=?", (order_id,))
    if not row:
        raise ApiError(404, "Commande introuvable")
    keys = ("n", "created_at", "amount", "currency", "customer_email", "customer_name", "product", "livemode",
            "stage", "due_at", "delivered_at", "task_id", "feedback", "satisfied", "owner_notes")
    order = {k: row[k] for k in keys}
    email = (row["customer_email"] or "").strip().lower()
    messages = []
    orders = []
    if email:
        # Ne pas mélanger paiements d'essai et paiements réels dans l'historique d'un client.
        orders = [_row(r) for r in db.q("SELECT rowid AS n, created_at, amount, currency, product, stage FROM sales "
                                      "WHERE lower(trim(customer_email))=? AND livemode=? ORDER BY created_at DESC LIMIT 100", (email, row["livemode"]))]
        messages = [_row(r) for r in db.q("SELECT id, subject, received_at, status, task_id, substr(body,1,20000) AS body FROM inbox "
                                        "WHERE lower(trim(from_addr))=? ORDER BY id DESC LIMIT 50", (email,))]
    tasks = [_row(r) for r in db.q("SELECT id, title, agent, status, outcome FROM tasks WHERE order_ref=? ORDER BY id DESC LIMIT 100", (order_id,))]
    mission_available = bool(row["stage"] and (row["stage"] != "historique" or row["owner_check"] == "archived"))
    return {"order": order, "orders": orders, "messages": messages, "tasks": tasks, "mission_available": mission_available}


def inbox(cfg, db) -> list[dict]:
    return [_row(r) for r in db.q("SELECT id, from_addr, from_name, subject, received_at, body, status, reason, task_id "
                                  "FROM inbox ORDER BY id DESC LIMIT 100")]


def studio(cfg, db) -> dict:
    """Vue propriétaire en lecture seule : aucun chemin local ni secret n'est retourné."""
    from .video import channels
    from .tts import provider_of, voice_of
    channel_rows = []
    for cid, ch in channels(cfg).items():
        channel_rows.append({"id": cid, **{k: ch.get(k) for k in
                             ("name", "active", "format", "voice", "privacy", "cadence_per_week")}, "voice_provider": provider_of(ch), "voice": voice_of(ch)})
    videos = [_row(r) for r in db.q(
        "SELECT id, channel, title, format, status, duration, task_id, approval_id, created_at, updated_at, youtube_id "
        "FROM videos ORDER BY id DESC LIMIT 150")]
    medias = [_row(r) for r in db.q(
        "SELECT id, title, description, source, status, width, height, approval_id, created_at "
        "FROM medias ORDER BY id DESC LIMIT 150")]
    return {"channels": channel_rows, "videos": videos, "medias": medias}


def maintenance(cfg, db) -> dict:
    from .backup import list_backups
    backups = [{k: b[k] for k in ("name", "size", "complete")} for b in list_backups(cfg)[:30]]
    return {"engine": engine_state(cfg, db), "backups": backups,
            "last_backup_day": db.kv_get("last_backup_day"),
            "backup_enabled": bool(cfg.get("backup", "enabled", default=True)),
            "stripe_error": bool(db.kv_get("sync_stripe_error")),
            "inbox_error": bool(db.kv_get("sync_inbox_error"))}


def page_preview(cfg, db, approval_id: int) -> bytes:
    a = db.approval(approval_id)
    if not a or a["action"] != "publish_page":
        raise ApiError(404, "Aucune page à prévisualiser")
    return json.loads(a["payload"])["html"].encode("utf-8")


PREVIEW_TYPES = {".html": "text/html; charset=utf-8", ".htm": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
                 ".md": "text/plain; charset=utf-8", ".txt": "text/plain; charset=utf-8", ".svg": "image/svg+xml",
                 ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".gif": "image/gif",
                 ".ico": "image/x-icon", ".woff2": "font/woff2", ".woff": "font/woff", ".pdf": "application/pdf"}


def video_preview(cfg, db, approval_id: int) -> bytes:
    """La vidéo exacte qui partira sur YouTube si tu valides (empreinte vérifiée), pour la regarder avant."""
    import hashlib
    a = db.approval(approval_id)
    if not a or a["action"] != "youtube_upload":
        raise ApiError(404, "Aucune vidéo à regarder")
    p = json.loads(a["payload"])
    f = _preview_file(cfg, p.get("file"), "videos")
    data = f.read_bytes()
    if hashlib.sha256(data).hexdigest() != p.get("sha256"):
        raise ApiError(409, "La vidéo a été modifiée depuis sa proposition : elle ne sera pas publiée.")
    return data


def media_preview(cfg, db, approval_id: int) -> tuple[bytes, str]:
    """L'image exacte soumise à ta validation (empreinte vérifiée)."""
    import hashlib
    a = db.approval(approval_id)
    if not a or a["action"] != "media":
        raise ApiError(404, "Aucune image à regarder")
    p = json.loads(a["payload"])
    f = _preview_file(cfg, p.get("file"), "medias")
    data = f.read_bytes()
    if hashlib.sha256(data).hexdigest() != p.get("sha256"):
        raise ApiError(409, "L'image a été modifiée depuis son dépôt.")
    return data, "image/png" if f.suffix.lower() == ".png" else "image/jpeg"


def deliverable_preview(cfg, db, approval_id: int, sub: str = "") -> tuple[bytes, str]:
    """Aperçu du livrable joint à un email en attente : page HTML, document, ou fichier d'une archive de site."""
    import zipfile
    from pathlib import PurePosixPath
    a = db.approval(approval_id)
    att = json.loads(a["payload"]).get("attachment") if a and a["action"] == "send_email" else None
    if not att:
        raise ApiError(404, "Aucun livrable à prévisualiser")
    payload = json.loads(a["payload"])
    if payload.get("attachment_sha256"):
        from .outgoing import OutgoingError, frozen_path
        try:
            p = frozen_path(cfg, payload)                 # exactement le fichier qui partira si tu valides
        except OutgoingError as e:
            raise ApiError(409, str(e))
    else:
        base = cfg.workspace.resolve()
        p = (base / att).resolve()
        if base not in p.parents or not p.is_file():
            raise ApiError(404, "Livrable introuvable")
    if p.suffix.lower() == ".zip":
        sub = str(PurePosixPath("/" + (sub or "index.html"))).lstrip("/") or "index.html"
        if sub.endswith("/"):
            sub += "index.html"
        ctype = PREVIEW_TYPES.get(PurePosixPath(sub).suffix.lower())
        if not ctype:
            raise ApiError(404, "Type de fichier non prévisualisable")
        with zipfile.ZipFile(p) as z:
            names = [n for n in z.namelist() if not n.endswith("/")]
            top = names[0].split("/")[0] + "/" if names and all(n.startswith(names[0].split("/")[0] + "/") for n in names) else ""
            for cand in (top + sub, top + sub + "/index.html"):
                if cand in names:
                    return z.read(cand), PREVIEW_TYPES.get(PurePosixPath(cand).suffix.lower(), ctype)
        raise ApiError(404, f"{sub} absent de l'archive")
    ctype = PREVIEW_TYPES.get(p.suffix.lower())
    if not ctype:
        raise ApiError(404, "Type de fichier non prévisualisable")
    return p.read_bytes(), ctype


def achievements(db, verified: int) -> list[dict]:
    clients = db.one("SELECT COUNT(DISTINCT lower(trim(customer_email))) FROM sales WHERE livemode=1 AND trim(COALESCE(customer_email,''))!=''")[0]
    delivered = db.one("SELECT COUNT(*) FROM sales WHERE livemode=1 AND stage='livree'")[0]
    positive = db.one("SELECT COUNT(*) FROM sales WHERE livemode=1 AND stage='livree' AND satisfied=1")[0]
    return [
        {"name": "Premier résultat vérifié", "desc": "Un résultat contrôlé par le propriétaire", "value": min(verified, 1), "max": 1},
        {"name": "Premiers clients", "desc": "Clients payants distincts identifiés par email", "value": min(clients, 5), "max": 5},
        {"name": "Livraisons réelles", "desc": "Commandes réelles livrées", "value": min(delivered, 10), "max": 10},
        {"name": "Clients satisfaits", "desc": "Commandes réelles avec retour positif", "value": min(positive, 5), "max": 5},
    ]


def agents(cfg, db) -> list[dict]:
    from .llm import models_for
    m = models_for(cfg)
    month = now().strftime("%Y-%m")
    # Five bounded reads, not nine per role. No cache across requests.
    stats = {row["agent"]: row for row in db.q(
        "SELECT agent, COUNT(CASE WHEN status='pending' THEN 1 END) pending, "
        "COUNT(CASE WHEN status='done' THEN 1 END) done, "
        "COUNT(CASE WHEN status='failed' THEN 1 END) failed, "
        "COUNT(CASE WHEN status='blocked' THEN 1 END) blocked, "
        "COUNT(CASE WHEN status='done' AND outcome='verified' THEN 1 END) verified, "
        "COUNT(CASE WHEN status='done' AND outcome='rejected' THEN 1 END) rejected, "
        "COUNT(CASE WHEN status='done' AND outcome='partial' THEN 1 END) partial "
        "FROM tasks GROUP BY agent")}
    running_by = {row["agent"]: {"id":row["id"],"title":row["title"]} for row in db.q(
        "SELECT t.agent,t.id,t.title FROM tasks t JOIN "
        "(SELECT agent,MIN(id) AS id FROM tasks WHERE status='running' GROUP BY agent) r ON r.id=t.id")}
    last_by = {row["agent"]: {k:row[k] for k in ("id","title","status","updated_at")} for row in db.q(
        "SELECT t.agent,t.id,t.title,t.status,t.updated_at FROM tasks t JOIN "
        "(SELECT MIN(x.id) AS id FROM tasks x JOIN "
        "(SELECT agent,MAX(updated_at) AS latest FROM tasks GROUP BY agent) m "
        "ON x.agent=m.agent AND x.updated_at IS m.latest GROUP BY x.agent) k ON t.id=k.id")}
    # Reuse the closed distribution SQL authorizer without granting new functions.
    # No change to the financial expression or persisted ledger.
    costs = dict(db.q("SELECT agent,COALESCE(SUM(usd),0) FROM costs WHERE month=? GROUP BY agent",(month,)))
    decisions_by = dict(db.q("SELECT agent,COUNT(*) FROM approvals WHERE status IN ('pending','uncertain') GROUP BY agent"))
    out = []
    for r in ROLES.values():
        st = stats.get(r.name)
        pending,done,failed,blocked,verified,rejected,partial = (
            tuple(st[k] for k in ("pending","done","failed","blocked","verified","rejected","partial"))
            if st is not None else (0,0,0,0,0,0,0))
        running,last = running_by.get(r.name),last_by.get(r.name)
        cost,decisions = costs.get(r.name,0),decisions_by.get(r.name,0)
        state = "running" if running else ("waiting" if pending else "idle")
        out.append({"name": r.name, "pole": r.pole, "title": r.title, "color": POLE_COLORS.get(r.name, "#94A3B8"),
                    "division": DIVISION_OF.get(r.name, ""),
                    "mission": r.mission, "granted_tools": r.granted_tools(), "web_search": r.web_search,
                    "model": m["strong"] if r.model == "strong" else m["default"], "state": state,
                    "current": _row(running) if running else None, "pending": pending, "done": done, "failed": failed,
                    "blocked": blocked, "decisions": decisions,
                    "level": 1 + verified // 10,   # niveau agent fondé sur les résultats vérifiés
                    "last": _row(last) if last else None, "cost_month": round(float(cost), 4),
                    # réussite = résultats VÉRIFIÉS par le propriétaire (audit IA-02) ; « terminées » reste affiché à part
                    "verified": verified, "rejected": rejected, "partial": partial,
                    "success_rate": round(100 * verified / (verified + rejected + failed)) if verified + rejected + failed else None,
                    "completion_rate": round(100 * done / (done + failed)) if done + failed else None})
    return out


def tasks(cfg, db, status_: str = "", agent: str = "", limit: int = 50) -> list[dict]:
    sql, params = "SELECT id, title, agent, status, priority, created_by, cost_usd, created_at, updated_at, parent_id, objective_id FROM tasks WHERE 1=1", []
    if status_:
        sql += " AND status=?"; params.append(status_)
    if agent:
        sql += " AND agent=?"; params.append(agent)
    sql += " ORDER BY id DESC LIMIT ?"; params.append(max(1, min(int(limit), 200)))
    return [_row(r) for r in db.q(sql, tuple(params))]


def queue(cfg, db) -> list[dict]:
    return [_row(r) for r in db.q("SELECT id, title, agent, status, priority FROM tasks "
                                  "WHERE status IN ('pending','running') "
                                  "ORDER BY CASE status WHEN 'running' THEN 0 ELSE 1 END, priority, id LIMIT 5")]


def task_detail(cfg, db, task_id: int) -> dict:
    t = db.task(task_id)
    if not t:
        raise ApiError(404, "Tâche introuvable")
    ev = [_row(e) for e in db.q("SELECT ts, agent, kind, message FROM events WHERE task_id=? ORDER BY id", (task_id,))]
    children = [_row(c) for c in db.q("SELECT id, title, agent, status FROM tasks WHERE parent_id=? ORDER BY id", (task_id,))]
    from .runner import selected_text_preview
    return {**_row(t), "events": ev, "children": children,
            "selected_text_preview": selected_text_preview(cfg, db, t)}


# Classification de présentation, pas une gravité certifiée de l'incident.
EVENT_ALERT_KINDS = ("error", "erreur", "alerte", "incertain", "budget", "refus", "derogation")
EVENT_IMPORTANT_KINDS = ("approval", "decision", "file", "juridique", "mission", "objective",
                         "commande", "vente", "payment", "backup", "sauvegarde", "video", "securite")


def event_importance(kind):
    if kind == "tool":
        return "technical"
    if kind in EVENT_ALERT_KINDS:
        return "alert"
    if kind in EVENT_IMPORTANT_KINDS:
        return "important"
    return "routine"


def _event_labels(db, rows):
    from .missions import labels_for_tasks
    labels = labels_for_tasks(db, [r["task_id"] for r in rows])
    fallback = {}
    for r in rows:
        r["importance"] = event_importance(r["kind"])
        r["mission"] = labels.get(r["task_id"])
        if r["mission"]:
            continue
        direct = re.match(r"Mission (?:(objectif|commande) )?#(\d+)\b", r["message"], re.I)
        order = re.search(r"Commande n°(\d+)\b", r["message"], re.I)
        if direct:
            key = ((direct[1] or "objectif").lower(), int(direct[2]))
        elif order:
            key = ("commande", int(order[1]))
        else:
            continue
        if not 0 < key[1] < 2**63:
            continue
        if key not in fallback:
            kind, mid = key
            if kind == "objectif":
                row = db.one("SELECT text FROM objectives WHERE id=?", (mid,))
                title = f"Mission #{mid} · " + (row[0] or "")[:60] if row else None
            else:
                row = db.one("SELECT product FROM sales WHERE rowid=?", (mid,))
                title = f"Commande n°{mid} · " + (row[0] or "commande")[:50] if row else None
            fallback[key] = {"kind": kind, "id": mid, "label": title} if title is not None else None
        r["mission"] = fallback[key]
    return rows


def events(cfg, db, since_id: int = 0, limit: int = 40) -> list[dict]:
    # Contrat historique du flux incrémental conservé.
    rows = [_row(r) for r in db.q("SELECT id, ts, agent, kind, message, task_id FROM events WHERE id>? ORDER BY id DESC LIMIT ?",
                                  (int(since_id), max(1, min(int(limit), 200))))]
    return _event_labels(db, rows)


def journal_catalog(db):
    return {"agents": [r[0] for r in db.q("SELECT DISTINCT agent FROM events ORDER BY agent")],
            "kinds": [r[0] for r in db.q("SELECT DISTINCT kind FROM events ORDER BY kind")]}


def journal_events(db, *, before=0, limit=50, agent="", kind="", mission="", importance=""):
    """Historique propriétaire en lecture seule. Pagination exclusive par identifiant,
    stable malgré les nouveaux événements, sans dépendance au cache du navigateur."""
    if before < 0 or len(agent) > 100 or len(kind) > 100:
        raise ApiError(400, "Filtre de journal invalide")
    if importance not in ("", "nontechnical", "technical", "alert", "important", "routine"):
        raise ApiError(400, "Niveau de journal invalide")
    mission_key = None
    if mission:
        m = re.fullmatch(r"(objectif|commande):([1-9][0-9]{0,18})", mission)
        if not m or int(m[2]) >= 2**63:
            raise ApiError(400, "Mission de journal invalide")
        mission_key = (m[1], int(m[2]))
    limit = max(1, min(int(limit), 100))
    conditions, params = ["1=1"], []
    for field, value in (("agent", agent), ("kind", kind)):
        if value:
            conditions.append(f"e.{field}=?")
            params.append(value)
    if importance == "nontechnical":
        conditions.append("e.kind!='tool'")
    elif importance == "technical":
        conditions.append("e.kind='tool'")
    elif importance in ("alert", "important", "routine"):
        values = (EVENT_ALERT_KINDS if importance == "alert" else EVENT_IMPORTANT_KINDS
                  if importance == "important" else (*EVENT_ALERT_KINDS, *EVENT_IMPORTANT_KINDS, "tool"))
        operator = "NOT IN" if importance == "routine" else "IN"
        conditions.append(f"e.kind {operator} ({','.join('?' for _ in values)})")
        params.extend(values)
    if mission_key:
        mk, mid = mission_key
        # Préfiltre SQL, puis correspondance exacte du libellé (25 ne vaut pas 250).
        if mk == "objectif":
            conditions.append("(EXISTS(SELECT 1 FROM tasks t WHERE t.id=e.task_id AND t.objective_id=?) "
                              "OR e.message LIKE ? OR e.message LIKE ?)")
            params.extend((mid, f"Mission objectif #{mid}%", f"Mission #{mid}%"))
        else:
            conditions.append("(EXISTS(SELECT 1 FROM tasks t WHERE t.id=e.task_id AND t.order_ref=?) "
                              "OR e.message LIKE ? OR e.message LIKE ?)")
            params.extend((mid, f"Mission commande #{mid}%", f"%Commande n°{mid}%"))
    result, cursor = [], before
    while len(result) <= limit:
        where = " AND ".join(conditions) + (" AND e.id<?" if cursor else "")
        rows = [_row(r) for r in db.q(
            f"SELECT e.id,e.ts,e.agent,e.kind,e.message,e.task_id FROM events e WHERE {where} ORDER BY e.id DESC LIMIT 200",
            (*params, cursor) if cursor else tuple(params))]
        if not rows:
            break
        for row in _event_labels(db, rows):
            label = row["mission"]
            if not mission_key or (label and (label["kind"], label["id"]) == mission_key):
                result.append(row)
                if len(result) > limit:
                    break
        cursor = rows[-1]["id"]
        if len(rows) < 200:
            break
    page = result[:limit]
    return {"items": page, "next_before": page[-1]["id"] if len(result) > limit else None}


def approvals(cfg, db) -> list[dict]:
    out = []
    for a in db.q("SELECT * FROM approvals WHERE status='uncertain' ORDER BY id"):  # issue inconnue : le propriétaire vérifie
        d = _row(a)
        d.pop("owner_authorization", None)
        d["payload"] = {k: v for k, v in json.loads(a["payload"]).items() if k != "html"}
        d["uncertain"] = True
        out.append(d)
    for a in db.q("SELECT * FROM approvals WHERE status='review' ORDER BY id"):     # en relecture : visibles, pas encore à décider
        d = _row(a)
        d.pop("owner_authorization", None)
        d["payload"] = {k: v for k, v in json.loads(a["payload"]).items() if k != "html"}
        d["in_review"] = True
        out.append(d)
    from .legal import ready_for_owner
    for a in db.pending_approvals():
        d = _row(a)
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


def costs(cfg, db) -> dict:
    days = [_row(r) for r in db.q("SELECT day, ROUND(SUM(usd),4) usd, SUM(web_searches) searches FROM costs GROUP BY day ORDER BY day DESC LIMIT 14")]
    month = now().strftime("%Y-%m")
    by_agent = [_row(r) for r in db.q("SELECT agent, ROUND(SUM(usd),4) usd, SUM(input_tokens) input_tokens, SUM(output_tokens) output_tokens "
                                         "FROM costs WHERE month=? GROUP BY agent ORDER BY usd DESC", (month,))]
    # par mission : coût d'API, et pour une commande le chiffre d'affaires et la marge (en euros)
    from .missions import missions
    rate = float(cfg["prices"].get("usd_to_eur", 0.92))
    sales = {r["n"]: r for r in db.q("SELECT rowid AS n, amount, currency, livemode FROM sales")}
    by_mission = []
    for m in missions(db):
        if not m["cost_usd"] and m["kind"] == "objectif" and not m["total"]:
            continue
        row = {"kind": m["kind"], "id": m["id"], "title": m["title"], "state": m["state"], "tasks": m["total"],
               "cost_usd": m["cost_usd"], "cost_eur": round(m["cost_usd"] * rate, 4), "test": m.get("test", False)}
        s = sales.get(m["id"]) if m["kind"] == "commande" else None
        if s and s["currency"] == "EUR":
            revenue_key = "revenue_eur" if s["livemode"] else "simulated_revenue_eur"
            margin_key = "margin_eur" if s["livemode"] else "simulated_margin_eur"
            row[revenue_key] = s["amount"]
            oc = cfg.get("offers", default={}) or {}       # même calcul que le bilan par offre : Stripe, cotisations, API
            fees = s["amount"] * float(oc.get("stripe_pct", 0.028)) + float(oc.get("stripe_fixed_eur", 0.25))
            row[margin_key] = round(s["amount"] - fees - s["amount"] * float(oc.get("social_rate", 0.256)) - row["cost_eur"], 2)
        by_mission.append(row)
    by_mission.sort(key=lambda r: -r["cost_usd"])
    outside = db.one("SELECT COALESCE(SUM(c.usd),0) FROM costs c LEFT JOIN tasks t ON t.id=c.task_id "
                     "WHERE c.month=? AND (t.id IS NULL OR (t.objective_id IS NULL AND t.order_ref IS NULL))", (month,))[0]
    return {"days": list(reversed(days)), "by_agent": by_agent, "by_mission": by_mission, "usd_to_eur": rate,
            "outside_missions_month_usd": round(outside, 4)}


def activities(cfg, db) -> list[dict]:
    from .activities import report
    return report(db)


def objectives(cfg, db) -> list[dict]:
    # P3: one read snapshot instead of two scans per objective. A LEFT JOIN
    # retains objectives without tasks and every historical status.
    return [_row(row) for row in db.q(
        "SELECT o.*, COALESCE(t.n,0) AS tasks_total, COALESCE(t.done,0) AS tasks_done "
        "FROM objectives o LEFT JOIN ("
        "SELECT objective_id, COUNT(*) n, COUNT(CASE WHEN status='done' THEN 1 END) done "
        "FROM tasks WHERE objective_id IS NOT NULL GROUP BY objective_id"
        ") t ON t.objective_id=o.id ORDER BY o.id DESC")]


def _workspace_path(cfg, rel: str) -> Path:
    base = cfg.workspace.resolve()
    p = (base / (rel or ".").strip().lstrip("/\\")).resolve()
    if base != p and base not in p.parents:
        raise ApiError(400, "Chemin hors de l'espace de travail")
    return p


def files(cfg, db, limit: int = 300) -> list[dict]:
    """Les 300 fichiers les plus récents de l'espace de travail. Un seul stat par fichier (os.scandir, gratuit
    sous Windows) et sélection par tas plutôt qu'un tri complet (audit, constat 9 : centaines de vidéos)."""
    import heapq
    base = cfg.workspace.resolve()
    found = []
    stack = [str(base)]
    while stack:
        try:
            with os.scandir(stack.pop()) as it:
                for entry in it:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(entry.path)
                        elif entry.is_file():
                            st = entry.stat()
                            found.append((st.st_mtime, entry.path, st.st_size))
                    except OSError:
                        continue
        except OSError:
            continue
    out = []
    for mtime, path, size in heapq.nlargest(limit, found):
        out.append({"path": os.path.relpath(path, base).replace("\\", "/"), "size": size,
                    "modified": datetime.fromtimestamp(mtime, timezone.utc).isoformat(timespec="seconds")})
    return out


def file_download(cfg, rel: str) -> tuple[bytes, str]:
    p = _workspace_path(cfg, rel)
    if not p.is_file():
        raise ApiError(404, "Fichier introuvable")
    limit = 50 * 1024 * 1024
    if p.stat().st_size > limit:
        raise ApiError(413, "Fichier trop volumineux (50 Mo maximum)")
    with p.open("rb") as f:
        data = f.read(limit + 1)
    if len(data) > limit:
        raise ApiError(413, "Fichier trop volumineux")
    return data, p.name


def file_content(cfg, db, rel: str) -> dict:
    p = _workspace_path(cfg, rel)
    if not p.is_file():
        raise ApiError(404, "Fichier introuvable")
    with p.open("r", encoding="utf-8", errors="replace") as f:
        content = f.read(300_001)
    return {"path": rel, "content": content[:300_000], "truncated": len(content) > 300_000}


def insights(cfg, db, days: int = 7) -> dict:
    """Séries réelles pour le panneau Performance + pipeline commercial + prochaines échéances."""
    days = 30 if int(days) >= 30 else 7
    today = now().date()
    labels, done, cost, rate, verified_rate, evaluated, partial, failed, verified = [], [], [], [], [], [], [], [], []
    start = (today - timedelta(days=days - 1)).isoformat()
    # P3: keep the original UTC date-prefix and outcome definitions, but
    # aggregate all five task counters in a single read. Costs still use
    # the existing per-day query (no change to financial aggregation).
    series = {row[0]: tuple(row)[1:] for row in db.q(
        "SELECT substr(updated_at,1,10) AS day, "
        "COUNT(CASE WHEN status='done' THEN 1 END), "
        "COUNT(CASE WHEN status='failed' THEN 1 END), "
        "COUNT(CASE WHEN status='done' AND outcome IN ('partial','rejected') THEN 1 END), "
        "COUNT(CASE WHEN status='done' AND outcome='verified' THEN 1 END), "
        "COUNT(CASE WHEN status='done' AND outcome='rejected' THEN 1 END) "
        "FROM tasks WHERE status IN ('done','failed') AND substr(updated_at,1,10) BETWEEN ? AND ? "
        "GROUP BY substr(updated_at,1,10)", (start, today.isoformat()))}
    for i in range(days - 1, -1, -1):
        d = (today - timedelta(days=i)).isoformat()
        n_done, n_fail, n_part, n_verified, n_rejected = series.get(d, (0,0,0,0,0))
        usd = db.one("SELECT COALESCE(SUM(usd),0) FROM costs WHERE day=?", (d,))[0]
        labels.append(d); done.append(n_done); cost.append(round(float(usd), 4))
        # tâches abouties : ni échec, ni résultat partiel, ni travail renvoyé par le propriétaire (audit IA-02)
        rate.append(round(100 * (n_done - n_part) / (n_done + n_fail)) if n_done + n_fail else None)
        total = n_verified + n_rejected + n_fail
        verified_rate.append(round(100 * n_verified / total) if total else None)
        evaluated.append(total); partial.append(n_part); failed.append(n_fail); verified.append(n_verified)
    count = lambda sql: db.one(sql)[0]
    pipeline = [
        {"stage": "Pistes en mémoire", "value": count("SELECT COUNT(*) FROM memory")},
        {"stage": "Emails préparés", "value": count("SELECT COUNT(*) FROM approvals WHERE action='send_email'")},
        {"stage": "Emails envoyés", "value": count("SELECT COUNT(*) FROM approvals WHERE action='send_email' AND status='executed'")},
        {"stage": "Emails reçus", "value": count("SELECT COUNT(*) FROM inbox WHERE status!='ignored'"), "open": "inbox"},
        {"stage": "Pages publiées", "value": count("SELECT COUNT(DISTINCT json_extract(payload,'$.path')) FROM approvals WHERE action='publish_page' AND status='executed'")},
        {"stage": "Liens de paiement créés", "value": count("SELECT COUNT(*) FROM approvals WHERE action='stripe_payment_link' AND status='executed'")},
        {"stage": "Ventes", "value": count("SELECT COUNT(*) FROM sales"), "open": "sales"},
    ]
    # Cohorte de prospects contactés durant la période, réponse puis achat réel observés depuis le contact.
    start = (today - timedelta(days=days - 1)).isoformat()
    cohort = db.one("SELECT COUNT(*), COALESCE(SUM(CASE WHEN p.replied_at IS NOT NULL AND p.replied_at>=p.first_contact_at THEN 1 ELSE 0 END),0), "
                    "COALESCE(SUM(CASE WHEN EXISTS (SELECT 1 FROM sales s WHERE s.livemode=1 AND lower(trim(s.customer_email))=lower(trim(p.email)) AND s.created_at>=p.first_contact_at) THEN 1 ELSE 0 END),0) "
                    "FROM prospects p WHERE substr(p.first_contact_at,1,10)>=? AND substr(p.first_contact_at,1,10)<=?", (start, today.isoformat()))
    commercial = {"start": start, "end": today.isoformat(), "contacted": cohort[0], "answered": cohort[1], "paid": cohort[2]}
    schedule = []
    every = timedelta(minutes=int(cfg["runtime"]["ceo_review_minutes"]))
    for o in db.active_objectives():
        nxt = (datetime.fromisoformat(o["last_review_at"]) + every) if o["last_review_at"] else now()
        schedule.append({"at": nxt.isoformat(timespec="seconds"), "title": f"Revue de l'objectif #{o['id']}", "who": "pdg"})
    last = db.kv_get("last_cycle_at")
    if last:
        schedule.append({"at": (datetime.fromisoformat(last) + timedelta(seconds=int(cfg["runtime"]["cycle_seconds"]))).isoformat(timespec="seconds"),
                         "title": "Prochain cycle du moteur", "who": "systeme"})
    midnight = datetime.combine(today + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc)
    schedule.append({"at": midnight.isoformat(timespec="seconds"), "title": "Remise à zéro du budget du jour", "who": "finance"})
    schedule.sort(key=lambda s: s["at"])
    return {"days": labels, "done": done, "cost": cost, "success_rate": rate, "verified_rate": verified_rate, "evaluated": evaluated,
            "partial": partial, "failed": failed, "verified": verified, "commercial": commercial, "pipeline": pipeline, "schedule": schedule[:5]}


MAP_POLES = {"hq", "data", "marketing", "sales", "support", "research", "atelier", "dev", "legal", "finance", "security", "video", "ecommerce", "rh", "infra", "auto"}  # un bâtiment par agent


def map_settings(cfg, db) -> dict:
    try:
        variants = json.loads(db.kv_get("map_variants") or "{}")
    except json.JSONDecodeError:
        variants = {}
    return {"variants": variants, "view": db.kv_get("map_view") or "ville"}


def set_map(cfg, db, body: dict) -> dict:
    cur = map_settings(cfg, db)
    if "view" in body:
        if body["view"] not in ("ville", "bureaux"):
            raise ApiError(400, "view doit valoir ville ou bureaux")
        db.kv_set("map_view", body["view"])
    if "pole" in body:
        pole, var = body.get("pole"), body.get("variant")
        if pole not in MAP_POLES or var not in tuple("ABCDEFGHI"):
            raise ApiError(400, "pôle ou variante invalide")
        cur["variants"][pole] = var
        db.kv_set("map_variants", json.dumps(cur["variants"]))
    return {"ok": True, **map_settings(cfg, db)}


def integrations(cfg, db=None) -> list[dict]:
    import os
    from .commerce import imap_settings, site_settings
    from .llm import resolve_provider
    db_err = lambda name: (db.kv_get(f"sync_{name}_error") if db is not None else "") or ""
    p = resolve_provider(cfg)
    from . import tts, video
    from .approvals import missing_setup
    channels = list(video.channels(cfg).values())
    eleven = [ch for ch in channels if tts.provider_of(ch) == "elevenlabs"]
    missing_voices = sum(not tts.voice_of(ch) for ch in eleven)
    return [
        {"name": "Fournisseur d'IA", "ok": bool(os.environ.get("OPENAI_API_KEY") or os.environ.get("ANTHROPIC_API_KEY")), "detail": p},
        {"name": "ElevenLabs", "id": "elevenlabs", "ok": bool(os.environ.get("ELEVENLABS_API_KEY", "").strip()),
         "detail": "Synthèse vocale — fournisseur par défaut", "default": True, "channels": len(eleven), "missing_voices": missing_voices},
        {"name": "OpenAI (voix)", "id": "openai-tts", "ok": bool(os.environ.get("OPENAI_API_KEY", "").strip()),
         "detail": "Alternative vocale sur choix explicite", "channels": sum(tts.provider_of(ch) == "openai" for ch in channels)},
        {"name": "YouTube", "id": "youtube", "ok": not missing_setup("youtube_upload"), "detail": "Publication vidéo après validation"},
        {"name": "Brave Search", "ok": bool(os.environ.get("BRAVE_API_KEY")), "detail": "recherche web"},
        {"name": "Stripe", "ok": bool(os.environ.get("STRIPE_SECRET_KEY")),
         "detail": db_err("stripe") or ("ventes lues toutes les 10 min" if os.environ.get("STRIPE_SECRET_KEY") else "paiements")},
        {"name": "Email (SMTP)", "ok": bool(os.environ.get("SMTP_HOST") and os.environ.get("SMTP_USER")), "detail": "envoi après validation"},
        {"name": "Boîte mail (lecture)", "ok": bool(imap_settings()[1] and imap_settings()[2]),
         "detail": (db_err("inbox") or f"{imap_settings()[1]} — réponses confiées aux agents") if imap_settings()[1] else "IMAP_* ou Gmail dans SMTP_*"},
        {"name": "Site (GitHub Pages)", "ok": bool(site_settings()[0] and site_settings()[1]),
         "detail": site_settings()[3] or "GITHUB_PAGES_REPO et GITHUB_TOKEN"},
        {"name": "Notifications Windows", "ok": sys.platform == "win32" and bool(cfg.get("notifications", "windows", default=True)),
         "detail": "validations, budget, erreurs" if sys.platform == "win32" else "disponibles seulement sous Windows"},
        {"name": "Sauvegarde quotidienne", "ok": bool(cfg.get("backup", "enabled", default=True)),
         "detail": f"data/sauvegardes, {cfg.get('backup', 'keep', default=14)} dernières gardées"},
    ]


# ====================================================================== actions
def decide_approval(cfg, db, approval_id: int, body: dict) -> dict:
    from .approvals import decide
    decision = body.get("decision")
    if decision not in ("approve", "reject"):
        raise ApiError(400, "decision doit valoir 'approve' ou 'reject'")
    if not db.approval(approval_id):
        raise ApiError(404, "Demande introuvable")
    from .approvals import NotReady
    try:
        edits = body.get("edits") if isinstance(body.get("edits"), dict) else None
        msg = decide(cfg, db, approval_id, decision == "approve", str(body.get("note") or "")[:1000], edits,
                     override_legal=body.get("override_legal") is True)
    except NotReady as e:
        raise ApiError(409, str(e))
    except ValueError as e:
        raise ApiError(400, str(e))
    current = db.approval(approval_id)
    return {"ok": True, "message": msg, "status": current["status"] if current else "unknown"}


def resolve_approval(cfg, db, approval_id: int, body: dict) -> dict:
    """Opération à l'issue incertaine : le propriétaire indique si elle a eu lieu (ex. email présent dans Gmail)."""
    from .approvals import resolve_uncertain, NotReady
    if type(body.get("done")) is not bool:
        raise ApiError(400, "done doit valoir true ou false")
    a = db.approval(approval_id)
    if not a or a["status"] != "uncertain":
        raise ApiError(409, "Cette demande n'est pas dans l'état incertain")
    try:
        msg = resolve_uncertain(cfg, db, approval_id, body["done"])
    except NotReady as e:
        raise ApiError(409, str(e))
    except ValueError as e:
        raise ApiError(400, str(e))
    current = db.approval(approval_id)
    return {"ok": True, "message": msg, "status": current["status"] if current else "unknown"}


def add_objective(cfg, db, body: dict) -> dict:
    text = str(body.get("text") or "").strip()
    if len(text) < 5:
        raise ApiError(400, "Objectif trop court")
    if len(text) > 1000:
        raise ApiError(400, "Objectif trop long (1 000 caractères maximum)")
    from .activities import exists
    act = body.get("activity") or None
    if act and not exists(db, act):
        raise ApiError(400, "Activité inconnue")
    oid = db.add_objective(text[:1000], act)
    db.log("proprietaire", "objective", f"Nouvel objectif #{oid}")
    return {"ok": True, "id": oid}


def set_objective(cfg, db, oid: int, body: dict) -> dict:
    st = body.get("status")
    if st not in ("active", "paused", "done"):
        raise ApiError(400, "status doit valoir active, paused ou done")
    # Une vérification hors transaction serait contournable par une délégation
    # concurrente entre le contrôle et le changement de statut.
    if db.conn.in_transaction:
        raise ApiError(409, "Transaction d'objectif déjà ouverte")
    with db.conn:
        db.conn.execute("BEGIN IMMEDIATE")
        row = db.one("SELECT id,status FROM objectives WHERE id=?", (oid,))
        if not row:
            raise ApiError(404, "Objectif introuvable")
        db.conn.execute("UPDATE objectives SET status=? WHERE id=?", (st, oid))
        if st != "active":
            db.conn.execute("UPDATE tasks SET status='blocked', result='Objectif mis en pause par le propriétaire' WHERE objective_id=? AND status='pending'", (oid,))
    db.log("proprietaire", "objective", f"Objectif #{oid} → {st}")
    return {"ok": True}


def retry_task(cfg, db, task_id: int) -> dict:
    from .task_retry import retry_legacy, RetryRefused
    if cfg.get("runtime", "selected_text_enabled", default=False) is True:
        raise ApiError(403, "Relance historique interdite en mode individuel")
    try:
        n = retry_legacy(cfg, db, task_id)
    except RetryRefused as exc:
        raise ApiError(409, str(exc)) from None
    if not n:
        raise ApiError(400, "Seules les tâches en échec ou bloquées peuvent être relancées")
    db.log("proprietaire", "task", f"Tâche #{task_id} relancée")
    return {"ok": True}


# ====================================================================== serveur HTTP
class _DeadlineInput(io.RawIOBase):
    """Échéance monotone sous le tampon HTTP, appliquée uniquement aux lectures."""

    def __init__(self, raw, connection):
        super().__init__()
        self.raw = raw
        self.connection = connection
        self.deadline = None
        self.timed_out = False

    def readable(self):
        return True

    def readinto(self, buffer):
        if self.timed_out:
            raise TimeoutError("Délai de réception HTTP dépassé")
        previous = self.connection.gettimeout()
        if self.deadline is None:
            return self.raw.readinto(buffer)
        left = self.deadline - time.monotonic()
        if left <= 0:
            self.timed_out = True
            raise TimeoutError("Délai de réception HTTP dépassé")
        # Respecter les délais natifs plus courts (P4, rejet Automation, Studio).
        self.connection.settimeout(left if previous is None else min(left, previous))
        try:
            count = self.raw.readinto(buffer)
            if time.monotonic() >= self.deadline:
                raise TimeoutError("Délai de réception HTTP dépassé")
            return count
        except TimeoutError:
            self.timed_out = True
            raise
        finally:
            # Aucun délai de réception ne fuit vers le traitement ou wfile.
            self.connection.settimeout(previous)

    def close(self):
        try:
            self.raw.close()
        finally:
            super().close()



# ============================================================================ Routes GET propriétaire
# Table déclarative (plan d'audit, étape 3) : motif, gestionnaire (cfg, db, q, *arguments) et forme de la
# réponse : "json" (corps JSON, statut 200), "preview" ((octets, type) servis par _preview, isolés) ou
# "download" ((octets, nom) en pièce jointe). Un gestionnaire lève ApiError pour tout autre statut.
# <id> : entier ; <nom> : un segment ; <reste> (dernier) : les segments restants, éventuellement aucun.
def _match_route(pattern, parts):
    """Arguments extraits d'un chemin découpé (<id> entier, <nom> texte), ou None."""
    if len(parts) != len(pattern):
        return None
    args = []
    for want, got in zip(pattern, parts):
        if want == "<id>":
            if not got.isdigit():
                return None
            args.append(int(got))
        elif want == "<nom>":
            args.append(got)
        elif want != got:
            return None
    return args


class GetRoute:
    __slots__ = ("pattern", "handler", "kind")

    def __init__(self, pattern: str, handler, kind: str = "json"):
        if kind not in ("json", "preview", "download"):
            raise ValueError(kind)
        self.pattern = tuple(pattern.split("/"))
        self.handler = handler
        self.kind = kind

    def match(self, parts):
        if self.pattern[-1] == "<reste>":
            fixed = len(self.pattern) - 1
            args = _match_route(self.pattern[:fixed], parts[:fixed]) if len(parts) >= fixed else None
            return None if args is None else [*args, "/".join(parts[fixed:])]
        return _match_route(self.pattern, parts)


def _get_module_finance_list(cfg, db, q):
    from .module_authorization import receipt
    return [receipt(cfg, db, row[0]) for row in db.q(
        "SELECT id FROM approvals WHERE action='module_finance_simulation' ORDER BY id DESC LIMIT 100")]


def _get_module_finance(cfg, db, q, request_id):
    from .module_authorization import receipt
    try:
        return receipt(cfg, db, request_id)
    except ValueError:
        raise ApiError(409, "Reçu financier indisponible")


def _get_settings_company(cfg, db, q):
    from .business.legal_profile import view as legal_view
    return legal_view(cfg)


def _get_business_crm(cfg, db, q):
    # CRM sur la vraie base (05/12/2026) ; en démonstration isolée, route servie avant la table.
    from .business.owner_crm import board as crm_board
    return crm_board(db, q("q") or "")


def _get_report(cfg, db, q):
    from .reports import monthly
    m = q("month", "") or None
    if m and not re.fullmatch(r"\d{4}-\d{2}", m):
        raise ApiError(400, "Mois au format AAAA-MM")
    return monthly(cfg, db, m)


def _get_costs_uncertain(cfg, db, q):
    from .module_finance import uncertain_spend
    return uncertain_spend(cfg, db)


def _get_finances_receipts(cfg, db, q):
    from .business import receipts
    year = _query_int(q("year"), now().year)
    if not 2000 <= year <= 2100:
        raise ApiError(400, "Année invalide")
    out = receipts.summary(cfg, db.conn, year)
    if q("format") == "csv":
        data = receipts.csv_text(out["entries"]).encode("utf-8")
        return {"filename": f"livre-des-recettes-{year}.csv", "data": base64.b64encode(data).decode("ascii")}
    return out


def _video_settings_errors(fn):
    def wrapped(cfg, db, q, *args):
        from . import video_settings as vs
        try:
            return fn(cfg, db, q, *args)
        except vs.SettingsError as e:
            raise ApiError(400, str(e))
    return wrapped


@_video_settings_errors
def _get_video_settings(cfg, db, q):
    from . import video_settings as vs
    return vs.status(cfg, db)


@_video_settings_errors
def _get_video_voices(cfg, db, q):
    from . import video_settings as vs
    return vs.voices(q("provider", "openai"))


@_video_settings_errors
def _get_video_sample(cfg, db, q, name):
    from . import video_settings as vs
    return vs.sample_file(cfg, name).read_bytes(), "audio/mpeg"


def _get_agent_rules(cfg, db, q):
    return [dict(r) for r in db.q("SELECT id, agent, rule, reason, created_at FROM agent_rules WHERE active=1 ORDER BY agent, id")]


def _get_prospects(cfg, db, q):
    from . import prospects
    return {"prospects": prospects.listing(db, limit=500), "counts": prospects.counts(db)}


def _get_missions(cfg, db, q):
    from .missions import missions
    return missions(db)


def _get_mission(cfg, db, q, kind, ref):
    from .missions import detail
    if kind not in ("objectif", "commande") or not ref.isdigit():
        raise ApiError(404, "Route inconnue")
    try:
        m = detail(db, kind, int(ref))
        return {**m, **mission_history(db, kind, int(ref))}
    except KeyError as e:
        raise ApiError(404, str(e))


def _get_events(cfg, db, q):
    if q("journal") == "1":
        if q("catalog") == "1":
            return journal_catalog(db)
        return journal_events(db, before=_query_int(q("before"), 0), limit=_query_int(q("limit"), 50),
                              agent=q("agent"), kind=q("kind"), mission=q("mission"), importance=q("importance"))
    return events(cfg, db, _query_int(q("since"), 0), _query_int(q("limit"), 40))


GET_ROUTES = (
    GetRoute("status", lambda cfg, db, q: status(cfg, db)),
    GetRoute("agents", lambda cfg, db, q: agents(cfg, db)),
    GetRoute("approvals", lambda cfg, db, q: approvals(cfg, db)),
    GetRoute("approvals/<id>/livrable/<reste>", lambda cfg, db, q, aid, sub: deliverable_preview(cfg, db, aid, sub), "preview"),
    GetRoute("approvals/<id>/media", lambda cfg, db, q, aid: media_preview(cfg, db, aid), "preview"),
    GetRoute("approvals/<id>/video", lambda cfg, db, q, aid: (video_preview(cfg, db, aid), "video/mp4"), "preview"),
    GetRoute("approvals/<id>/preview", lambda cfg, db, q, aid: (page_preview(cfg, db, aid),), "preview"),
    GetRoute("costs", lambda cfg, db, q: costs(cfg, db)),
    GetRoute("costs/uncertain", _get_costs_uncertain),
    GetRoute("finances/receipts", _get_finances_receipts),
    GetRoute("report", _get_report),
    GetRoute("objectives", lambda cfg, db, q: objectives(cfg, db)),
    GetRoute("files", lambda cfg, db, q: files(cfg, db)),
    GetRoute("file", lambda cfg, db, q: file_content(cfg, db, q("path"))),
    GetRoute("download", lambda cfg, db, q: file_download(cfg, q("path")), "download"),
    GetRoute("map", lambda cfg, db, q: map_settings(cfg, db)),
    GetRoute("integrations", lambda cfg, db, q: integrations(cfg, db)),
    GetRoute("sales", lambda cfg, db, q: sales(cfg, db)),
    GetRoute("sales/<id>", lambda cfg, db, q, oid: order_detail(cfg, db, oid)),
    GetRoute("inbox", lambda cfg, db, q: inbox(cfg, db)),
    GetRoute("activities", lambda cfg, db, q: activities(cfg, db)),
    GetRoute("studio", lambda cfg, db, q: studio(cfg, db)),
    GetRoute("maintenance", lambda cfg, db, q: maintenance(cfg, db)),
    GetRoute("queue", lambda cfg, db, q: queue(cfg, db)),
    GetRoute("tasks", lambda cfg, db, q: tasks(cfg, db, q("status"), q("agent"), _query_int(q("limit"), 50))),
    GetRoute("tasks/<id>", lambda cfg, db, q, tid: task_detail(cfg, db, tid)),
    GetRoute("chat", lambda cfg, db, q: _chat_history(db, _query_int(q("thread"), 0))),
    GetRoute("chat/threads", lambda cfg, db, q: _chat_threads(db)),
    GetRoute("missions", _get_missions),
    GetRoute("missions/<nom>/<nom>", _get_mission),
    GetRoute("library", lambda cfg, db, q: library(db, q("q"), _query_int(q("id"), 0))),
    GetRoute("insights", lambda cfg, db, q: insights(cfg, db, _query_int(q("days"), 7))),
    GetRoute("events", _get_events),
    GetRoute("agent-rules", _get_agent_rules),
    GetRoute("prospects", _get_prospects),
    GetRoute("settings/company", _get_settings_company),
    GetRoute("business/crm", _get_business_crm),
    GetRoute("module-finance", _get_module_finance_list),
    GetRoute("module-finance/<id>", _get_module_finance),
    GetRoute("video/settings", _get_video_settings),
    GetRoute("video/voices", _get_video_voices),
    GetRoute("video/sample/<nom>", _get_video_sample, "preview"),
)


# ============================================================================ Routes POST propriétaire
# Table déclarative (plan d'audit, étape 3) : chaque route exige par défaut l'en-tête Origin exact, en plus
# des contrôles communs (session, X-AI-Studio, Origin éventuelle identique, Sec-Fetch-Site). Les routes
# historiques sans Origin exacte sont nommées une à une (exact_origin=False) ; une nouvelle route ne peut
# donc pas oublier ce contrôle. Un gestionnaire renvoie le corps JSON de la réponse 200 ou lève ApiError.
class PostRoute:
    __slots__ = ("pattern", "handler", "exact_origin", "flag")

    def __init__(self, pattern: str, handler, *, exact_origin: bool = True, flag: str | None = None):
        self.pattern = tuple(pattern.split("/"))
        self.handler = handler
        self.exact_origin = exact_origin
        self.flag = flag                    # option runtime.<flag> requise (route absente sinon : 404)

    def match(self, parts):
        """Arguments extraits (<id> entier, <nom> texte) ou None."""
        return _match_route(self.pattern, parts)

    def enabled(self, cfg) -> bool:
        return self.flag is None or cfg.get("runtime", self.flag, default=False) is True


def _post_settings_company(cfg, db, body, **_):
    # Profil légal (company.legal de config.json, fichier local) depuis Paramètres.
    from .business.legal_profile import save as legal_save
    try:
        return legal_save(cfg, body)
    except ValueError as exc:
        raise ApiError(400, str(exc)[:200]) from None


def _post_costs_reconcile(cfg, db, body, **_):
    # Dépense d'IA incertaine : le propriétaire déclare le montant vérifié sur la facture du fournisseur.
    from .module_finance import reconcile_from_dashboard
    try:
        return reconcile_from_dashboard(cfg, db, body)
    except ValueError as exc:
        raise ApiError(400, str(exc)[:200]) from None


def _post_business_commercial(cfg, db, body, **_):
    # Catalogue, devis et factures réels ; en démonstration isolée, route servie plus haut par la démo.
    from .business.owner_commercial import action
    from .business.crm import Conflict
    try:
        return action(cfg, db, body)
    except Conflict as exc:
        raise ApiError(409, str(exc)[:200] or "Conflit : recharger") from None
    except (ValueError, TypeError) as exc:
        raise ApiError(400, str(exc)[:200] or "Paramètres refusés") from None


def _post_business_pipeline(cfg, db, body, **_):
    # Pipeline réel (lot 4) ; en démonstration isolée, route servie plus haut par la démo.
    from .business.owner_pipeline import action
    from .business.crm import Conflict
    try:
        return action(db, body)
    except Conflict as exc:
        raise ApiError(409, str(exc)[:200] or "Conflit : recharger le pipeline") from None
    except (ValueError, TypeError) as exc:
        raise ApiError(400, str(exc)[:200] or "Paramètres du pipeline refusés") from None


SUPPORT_FIELDS = {"support_board": ({"action"}, {"state"}), "support_decide": ({"action", "id", "revision", "decision"}, {"reason"})}


def _post_business_support(cfg, db, body, **_):
    # Support réel (lot 5) : tickets depuis la boîte mail ; en démonstration isolée, route servie par la démo.
    from . import support_tickets as st
    name = body.get("action") if isinstance(body, dict) else None
    if name not in SUPPORT_FIELDS:
        raise ApiError(400, "Action support inconnue")
    required, optional = SUPPORT_FIELDS[name]
    if not required <= set(body) or set(body) - required - optional:
        raise ApiError(400, "Paramètres support invalides")
    try:
        if name == "support_board":
            return st.board(db, body.get("state", "open"))
        return st.decide(db, body["id"], body["revision"], body["decision"], body.get("reason", ""))
    except st.Conflict as exc:
        raise ApiError(409, str(exc)[:200]) from None
    except ValueError as exc:
        raise ApiError(400, str(exc)[:200]) from None


MARKETING_FIELDS = {
    "marketing_board": {"action"},
    "campaign_create": {"action", "name", "tag", "brief"},
    "campaign_update": {"action", "id", "revision", "name", "tag", "brief", "subject", "body"},
    "campaign_ask_agent": {"action", "id", "revision"},
    "campaign_prepare": {"action", "id", "revision", "confirm"},
    "campaign_send": {"action", "id", "confirm"},
    "campaign_cancel": {"action", "id", "revision", "confirm"},
}


def _post_business_marketing(cfg, db, body, **_):
    # Marketing réel (lot 6) : campagnes email vers le CRM ; en démonstration isolée, route servie par la démo.
    from . import marketing_campaigns as mc
    name = body.get("action") if isinstance(body, dict) else None
    if name not in MARKETING_FIELDS or set(body) != MARKETING_FIELDS[name]:
        raise ApiError(400, "Action ou paramètres marketing invalides")
    try:
        if name == "marketing_board":
            return mc.board(db)
        if name == "campaign_create":
            return mc.create(db, body["name"], body["tag"], body["brief"])
        if name == "campaign_update":
            return mc.update(db, body["id"], body["revision"], body["name"], body["tag"], body["brief"], body["subject"], body["body"])
        if name == "campaign_ask_agent":
            return mc.ask_agent(db, body["id"], body["revision"])
        if name == "campaign_prepare":
            return mc.prepare(cfg, db, body["id"], body["revision"], body["confirm"])
        if name == "campaign_send":
            return mc.send_batch(cfg, db, body["id"], body["confirm"])
        return mc.cancel(cfg, db, body["id"], body["revision"], body["confirm"])
    except mc.Conflict as exc:
        raise ApiError(409, str(exc)[:200]) from None
    except ValueError as exc:
        raise ApiError(400, str(exc)[:200]) from None


def _post_business_crm(cfg, db, body, **_):
    from .business.owner_crm import action
    from .business.crm import Conflict
    try:
        return action(db, body)
    except Conflict as exc:
        raise ApiError(409, str(exc)[:200] or "Conflit : recharger la fiche") from None
    except (ValueError, TypeError) as exc:
        raise ApiError(400, str(exc)[:200] or "Paramètres CRM refusés") from None


def _post_module_finance(cfg, db, body, request_id, **_):
    from .module_authorization import decide_owner
    from .process_lock import MaintenanceBusy
    try:
        return decide_owner(cfg, db, request_id, body)
    except (ValueError, MaintenanceBusy):
        raise ApiError(409, "Décision financière refusée") from None


def _post_approval(cfg, db, body, approval_id, *, demo_path=None):
    if demo_path is not None:
        row = db.approval(approval_id)
        if row is None or row["action"] != "decision":
            raise ApiError(403, "Seules les décisions fictives sans effet sont ouvertes")
    return decide_approval(cfg, db, approval_id, body)


def _post_mission_verify(cfg, db, body, kind, ref, **_):
    from .missions import verify
    if kind not in ("objectif", "commande") or not ref.isdigit():
        raise ApiError(404, "Route inconnue")
    try:
        return {"ok": True, "message": verify(cfg, db, kind, int(ref), body.get("verdict"), str(body.get("note") or "")[:1000])}
    except KeyError as e:
        raise ApiError(404, str(e))
    except ValueError as e:
        raise ApiError(400, str(e))


def _video_errors(fn):
    def wrapped(cfg, db, body, *args, **_):
        from . import video_settings as vs
        from .video import VideoError
        try:
            return fn(cfg, db, body, *args)
        except (vs.SettingsError, VideoError) as e:
            raise ApiError(400, str(e))
        except Exception as e:                         # budget atteint…
            if type(e).__name__ == "BudgetExceeded":
                raise ApiError(400, str(e))
            raise
    return wrapped


@_video_errors
def _post_video_sample(cfg, db, body):
    from . import video_settings as vs
    name = vs.sample(cfg, db, str(body.get("channel") or ""), str(body.get("provider") or ""), str(body.get("voice") or ""))
    return {"ok": True, "url": f"/api/video/sample/{name}"}


@_video_errors
def _post_video_channel(cfg, db, body, channel):
    from . import video_settings as vs
    return {"ok": True, "channel": vs.save_channel(cfg, channel, body), "message": "Réglages enregistrés et appliqués."}


@_video_errors
def _post_video_captures(cfg, db, body):
    from .captures import CaptureError, capture_app
    try:
        ids = capture_app(cfg, db, echo=lambda *a: None)
    except CaptureError as e:
        raise ApiError(400, f"Captures impossibles : {e}")
    return {"ok": True, "message": f"{len(ids)} capture(s) de l'app prêtes."}


def _post_agent_rule_remove(cfg, db, body, rule_id, **_):
    from .audit import remove_rule
    try:
        return {"ok": True, "message": remove_rule(db, rule_id)}
    except KeyError as e:
        raise ApiError(404, str(e))


def _post_chat_thread(cfg, db, body, **_):
    from .chat import new_thread
    return {"id": new_thread(db)}


POST_ROUTES = (
    PostRoute("settings/company", _post_settings_company),
    PostRoute("costs/reconcile", _post_costs_reconcile),
    PostRoute("business/commercial", _post_business_commercial),
    PostRoute("business/crm", _post_business_crm),
    PostRoute("business/pipeline", _post_business_pipeline),
    PostRoute("business/support", _post_business_support),
    PostRoute("business/marketing", _post_business_marketing),
    PostRoute("tasks", lambda cfg, db, body, **_: _create_selected_text(cfg, db, body), flag="selected_text_enabled"),
    PostRoute("tasks/<id>/execute-text", lambda cfg, db, body, tid, **_: _execute_selected_text(cfg, db, tid, body),
              flag="selected_text_enabled"),
    PostRoute("module-finance/<id>", _post_module_finance),
    # Routes historiques : contrôles communs seulement (Origin vérifiée si présente).
    PostRoute("approvals/<id>", _post_approval, exact_origin=False),
    PostRoute("approvals/<id>/resolve", lambda cfg, db, body, aid, **_: resolve_approval(cfg, db, aid, body), exact_origin=False),
    PostRoute("objectives", lambda cfg, db, body, **_: add_objective(cfg, db, body), exact_origin=False),
    PostRoute("map", lambda cfg, db, body, **_: set_map(cfg, db, body), exact_origin=False),
    PostRoute("chat", lambda cfg, db, body, **_: _chat_send(cfg, db, body), exact_origin=False),
    PostRoute("missions/<nom>/<nom>", _post_mission_verify, exact_origin=False),
    PostRoute("video/sample", _post_video_sample, exact_origin=False),
    PostRoute("video/channel/<nom>", _post_video_channel, exact_origin=False),
    PostRoute("video/captures", _post_video_captures, exact_origin=False),
    PostRoute("agent-rules/<id>/remove", _post_agent_rule_remove, exact_origin=False),
    PostRoute("chat/threads", _post_chat_thread, exact_origin=False),
    PostRoute("objectives/<id>", lambda cfg, db, body, oid, **_: set_objective(cfg, db, oid, body), exact_origin=False),
    PostRoute("tasks/<id>/retry", lambda cfg, db, body, tid, **_: retry_task(cfg, db, tid), exact_origin=False),
)

def make_handler(cfg, demo_path=None, *, creative_demo=False):
    # Opt-in explicite de la démonstration ; jamais la base commune.
    demo_lock = threading.Lock()
    class Handler(BaseHTTPRequestHandler):
        server_version = "AIStudio/0.2"
        timeout = 30  # délai d’inactivité historique par opération socket
        request_header_seconds = 15
        request_body_seconds = 60
        # Import binaire natif limité à 256 Mio : budget distinct, pas de
        # changement de taille/quota, d'autorisation ou de traitement média.
        media_upload_seconds = 600

        def setup(self):
            super().setup()
            self._request_input = _DeadlineInput(self.rfile.detach(), self.connection)
            self.rfile = io.BufferedReader(self._request_input)

        def handle_one_request(self):
            self._request_input.deadline = time.monotonic() + self.request_header_seconds
            try:
                super().handle_one_request()
            finally:
                self._request_input.deadline = None
                if self._request_input.timed_out:
                    self.close_connection = True

        def parse_request(self):
            if not super().parse_request():
                return False
            # Le budget d'en-têtes n'est pas réinitialisé entre les lignes.
            # Le budget du corps est indépendant, jamais renouvelé par chunk.
            path = self.path.partition("?")[0].rstrip("/")
            budget = (self.media_upload_seconds
                      if self.command == "POST" and path == "/api/studio-edit/assets/upload"
                      else self.request_body_seconds)
            self._request_input.deadline = time.monotonic() + budget
            return True

        def log_message(self, fmt, *args):  # silencieux
            pass

        # -- utilitaires
        def _host_ok(self) -> bool:
            hosts = self.headers.get_all("Host") or []
            return (len(hosts) == 1 and hosts[0].lower() in
                    {f"{name}:{self.server.server_port}" for name in ALLOWED_HOSTS})

        def _send(self, status: int, data, ctype="application/json; charset=utf-8", gzipped: bool = False, etag: str = "", csp=None):
            auto_rejection = (status in (401, 403) and self.command == "POST"
                              and (urlparse(self.path).path.rstrip("/") == "/api/automation"
                                   or urlparse(self.path).path.startswith("/api/automation/")))
            if auto_rejection:
                from .automation.http_api import discard_rejected_body
                discard_rejected_body(self)
                self.close_connection = True
            body = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            if auto_rejection:
                self.send_header("Connection", "close")
            if etag:
                self.send_header("ETag", etag)
            self.send_header("Content-Type", ctype)
            if gzipped:
                self.send_header("Content-Encoding", "gzip")
                self.send_header("Vary", "Accept-Encoding")
            self.send_header("Content-Length", str(len(body)))
            # Fichiers statiques : le navigateur garde une copie mais revérifie à chaque chargement (réponse 304 si
            # rien n'a changé). Ainsi une mise à jour (git pull) est visible immédiatement, sans vider le cache.
            self.send_header("Cache-Control", "no-cache" if etag else "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", csp or
                             "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
                             "font-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(body)

        def _download(self, data: bytes, name: str):
            """Fichier de l'espace de travail en pièce jointe : jamais interprété par le navigateur."""
            from urllib.parse import quote
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + quote(name, safe=""))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'none'; sandbox")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _preview(self, body: bytes, ctype: str = "text/html; charset=utf-8"):
            """Aperçu d'une page ou d'un livrable avant validation : aucun script, isolé (sandbox)."""
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            if ctype in ("application/pdf", "video/mp4", "image/png", "image/jpeg", "audio/mpeg"):   # visionneuses : pas de « sandbox »
                self.send_header("Content-Disposition", "inline")
            else:
                self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'self' 'unsafe-inline'; "
                                 "img-src 'self' data:; font-src 'self' data:; sandbox")
            self.end_headers()
            self.wfile.write(body)

        def _db(self):
            return DB(cfg.db_path)

        def _content_length(self) -> int:
            values = self.headers.get_all("Content-Length") or []
            if self.headers.get("Transfer-Encoding") is not None or len(values) > 1:
                raise ApiError(400, "Encadrement HTTP invalide")
            if not values:
                return 0
            raw = values[0].strip()
            if not re.fullmatch(r"[0-9]{1,19}", raw):
                raise ApiError(400, "Content-Length invalide")
            return int(raw)

        def _body(self) -> dict:
            n = self._content_length()
            if n > 100_000:
                raise ApiError(413, "Requête trop grande")
            raw = self.rfile.read(n) if n else b"{}"
            try:
                data = json.loads(raw.decode("utf-8") or "{}")
            except (json.JSONDecodeError, UnicodeDecodeError):
                raise ApiError(400, "JSON invalide")
            if not isinstance(data, dict):
                raise ApiError(400, "Objet JSON attendu")
            return data

        def _dispatch(self, method: str):
            if not self._host_ok():
                return self._send(403, {"error": "Hôte non autorisé"})
            url = urlparse(self.path)
            path, qs = url.path.rstrip("/") or "/", parse_qs(url.query)
            q = lambda k, d="": (qs.get(k) or [d])[0]
            from . import auth
            owner_session = self.server.owner_session
            port = self.server.server_port
            candidate = auth.cookie_value(self.headers, port)
            session_ok = auth.browser_valid(cfg, candidate, port)
            if path in ("/session/challenge", "/session/bootstrap"):
                # CLI d'un autre processus : challenge HMAC, jamais le maître.
                # Aucune autorisation CORS, aucun cookie ou contexte navigateur.
                if (url.query or not owner_session.master_matches(cfg)
                        or self.headers.get("Origin") is not None
                        or self.headers.get("Sec-Fetch-Site") is not None
                        or self.headers.get("Cookie") is not None):
                    return self._send(403, {"error": "Lien propriétaire refusé"})
                try:
                    if self._content_length() != 0:
                        raise ApiError(400, "Corps de connexion interdit")
                except ApiError as e:
                    return self._send(e.status, {"error": str(e)})
                if method == "GET" and path == "/session/challenge":
                    return self._send(200, {"challenge": owner_session.new_challenge()})
                authorization = self.headers.get_all("Authorization") or []
                match = (re.fullmatch(r"CommandHQ ([A-Za-z0-9_-]{43})\.([0-9a-f]{64})", authorization[0])
                         if len(authorization) == 1 else None)
                token = None
                if method == "POST" and path == "/session/bootstrap" and match:
                    try:
                        token = owner_session.issue_with_proof(cfg, *match.groups())
                    except (OSError, ValueError):
                        token = None
                if token is None:
                    return self._send(403, {"error": "Lien propriétaire refusé"})
                return self._send(200, {"token": token})
            if method == "GET" and path == "/" and "cle" in qs:
                # Bootstrap à usage unique ; la clé maîtresse n'est jamais acceptée ici.
                token = (owner_session.exchange_token(q("cle"))
                         if len(qs["cle"]) == 1 and owner_session.master_matches(cfg) else None)
                if token is None:
                    return self._send(403, auth.LOGIN_PAGE.encode(), "text/html; charset=utf-8")
                self.send_response(303)
                vue = q("vue")                                             # vue à ouvrir (captures automatiques)
                self.send_header("Location", "/?vue=" + vue if vue in ("missions", "analyses", "prospects", "agents", "reglages-video") else "/")
                self.send_header("Set-Cookie", auth.set_cookie_header(port, token))
                self.send_header("Cache-Control", "no-store")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if method == "GET" and path in ("/", "/index.html") and not session_ok:
                return self._send(401, auth.LOGIN_PAGE.encode(), "text/html; charset=utf-8")
            if (method == "GET" and not path.startswith("/api")
                    and cfg.get("runtime", "selected_text_enabled", default=False) is True):
                if not session_ok:
                    return self._send(401, auth.LOGIN_PAGE.encode(), "text/html; charset=utf-8")
                assets = {
                    "/": ("selected-text.html", "text/html"),
                    "/index.html": ("selected-text.html", "text/html"),
                    "/selected-text.js": ("selected-text.js", "application/javascript"),
                    "/selected-text.css": ("selected-text.css", "text/css"),
                }
                if path not in assets:
                    return self._send(403, {"error": "Page indisponible en mode individuel"})
                name, mime = assets[path]
                return self._send(200, (WEB_DIR / name).read_bytes(), mime + "; charset=utf-8",
                                  csp="default-src 'none'; script-src 'self'; style-src 'self'; "
                                      "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
            if method == "GET" and path in ("/module-finance", "/module-finance.html"):
                if not session_ok:
                    return self._send(401, auth.LOGIN_PAGE.encode(), "text/html; charset=utf-8")
                return self._static("/module-finance.html")
            scoped_editor=path=="/studio/montage.html" and q("creative")=="1"
            if method == "GET" and (path in ("/studio-creative","/studio-creative.html") or scoped_editor):
                if not session_ok:
                    return self._send(401,auth.LOGIN_PAGE.encode(),"text/html; charset=utf-8")
                data=(WEB_DIR/("studio/montage.html" if scoped_editor else "studio-creative.html")).read_bytes()
                self.send_response(200)
                for k,v in (("Content-Type","text/html; charset=utf-8"),("Content-Length",str(len(data))),
                    ("Cache-Control","no-store"),("X-Content-Type-Options","nosniff"),
                    ("X-Frame-Options","DENY"),("Referrer-Policy","no-referrer"),
                    ("Content-Security-Policy","default-src 'none'; script-src 'self'; style-src 'self'; img-src blob:; media-src blob:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")):
                    self.send_header(k,v)
                self.end_headers()
                self.wfile.write(data)
                return
            if method == "GET" and not path.startswith("/api"):
                # Contrôle de session à la frontière du serveur commun.
                # Le runtime P4 appelle _static après SON contrôle natif.
                # Refuser aussi les alias du fichier cockpit (segments . / ..).
                target = (WEB_DIR / (path.lstrip("/") or "index.html")).resolve()
                if target == WEB_DIR.resolve() / "index.html" and not session_ok:
                    return self._send(401, auth.LOGIN_PAGE.encode(), "text/html; charset=utf-8")
                return self._static(path)
            if not session_ok:                                            # audit SEC-04 : clé secrète obligatoire
                return self._send(401, {"error": "Session absente ou expirée : rouvre le tableau de bord avec ton lien "
                                                 "d'accès (commande : python -m ai_studio lien)."})
            if method == "POST":
                origin = self.headers.get("Origin")
                if self.headers.get("X-AI-Studio") != "1":
                    return self._send(403, {"error": "En-tête X-AI-Studio manquant"})
                if origin is not None and origin != f"http://{self.headers.get('Host')}":
                    return self._send(403, {"error": "Origine refusée"})
                if (self.headers.get("Sec-Fetch-Site") or "same-origin") not in ("same-origin", "none"):
                    return self._send(403, {"error": "Requête d'un autre site refusée"})
                try:
                    self._content_length()  # avant les ports natifs, sans imposer leur limite de taille
                except ApiError as e:
                    self.close_connection = True
                    return self._send(e.status, {"error": str(e)})
            if method == "POST" and path == "/session/revoke":
                if self.headers.get("Origin") != f"http://{self.headers.get('Host')}":
                    return self._send(403, {"error": "Origine explicite requise"})
                if url.query or self._content_length() != 0:
                    return self._send(400, {"error": "Révocation sans corps requise"})
                if not owner_session.revoke(candidate):
                    return self._send(401, {"error": "Session expirée"})
                self.send_response(204)
                self.send_header("Set-Cookie", auth.set_cookie_header(port, "", expired=True))
                self.send_header("Cache-Control", "no-store")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            # Mode de première utilisation : frontières locales explicites.
            # Placer le refus avant les ports natifs susceptibles d'avoir des effets.
            if cfg.get("runtime", "selected_text_enabled", default=False) is True:
                allowed_read = (path in ("/api/status", "/api/agents", "/api/tasks",
                                         "/api/queue", "/api/events", "/api/costs")
                                or re.fullmatch(r"/api/tasks/[0-9]+", path))
                allowed_write = (path == "/api/tasks"
                                 or re.fullmatch(r"/api/tasks/[0-9]+/execute-text", path))
                if not ((method == "GET" and allowed_read) or (method == "POST" and allowed_write)):
                    self.close_connection = True
                    return self._send(403, {"error": "Route indisponible en mode individuel"})
            from .module_witness import WitnessError
            from .multimedia.recovery_guard import assert_before_db_open
            from .multimedia.contracts import Conflict as CreativeConflict
            try:
                assert_before_db_open(cfg)
                if path == "/api/automation" or path.startswith("/api/automation/"):
                    # Adoption du port natif, pas du serveur autonome Automation.
                    from .automation.native_entry import http_hook
                    code, payload = http_hook(cfg, self, method, path, qs)
                    return self._send(code, payload)
                db = self._db()
            except CreativeConflict:
                return self._send(409, {"error":"creative_financial_recovery_required"})
            except WitnessError:
                return self._send(503, {"error": "Historique P2 incohérent : intervention propriétaire requise."})
            try:
                parts = path.split("/")[2:]          # /api/<a>/<b>
                # En démonstration isolée, le CRM du tableau de bord (/api/business/crm) reste la démo fictive.
                if path == "/api/business/demo" or (path in ("/api/business/crm", "/api/business/commercial", "/api/business/pipeline", "/api/business/support", "/api/business/marketing") and demo_path is not None):
                    if demo_path is None:
                        return self._send(503, {"error":"Démonstration indisponible : utiliser le lanceur local isolé."})
                    from .business.demo_api import dispatch
                    try:
                        self.connection.settimeout(30)
                        body = self._body() if method == "POST" else {}
                        action = body.get("action")
                        if isinstance(action,str) and action.startswith(("support_","marketing_")) and self.headers.get("Origin") != f"http://{self.headers.get('Host')}":
                            return self._send(403, {"error":"Origine exacte obligatoire pour les opérations commerciales sensibles fictives"})
                        with demo_lock:
                            return self._send(200, dispatch(demo_path,method,q("q"),body,cfg))
                    except ApiError as e:
                        return self._send(e.status, {"error":str(e)})
                    except (ValueError,TypeError):
                        return self._send(400, {"error":"Paramètres de démonstration refusés"})
                    except Exception as e:
                        incident = _incident(e, "business-demo")
                        return self._send(500, {"error":"Échec de la démonstration", "incident":incident})
                if parts[:1] == ["creative-demo"]:
                    if demo_path is None or creative_demo is not True:
                        return self._send(403, {"error":"Creative simulation réservée au lanceur local isolé"})
                    from .multimedia.demo_http import handle
                    with demo_lock:
                        return handle(self,cfg,db,method,parts[1:],qs)
                if parts[:1] == ["studio-edit"]:
                    # Ouvert sur la vraie base (décision du 05/12/2026) : store natif studio-arrangement,
                    # sauvegardé par la fenêtre de maintenance quotidienne (maintenance_native).
                    if method == "POST" and self.headers.get("Origin") != f"http://{self.headers.get('Host')}":
                        return self._send(403, {"error":"Origine exacte obligatoire"})
                    from .studio.api import handle
                    return handle(self,cfg,db,method,parts[1:],q)
                # Dans le profil fictif, les routes historiques capables de
                # contacter un fournisseur, lancer un moteur ou restaurer une
                # base ne sont pas activées. Les ports Creative restent soumis
                # à tous leurs contrôles et au veto de rendu.
                if demo_path is not None and method == "POST":
                    allowed = (parts in (["objectives"],["map"],["chat","threads"])
                        or parts[:1] == ["studio-creative"]
                        or (len(parts)==2 and parts[0] in ("objectives","approvals") and parts[1].isdigit())
                        or (len(parts)==3 and parts[0]=="missions" and parts[1] in ("objectif","commande") and parts[2].isdigit()))
                    if not allowed:
                        return self._send(403, {"error":"Effet non disponible en démonstration isolée"})
                if demo_path is not None and method=="GET" and parts==["video","voices"]:
                    return self._send(403, {"error":"Consultation fournisseur désactivée en démonstration"})
                if method == "GET":
                    for route in GET_ROUTES:
                        args = route.match(parts)
                        if args is None:
                            continue
                        out = route.handler(cfg, db, q, *args)
                        if route.kind == "preview":
                            return self._preview(*out)
                        if route.kind == "download":
                            return self._download(*out)
                        return self._send(200, out)
                elif method == "POST":
                    if parts[:1] == ["creative"]:
                        from .multimedia.owner_http import handle
                        return handle(self,cfg,db,parts)
                    if path == "/api/studio-creative/draft":
                        from .studio.creative_api import save
                        return save(self,cfg,db)
                    if len(parts)==2 and parts[0]=="studio-creative" and parts[1] in (
                            "inspect","authorize","transfer","revoke","reconcile","preview","preview-range","recover-consent","history","editor-context"):
                        from .studio.creative_api import owner
                        return owner(self,cfg,db,parts[1])
                    body = self._body()
                    for route in POST_ROUTES:
                        args = route.match(parts)
                        if args is None or not route.enabled(cfg):
                            continue
                        if route.exact_origin and self.headers.get("Origin") != f"http://{self.headers.get('Host')}":
                            raise ApiError(403, "Origine explicite requise")
                        return self._send(200, route.handler(cfg, db, body, *args, demo_path=demo_path))
                return self._send(404, {"error": "Route inconnue"})
            except ApiError as e:
                return self._send(e.status, {"error": str(e)})
            except (BrokenPipeError, ConnectionResetError, TimeoutError):
                self.close_connection = True
                return
            except Exception as e:  # ne jamais faire tomber le serveur
                # N'utiliser que des familles connues ; ni ID, ni paramètres,
                # ni segments arbitraires issus d'une URL dans les journaux.
                family = parts[0] if parts and parts[0] in {
                    "status", "agents", "tasks", "events", "approvals", "studio",
                    "studio-edit", "studio-creative", "creative", "creative-demo",
                    "objectives", "chat", "business", "settings", "files",
                    "download", "file", "module-finance", "video", "map",
                    "sales", "missions", "library", "insights", "report",
                    "costs", "inbox", "integrations", "maintenance", "prospects",
                    "activities", "agent-rules", "queue"
                } else "autre"
                incident = _incident(e, "dispatch:" + family)
                return self._send(500, {"error": "Erreur interne du serveur.", "incident": incident})
            finally:
                db.conn.close()

        def _static(self, path: str):
            name = "index.html" if path in ("/", "") else path.lstrip("/")
            p = (WEB_DIR / name).resolve()
            if WEB_DIR.resolve() not in p.parents or not p.is_file():
                return self._send(404, {"error": "Introuvable"})
            ctype = mimetypes.guess_type(str(p))[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype in ("application/javascript", "image/svg+xml", "application/json"):
                ctype += "; charset=utf-8"
            data = p.read_bytes()
            csp = None
            if p == WEB_DIR.resolve() / "index.html":
                try:
                    csp = _dashboard_csp(data)
                except ApiError as e:
                    return self._send(e.status, {"error": str(e)})
            # Revalidation de la politique même lors d'une réponse 304.
            etag = '"%s"' % hashlib.sha1(data + (csp or "").encode("ascii")).hexdigest()[:20]
            if etag in (self.headers.get("If-None-Match") or ""):
                self.send_response(304)
                self.send_header("ETag", etag)
                self.send_header("Cache-Control", "no-cache")
                if csp:
                    self.send_header("Content-Security-Policy", csp)
                self.end_headers()
                return
            if len(data) > 20_000 and "gzip" in (self.headers.get("Accept-Encoding") or ""):
                data, gz = _gzip_cached(p, data), True       # la carte (≈ 740 Ko) tombe à ≈ 120 Ko
            else:
                gz = False
            return self._send(200, data, ctype, gzipped=gz, etag=etag, csp=csp)

        def do_GET(self):
            self._dispatch("GET")

        def do_POST(self):
            self._dispatch("POST")

    return Handler


_GZ: dict = {}


def _gzip_cached(path: Path, data: bytes) -> bytes:
    import gzip
    key = (str(path), path.stat().st_mtime)
    if key not in _GZ:
        _GZ[key] = gzip.compress(data, 6)
    return _GZ[key]


def library(db, query: str = "", item: int = 0):
    """Bibliothèque de recherches : liste (filtrée par mots-clés) ou contenu complet d'une entrée."""
    if item:
        r = db.one("SELECT * FROM web_cache WHERE id=?", (item,))
        if not r:
            raise ApiError(404, "Entrée introuvable")
        return dict(r)
    rows = db.cache_search(query, 60) if query.strip() else db.q("SELECT * FROM web_cache ORDER BY id DESC LIMIT 60")
    stats = db.one("SELECT COUNT(*) AS n, COALESCE(SUM(kind='search'),0) AS s FROM web_cache")
    return {"total": stats["n"], "searches": stats["s"],
            "items": [{"id": r["id"], "kind": r["kind"], "key": r["key"].split("|", 1)[-1] if r["kind"] == "search" else r["key"],
                       "agent": r["agent"], "task_id": r["task_id"], "created_at": r["created_at"], "size": len(r["content"])} for r in rows]}


def _chat_history(db, thread: int = 0) -> dict:
    from .chat import history, latest_thread
    thread = thread or latest_thread(db)
    t = db.one("SELECT * FROM chat_threads WHERE id=?", (thread,)) if thread else None
    return {"thread": dict(t) if t else None, "messages": history(db, thread) if t else []}


def _chat_threads(db) -> list[dict]:
    from .chat import threads
    return threads(db)


def _create_selected_text(cfg, db, body):
    """Création locale d'une tâche autonome, sans appel ni planification."""
    if (not isinstance(body, dict) or set(body) != {"agent", "title", "description"}
            or any(not isinstance(body[k], str) for k in ("agent", "title", "description"))):
        raise ApiError(400, "Tâche individuelle invalide")
    agent, title, description = body["agent"], body["title"].strip(), body["description"].strip()
    if agent not in ROLES or not 1 <= len(title) <= 200 or not 1 <= len(description) <= 20000:
        raise ApiError(400, "Agent, titre ou consigne invalide")
    tid = db.add_task(title, agent, description, created_by="owner")
    db.log("proprietaire", "task", f"Tâche textuelle #{tid} créée", tid)
    return task_detail(cfg, db, tid)


def _execute_selected_text(cfg, db, task_id, body):
    """Port propriétaire opt-in. Aucun cycle général ni appel sans confirmation."""
    from .runner import _confirmed_text_matches
    from .orchestrator import Studio
    from copy import deepcopy
    from .llm import make_llm, LLMError, resolve_provider, OPENAI_URL
    if (not isinstance(body, dict) or set(body) != {"confirm", "digest", "max_micros"}
            or body["confirm"] is not True):
        raise ApiError(400, "Confirmation explicite requise")
    if task_id <= 0:
        raise ApiError(400, "Identifiant invalide")
    confirmation = {"digest": body["digest"], "max_micros": body["max_micros"]}
    task = db.task(task_id)
    if not _confirmed_text_matches(cfg, db, task, confirmation):
        raise ApiError(409, "Tâche, configuration ou confirmation non éligible")
    # Même configuration figée pour le client, le modèle, la réservation et
    # le règlement. L'original reste partagé avec les autres routes.
    frozen = deepcopy(cfg)
    if not _confirmed_text_matches(frozen, db, task, confirmation):
        raise ApiError(409, "Configuration modifiée avant exécution")
    provider = resolve_provider(frozen)
    frozen.data["provider"] = provider
    if not _confirmed_text_matches(frozen, db, task, confirmation):
        raise ApiError(409, "Fournisseur modifié avant exécution")
    try:
        # Construction native uniquement, le runner refait le contrôle après claim.
        client = make_llm(frozen)
    except LLMError:
        raise ApiError(409, "Fournisseur indisponible") from None
    if (getattr(client, "provider", provider) != provider
            or (provider == "openai" and getattr(client, "url", OPENAI_URL) != OPENAI_URL)):
        raise ApiError(409, "Destination fournisseur divergente")
    outcome = Studio(frozen, db, client).run_selected_text(task_id, confirmation=confirmation)
    if outcome == "skipped":
        raise ApiError(409, "Tâche déjà acquise ou confirmation périmée")
    return {"status": outcome, "task": task_detail(cfg, db, task_id)}


def _chat_send(cfg, db, body: dict) -> dict:
    from .chat import send, ChatBusy
    try:
        return send(cfg, db, body.get("text", ""), int(body.get("thread") or 0) or None)
    except ChatBusy as e:
        raise ApiError(409, str(e)) from None
    except ValueError as e:
        raise ApiError(400, str(e))


class _GuardedServer(ThreadingHTTPServer):
    def handle_error(self, request, client_address):
        exc = sys.exc_info()[1]
        if isinstance(exc, Exception):
            _incident(exc, "connexion")

    _maintenance_handle = None
    _execution_mode_handle = None
    _business_demo = None
    owner_session = None
    owner_cfg = None

    def server_close(self):
        try:
            if self.owner_session is not None:
                from .auth import stop_session
                stop_session(self.owner_cfg, self.owner_session)
                self.owner_session = None
            super().server_close()
        finally:
            try:
                if self._maintenance_handle is not None:
                    self._maintenance_handle.close()
                    self._maintenance_handle = None
            finally:
                try:
                    if self._business_demo is not None:
                        self._business_demo.cleanup()
                        self._business_demo = None
                finally:
                    if self._execution_mode_handle is not None:
                        self._execution_mode_handle.close()
                        self._execution_mode_handle = None


def make_server(cfg, port: int = 8765, *, demo_mode=False, creative_demo=False) -> ThreadingHTTPServer:
    from .process_lock import acquire, execution_mode_gate
    individual = cfg.get("runtime", "selected_text_enabled", default=False) is True
    if type(demo_mode) is not bool or type(creative_demo) is not bool or (creative_demo and not demo_mode):
        raise ValueError("Mode de démonstration explicite requis")
    if individual and demo_mode:
        raise ValueError("Mode individuel incompatible avec la démonstration")
    handle = acquire(cfg.db_path)
    mode_handle = None
    temporary = None
    try:
        mode_handle = execution_mode_gate(cfg.db_path, individual=individual)
        if demo_mode:
            from tempfile import TemporaryDirectory
            # Full local recipe owns a fresh private root (native DACL on Windows).
            # Keep its disposable business store inside that boundary, outside data/.
            temporary = TemporaryDirectory(prefix="command-hq-sales-demo-",
                                           dir=cfg.root if creative_demo else None)
        demo_path = Path(temporary.name)/"demo.sqlite" if temporary is not None else None
        if demo_path is not None:
            # La branche Business installe le registre d'opposition lors de
            # DB.__init__. Ici, R09/P2 restent inchangés sur la base commune :
            # appliquer la même installation native uniquement au store neuf
            # et temporaire du serveur de démonstration.
            from .business.suppression import install
            demo_db = DB(demo_path)
            try:
                demo_db.conn.execute("BEGIN IMMEDIATE")
                install(demo_db.conn)
                demo_db.conn.commit()
            except BaseException:
                demo_db.conn.rollback()
                raise
            finally:
                demo_db.conn.close()
            if creative_demo:
                # Opt-in du véritable lanceur, uniquement le store temporaire.
                from .business.demo_api import seed_local_legacy_pipeline, seed_local_marketing
                seed_local_legacy_pipeline(demo_path)
                seed_local_marketing(demo_path)
        srv = _GuardedServer(("127.0.0.1", port), make_handler(cfg, demo_path, creative_demo=creative_demo))
        try:
            from .auth import start_session
            srv.owner_cfg = cfg
            srv.owner_session = start_session(cfg, srv.server_port)
            if individual:
                from .orchestrator import Studio
                recovery_db = DB(cfg.db_path)
                try:
                    Studio(cfg, recovery_db, None).recover()
                finally:
                    recovery_db.conn.close()
        except BaseException:
            srv.server_close()
            raise
    except BaseException:
        handle.close()
        if mode_handle is not None:
            mode_handle.close()
        if temporary is not None:
            temporary.cleanup()
        raise
    srv._maintenance_handle = handle
    srv._execution_mode_handle = mode_handle
    srv._business_demo = temporary
    # Garder les verrous jusqu'à la fin des requêtes individuelles acceptées.
    srv.daemon_threads = not individual
    return srv


def serve_in_thread(cfg, port: int = 8765, *, demo_mode=False) -> ThreadingHTTPServer:
    srv = make_server(cfg, port, demo_mode=demo_mode)
    threading.Thread(target=srv.serve_forever, name="ai-studio-http", daemon=True).start()
    return srv
