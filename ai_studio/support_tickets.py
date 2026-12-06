"""Support client réel (lot 5, 06/12/2026) : tickets construits depuis la boîte mail existante.

Un email reçu que l'agent Support doit traiter (`commerce._queue_reply_task`, agent « support » : client
ou expéditeur inconnu, jamais un prospect) ouvre un ticket, ou s'ajoute au ticket ouvert du même
expéditeur ; un ticket fermé depuis moins de REOPEN_DAYS jours est rouvert plutôt que dupliqué.
Le ticket est relié au contact du CRM (même adresse) et à la commande en cours du client.

La réponse reste celle d'aujourd'hui : l'agent la prépare avec send_email (in_reply_to), le propriétaire
la valide dans le centre de décisions. Quand elle est envoyée (`approvals._after_success`), le ticket se
ferme et le délai de première réponse est enregistré. Le propriétaire peut aussi fermer sans réponse
(spam, simple remerciement) ou rouvrir. Historique en ajout seul (support_ticket_events).

Aucun envoi ici, aucun agent lancé : ce module ne fait que relier et mesurer.
"""
import json
from datetime import datetime, timedelta, timezone

from .db import iso

REOPEN_DAYS = 30
STATES = ("open", "closed")

DDL = (
    """CREATE TABLE IF NOT EXISTS support_tickets(
        id INTEGER PRIMARY KEY,
        email TEXT NOT NULL,
        name TEXT NOT NULL DEFAULT '',
        subject TEXT NOT NULL,
        state TEXT NOT NULL CHECK(state IN ('open','closed')),
        revision INTEGER NOT NULL DEFAULT 1,
        contact_id INTEGER,
        order_ref INTEGER,
        opened_at TEXT NOT NULL,
        first_response_at TEXT,
        closed_at TEXT,
        updated_at TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS support_ticket_events(
        id INTEGER PRIMARY KEY,
        ticket_id INTEGER NOT NULL REFERENCES support_tickets(id),
        event TEXT NOT NULL,
        actor TEXT NOT NULL,
        inbox_id INTEGER,
        approval_id INTEGER,
        detail TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL)""",
    "CREATE INDEX IF NOT EXISTS support_tickets_email ON support_tickets(email,state,id)",
    "CREATE INDEX IF NOT EXISTS support_ticket_events_ticket ON support_ticket_events(ticket_id,id)",
    """CREATE TRIGGER IF NOT EXISTS support_ticket_events_no_update BEFORE UPDATE ON support_ticket_events
       BEGIN SELECT RAISE(ABORT,'Historique du support immuable'); END""",
    """CREATE TRIGGER IF NOT EXISTS support_ticket_events_no_delete BEFORE DELETE ON support_ticket_events
       BEGIN SELECT RAISE(ABORT,'Historique du support immuable'); END""",
    """CREATE TRIGGER IF NOT EXISTS support_tickets_no_delete BEFORE DELETE ON support_tickets
       BEGIN SELECT RAISE(ABORT,'Ticket conservé'); END""",
    """CREATE TRIGGER IF NOT EXISTS support_tickets_identity BEFORE UPDATE OF id,email,opened_at ON support_tickets
       WHEN NEW.id IS NOT OLD.id OR NEW.email IS NOT OLD.email OR NEW.opened_at IS NOT OLD.opened_at
       BEGIN SELECT RAISE(ABORT,'Identité du ticket immuable'); END""",
)


def install(conn):
    """Étape de migration studio v5 : tables du support et rattachement des emails reçus."""
    for sql in DDL:
        conn.execute(sql)
    if "ticket_id" not in {r[1] for r in conn.execute("PRAGMA table_info(inbox)")}:
        conn.execute("ALTER TABLE inbox ADD COLUMN ticket_id INTEGER REFERENCES support_tickets(id)")


class Conflict(ValueError):
    """Ticket modifié entre-temps ou transition impossible."""


def _event(conn, tid, event, actor, inbox_id=None, approval_id=None, detail=""):
    conn.execute("INSERT INTO support_ticket_events(ticket_id,event,actor,inbox_id,approval_id,detail,created_at) "
                 "VALUES (?,?,?,?,?,?,?)", (tid, event, actor, inbox_id, approval_id, detail, iso()))


def _contact(conn, email):
    try:
        row = conn.execute("SELECT id FROM crm_contacts WHERE email=? AND archived=0", (email,)).fetchone()
    except Exception:
        return None
    return row[0] if row else None


