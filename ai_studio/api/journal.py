"""API du tableau de bord : journal d'activité et son importance.

Déplacé de server.py le 06/12/2026 (lot 10), sans changement de comportement."""

from __future__ import annotations

import re

from .common import ApiError, _query_int, _row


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
    from ..missions import labels_for_tasks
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


def _get_events(cfg, db, q):
    if q("journal") == "1":
        if q("catalog") == "1":
            return journal_catalog(db)
        return journal_events(db, before=_query_int(q("before"), 0), limit=_query_int(q("limit"), 50),
                              agent=q("agent"), kind=q("kind"), mission=q("mission"), importance=q("importance"))
    return events(cfg, db, _query_int(q("since"), 0), _query_int(q("limit"), 40))
