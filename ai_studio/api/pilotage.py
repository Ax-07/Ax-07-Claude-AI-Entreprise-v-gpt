"""API du tableau de bord : état du moteur, agents, tâches, objectifs, missions, analyses, carte et intégrations.

Déplacé de server.py le 06/12/2026 (lot 10), sans changement de comportement."""

from __future__ import annotations

import json
import re
import sqlite3
import sys
from datetime import datetime, timedelta, timezone

from ..agents import DIVISION_OF, ROLES
from ..db import now
from .common import ApiError, POLE_COLORS, _row
from .ventes import revenue


def engine_state(cfg, db) -> dict:
    last = db.kv_get("last_cycle_at")
    alive = False
    if last:
        age = (now() - datetime.fromisoformat(last)).total_seconds()
        alive = age < max(180, int(cfg["runtime"]["cycle_seconds"]) * 3 + 120)
    paused = db.one("SELECT message, ts FROM events WHERE kind='budget' ORDER BY id DESC LIMIT 1")
    return {"last_cycle_at": last, "running": alive,
            "last_budget_event": _row(paused) if paused else None}


def _nav_counts(db) -> dict:
    """Compteurs du menu (06/12/2026) : messages pas encore traités et tickets du support ouverts.
    Message non traité = reçu ou en attente du plafond, ou confié à un agent dont la tâche n'est pas finie."""
    counts = {}
    try:
        counts["inbox"] = db.one(
            "SELECT COUNT(*) FROM inbox i LEFT JOIN tasks t ON t.id=i.task_id WHERE i.status IN ('received','waiting','new') "
            "OR (i.status='queued' AND (t.id IS NULL OR t.status IN ('pending','running','blocked')))")[0]
        counts["support"] = db.one("SELECT COUNT(*) FROM support_tickets WHERE state='open'")[0]
    except sqlite3.DatabaseError:            # base scellée de l'exécutable P4 : tables non listées refusées
        pass
    return counts


def status(cfg, db) -> dict:
    from ..llm import models_for, resolve_provider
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
    from ..business import receipts
    real_revenue += receipts.month_net_eur(db.conn, now().strftime("%Y-%m"))     # factures réglées hors Stripe
    due = db.one("SELECT COUNT(*) FROM sales WHERE stage=\x27a_livrer\x27 AND livemode=1")[0]
    from ..config import test_recipients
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
        "nav_counts": _nav_counts(db),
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
        from ..backup import external_problem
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


def maintenance(cfg, db) -> dict:
    from ..backup import list_backups
    backups = [{k: b[k] for k in ("name", "size", "complete")} for b in list_backups(cfg)[:30]]
    return {"engine": engine_state(cfg, db), "backups": backups,
            "last_backup_day": db.kv_get("last_backup_day"),
            "backup_enabled": bool(cfg.get("backup", "enabled", default=True)),
            "stripe_error": bool(db.kv_get("sync_stripe_error")),
            "inbox_error": bool(db.kv_get("sync_inbox_error"))}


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
    from ..llm import models_for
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
    from ..runner import selected_text_preview
    return {**_row(t), "events": ev, "children": children,
            "selected_text_preview": selected_text_preview(cfg, db, t)}


def activities(cfg, db) -> list[dict]:
    from ..activities import report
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
    from ..commerce import imap_settings, site_settings
    from ..llm import resolve_provider
    db_err = lambda name: (db.kv_get(f"sync_{name}_error") if db is not None else "") or ""
    p = resolve_provider(cfg)
    from .. import tts, video
    from ..approvals import missing_setup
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


def add_objective(cfg, db, body: dict) -> dict:
    text = str(body.get("text") or "").strip()
    if len(text) < 5:
        raise ApiError(400, "Objectif trop court")
    if len(text) > 1000:
        raise ApiError(400, "Objectif trop long (1 000 caractères maximum)")
    from ..activities import exists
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
    from ..task_retry import retry_legacy, RetryRefused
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


def _get_report(cfg, db, q):
    from ..reports import monthly
    m = q("month", "") or None
    if m and not re.fullmatch(r"\d{4}-\d{2}", m):
        raise ApiError(400, "Mois au format AAAA-MM")
    return monthly(cfg, db, m)


def _get_agent_rules(cfg, db, q):
    return [dict(r) for r in db.q("SELECT id, agent, rule, reason, created_at FROM agent_rules WHERE active=1 ORDER BY agent, id")]


def _get_missions(cfg, db, q):
    from ..missions import missions
    return missions(db)


def _get_mission(cfg, db, q, kind, ref):
    from ..missions import detail
    if kind not in ("objectif", "commande") or not ref.isdigit():
        raise ApiError(404, "Route inconnue")
    try:
        m = detail(db, kind, int(ref))
        return {**m, **mission_history(db, kind, int(ref))}
    except KeyError as e:
        raise ApiError(404, str(e))


def _post_mission_verify(cfg, db, body, kind, ref, **_):
    from ..missions import verify
    if kind not in ("objectif", "commande") or not ref.isdigit():
        raise ApiError(404, "Route inconnue")
    try:
        return {"ok": True, "message": verify(cfg, db, kind, int(ref), body.get("verdict"), str(body.get("note") or "")[:1000])}
    except KeyError as e:
        raise ApiError(404, str(e))
    except ValueError as e:
        raise ApiError(400, str(e))


def _post_agent_rule_remove(cfg, db, body, rule_id, **_):
    from ..audit import remove_rule
    try:
        return {"ok": True, "message": remove_rule(db, rule_id)}
    except KeyError as e:
        raise ApiError(404, str(e))