def _stamp(value):
    parsed = datetime.fromisoformat(value)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def attach(db, message, order_ref=None):
    """Rattache un email reçu (ligne inbox) à un ticket ; reprenable : renvoie le ticket déjà attribué."""
    conn = db.conn
    current = conn.execute("SELECT ticket_id FROM inbox WHERE id=?", (message["id"],)).fetchone()
    if current and current[0]:
        return current[0]
    email = (message["from_addr"] or "").strip().lower()
    stamp = iso()
    try:
        tid = None
        row = conn.execute("SELECT id FROM support_tickets WHERE email=? AND state='open' ORDER BY id DESC LIMIT 1",
                           (email,)).fetchone()
        if row:
            tid = row[0]
            _event(conn, tid, "message", "systeme", inbox_id=message["id"])
        else:
            limit = iso(datetime.now(timezone.utc) - timedelta(days=REOPEN_DAYS))
            row = conn.execute("SELECT id FROM support_tickets WHERE email=? AND state='closed' AND closed_at>=? "
                               "ORDER BY id DESC LIMIT 1", (email, limit)).fetchone()
            if row:
                tid = row[0]
                conn.execute("UPDATE support_tickets SET state='open',closed_at=NULL,revision=revision+1,updated_at=? "
                             "WHERE id=?", (stamp, tid))
                _event(conn, tid, "reopened", "systeme", inbox_id=message["id"], detail="nouveau message du client")
            else:
                tid = conn.execute(
                    "INSERT INTO support_tickets(email,name,subject,state,contact_id,order_ref,opened_at,updated_at) "
                    "VALUES (?,?,?,'open',?,?,?,?)",
                    (email, (message["from_name"] or "")[:200], (message["subject"] or "(sans objet)")[:300],
                     _contact(conn, email), order_ref, message["received_at"] or stamp, stamp)).lastrowid
                _event(conn, tid, "opened", "systeme", inbox_id=message["id"])
        if order_ref is not None:
            conn.execute("UPDATE support_tickets SET order_ref=? WHERE id=? AND order_ref IS NULL", (order_ref, tid))
        conn.execute("UPDATE support_tickets SET contact_id=? WHERE id=? AND contact_id IS NULL", (_contact(conn, email), tid))
        conn.execute("UPDATE inbox SET ticket_id=? WHERE id=?", (tid, message["id"]))
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    return tid


def on_reply_sent(db, inbox_id, approval_id):
    """Réponse validée et envoyée : première réponse datée, ticket fermé (rouvert si le client répond)."""
    conn = db.conn
    row = conn.execute("SELECT ticket_id FROM inbox WHERE id=?", (inbox_id,)).fetchone()
    if not row or not row[0]:
        return None
    tid, stamp = row[0], iso()
    try:
        if conn.execute("SELECT 1 FROM support_ticket_events WHERE ticket_id=? AND event='replied' AND approval_id=?",
                        (tid, approval_id)).fetchone():
            conn.rollback()
            return tid
        conn.execute("UPDATE support_tickets SET first_response_at=COALESCE(first_response_at,?),state='closed',"
                     "closed_at=?,revision=revision+1,updated_at=? WHERE id=?", (stamp, stamp, stamp, tid))
        _event(conn, tid, "replied", "proprietaire", inbox_id=inbox_id, approval_id=approval_id,
               detail="réponse validée et envoyée")
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    return tid


def decide(db, tid, revision, decision, reason=""):
    """Décision du propriétaire : fermer sans réponse, ou rouvrir."""
    if decision not in ("close", "reopen"):
        raise ValueError("Décision inconnue")
    if type(tid) is not int or type(revision) is not int:
        raise ValueError("Ticket et révision entiers requis")
    reason = " ".join(str(reason or "").split())[:300]
    if decision == "close" and not reason:
        raise ValueError("Indique pourquoi le ticket se ferme sans réponse")
    conn = db.conn
    try:
        row = conn.execute("SELECT state,revision FROM support_tickets WHERE id=?", (tid,)).fetchone()
        if not row:
            raise ValueError("Ticket introuvable")
        if row["revision"] != revision:
            raise Conflict("Ticket modifié entre-temps : recharger")
        wanted = ("open", "closed") if decision == "close" else ("closed", "open")
        if row["state"] != wanted[0]:
            raise Conflict("Ticket déjà " + ("fermé" if row["state"] == "closed" else "ouvert"))
        stamp = iso()
        conn.execute("UPDATE support_tickets SET state=?,closed_at=?,revision=revision+1,updated_at=? WHERE id=?",
                     (wanted[1], stamp if decision == "close" else None, stamp, tid))
        _event(conn, tid, "closed" if decision == "close" else "reopened", "proprietaire", detail=reason)
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    return ticket(db, tid)


def _hours(start, end):
    return round((_stamp(end) - _stamp(start)).total_seconds() / 3600, 1)


def ticket(db, tid):
    conn = db.conn
    row = conn.execute("SELECT * FROM support_tickets WHERE id=?", (tid,)).fetchone()
    if not row:
        raise ValueError("Ticket introuvable")
    t = dict(row)
    messages = []
    for m in conn.execute("SELECT id,from_addr,subject,received_at,body,status,reason,task_id FROM inbox WHERE ticket_id=? "
                          "ORDER BY received_at,id", (tid,)):
        replies = []
        for a in conn.execute("SELECT id,status,payload,decided_at FROM approvals WHERE action='send_email' "
                              "AND json_extract(payload,'$.in_reply_to')=? ORDER BY id", (m["id"],)):
            p = json.loads(a["payload"])
            replies.append({"approval_id": a["id"], "status": a["status"], "subject": p.get("subject", ""),
                            "body": p.get("body", "")[:4000], "decided_at": a["decided_at"]})
        task = conn.execute("SELECT id,status FROM tasks WHERE id=?", (m["task_id"],)).fetchone() if m["task_id"] else None
        messages.append({**dict(m), "body": (m["body"] or "")[:4000], "replies": replies,
                         "task": dict(task) if task else None})
    t["messages"] = messages
    t["events"] = [dict(e) for e in conn.execute("SELECT event,actor,inbox_id,approval_id,detail,created_at "
                                                  "FROM support_ticket_events WHERE ticket_id=? ORDER BY id", (tid,))]
    t["response_hours"] = _hours(t["opened_at"], t["first_response_at"]) if t["first_response_at"] else None
    t["pending_reply"] = any(r["status"] in ("pending", "review", "processing") for m in messages for r in m["replies"])
    contact = None
    if t["contact_id"]:
        try:
            c = conn.execute("SELECT id,name,email FROM crm_contacts WHERE id=?", (t["contact_id"],)).fetchone()
            contact = dict(c) if c else None
        except Exception:
            contact = None
    t["contact"] = contact
    order = conn.execute("SELECT rowid AS n,product,stage,amount FROM sales WHERE rowid=?", (t["order_ref"],)).fetchone() \
        if t["order_ref"] else None
    t["order"] = dict(order) if order else None
    return t


def stats(db, now=None):
    """Indicateurs réels : tickets ouverts, attente la plus longue, délai de première réponse sur 30 jours."""
    now = now or datetime.now(timezone.utc)
    since = iso(now - timedelta(days=30))
    conn = db.conn
    opened = [dict(r) for r in conn.execute("SELECT opened_at FROM support_tickets WHERE state='open'")]
    delays = sorted(_hours(r["opened_at"], r["first_response_at"]) for r in conn.execute(
        "SELECT opened_at,first_response_at FROM support_tickets WHERE first_response_at IS NOT NULL AND opened_at>=?",
        (since,)))
    median = None
    if delays:
        mid = len(delays) // 2
        median = delays[mid] if len(delays) % 2 else round((delays[mid - 1] + delays[mid]) / 2, 1)
    return {"open": len(opened),
            "oldest_open_hours": max((round((now - _stamp(r["opened_at"])).total_seconds() / 3600, 1) for r in opened),
                                     default=None),
            "answered_30d": len(delays),
            "median_response_hours_30d": median,
            "average_response_hours_30d": round(sum(delays) / len(delays), 1) if delays else None,
            "opened_30d": conn.execute("SELECT COUNT(*) FROM support_tickets WHERE opened_at>=?", (since,)).fetchone()[0],
            "closed_without_reply_30d": conn.execute(
                "SELECT COUNT(*) FROM support_tickets WHERE state='closed' AND first_response_at IS NULL AND closed_at>=?",
                (since,)).fetchone()[0]}


def board(db, state="open", limit=100):
    if state not in ("open", "closed", "all"):
        raise ValueError("Filtre inconnu")
    if type(limit) is not int or not 1 <= limit <= 200:
        raise ValueError("Limite entre 1 et 200")
    where = "" if state == "all" else "WHERE state=?"
    ids = [r[0] for r in db.conn.execute(f"SELECT id FROM support_tickets {where} ORDER BY updated_at DESC,id DESC LIMIT ?",
                                         ((state, limit) if where else (limit,)))]
    return {"mode": "owner", "state": state, "tickets": [ticket(db, i) for i in ids], "stats": stats(db)}
