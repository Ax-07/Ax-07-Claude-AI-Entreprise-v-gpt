"""Marketing réel (lot 6, 06/12/2026) : campagnes email vers les contacts du CRM.

1. Le propriétaire crée une campagne (nom, étiquette CRM de l'audience, brief) ; le texte (objet, corps) est écrit par
   lui ou proposé par l'agent Marketing (outil propose_campaign_text, sur la tâche de la campagne uniquement).
2. L'audience est recalculée à chaque lecture : contacts actifs portant l'étiquette, SANS opposition (registre commun,
   STOP historiques compris) et avec une base légale en cours pour la finalité « marketing » et le canal email
   (consentement ou intérêt légitime, non retirée, date de revue future), sans email déjà en attente.
3. « Préparer l'envoi » fige la liste et crée UNE demande send_email par destinataire dans la file de validation
   (signature et phrase d'opposition ajoutées). Rien ne part avant ta validation : depuis la campagne (par lots)
   ou une par une dans le centre de décisions. Chaque envoi repasse par toutes les gardes de send_email, dont
   l'opposition revérifiée au moment même de l'envoi.
4. Suivi : envoyés, en attente, refusés, échecs, rebonds, oppositions et réponses reçues depuis l'envoi.

Aucun envoi ici ; seules les demandes de validation sont créées.
"""
import json
from datetime import date

from .db import iso

MAX_RECIPIENTS_DEFAULT = 100
BATCH = 10
DDL = (
    """CREATE TABLE IF NOT EXISTS marketing_campaigns(
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL,
        tag TEXT NOT NULL,
        brief TEXT NOT NULL DEFAULT '',
        subject TEXT NOT NULL DEFAULT '',
        body TEXT NOT NULL DEFAULT '',
        text_source TEXT NOT NULL DEFAULT '' CHECK(text_source IN ('','owner','agent')),
        state TEXT NOT NULL CHECK(state IN ('draft','prepared','cancelled')),
        revision INTEGER NOT NULL DEFAULT 1,
        task_id INTEGER,
        created_at TEXT NOT NULL,
        prepared_at TEXT,
        updated_at TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS marketing_campaign_recipients(
        id INTEGER PRIMARY KEY,
        campaign_id INTEGER NOT NULL REFERENCES marketing_campaigns(id),
        contact_id INTEGER NOT NULL,
        email TEXT NOT NULL,
        basis TEXT NOT NULL,
        approval_id INTEGER NOT NULL UNIQUE,
        created_at TEXT NOT NULL,
        UNIQUE(campaign_id,email))""",
    """CREATE TABLE IF NOT EXISTS marketing_campaign_events(
        id INTEGER PRIMARY KEY,
        campaign_id INTEGER NOT NULL REFERENCES marketing_campaigns(id),
        event TEXT NOT NULL,
        actor TEXT NOT NULL,
        detail TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL)""",
    """CREATE TRIGGER IF NOT EXISTS marketing_campaign_events_no_update BEFORE UPDATE ON marketing_campaign_events
       BEGIN SELECT RAISE(ABORT,'Historique marketing immuable'); END""",
    """CREATE TRIGGER IF NOT EXISTS marketing_campaign_events_no_delete BEFORE DELETE ON marketing_campaign_events
       BEGIN SELECT RAISE(ABORT,'Historique marketing immuable'); END""",
    """CREATE TRIGGER IF NOT EXISTS marketing_campaign_recipients_frozen BEFORE UPDATE ON marketing_campaign_recipients
       BEGIN SELECT RAISE(ABORT,'Liste de diffusion figée'); END""",
    """CREATE TRIGGER IF NOT EXISTS marketing_campaign_recipients_no_delete BEFORE DELETE ON marketing_campaign_recipients
       BEGIN SELECT RAISE(ABORT,'Liste de diffusion figée'); END""",
    """CREATE TRIGGER IF NOT EXISTS marketing_campaigns_no_delete BEFORE DELETE ON marketing_campaigns
       BEGIN SELECT RAISE(ABORT,'Campagne conservée'); END""",
    """CREATE TRIGGER IF NOT EXISTS marketing_campaigns_text_frozen BEFORE UPDATE OF name,tag,subject,body ON marketing_campaigns
       WHEN OLD.state<>'draft' AND (NEW.name IS NOT OLD.name OR NEW.tag IS NOT OLD.tag OR NEW.subject IS NOT OLD.subject
                                    OR NEW.body IS NOT OLD.body)
       BEGIN SELECT RAISE(ABORT,'Campagne préparée : texte et audience figés'); END""",
)


class Conflict(ValueError):
    """Campagne modifiée entre-temps ou transition impossible."""


def install(conn):
    """Étape de migration studio v6."""
    for sql in DDL:
        conn.execute(sql)


def _clean(value, limit, required=False, multiline=False):
    if not isinstance(value, str):
        raise ValueError("Texte attendu")
    value = value.strip() if multiline else " ".join(value.split())
    if required and not value:
        raise ValueError("Champ obligatoire vide")
    if len(value) > limit:
        raise ValueError(f"Texte trop long ({limit} caractères au plus)")
    return value


def _event(conn, cid, event, actor, detail=""):
    conn.execute("INSERT INTO marketing_campaign_events(campaign_id,event,actor,detail,created_at) VALUES (?,?,?,?,?)",
                 (cid, event, actor, detail[:500], iso()))


def _tx(db, fn):
    conn = db.conn
    try:
        result = fn(conn)
        conn.commit()
        return result
    except BaseException:
        conn.rollback()
        raise


def _row(db, cid, revision=None):
    if type(cid) is not int:
        raise ValueError("Campagne invalide")
    row = db.conn.execute("SELECT * FROM marketing_campaigns WHERE id=?", (cid,)).fetchone()
    if not row:
        raise ValueError("Campagne introuvable")
    if revision is not None and row["revision"] != revision:
        raise Conflict("Campagne modifiée entre-temps : recharger")
    return dict(row)


def _crm(db):
    from .business.crm import CRM
    return CRM(db)                       # installe les tables CRM manquantes (étiquettes, bases légales) sur la vraie base


def audience(db, tag):
    """Contacts retenus et écartés (avec le motif), pour l'étiquette donnée. Lecture seule."""
    from .business.suppression import host_blocked
    _crm(db)
    today = date.today().isoformat()
    pending = set()
    for a in db.conn.execute("SELECT payload FROM approvals WHERE action='send_email' AND status IN ('pending','review','processing')"):
        pending.add(str(json.loads(a["payload"]).get("to", "")).strip().lower())
    kept, excluded = [], []
    rows = db.conn.execute("SELECT c.id,c.email,c.name FROM crm_contacts c JOIN crm_tags t ON t.contact_id=c.id "
                           "WHERE c.archived=0 AND t.tag=? ORDER BY c.id", (tag,)).fetchall() if tag else []
    for c in rows:
        email = c["email"].strip().lower()
        try:
            opposed = host_blocked(db.conn, email)
        except ValueError:
            opposed = True
        bases = {r[0] for r in db.conn.execute(
            """SELECT basis FROM crm_legal_evidence e WHERE contact_id=? AND purpose='marketing' AND channel='email'
               AND event='record' AND basis IN ('consent','legitimate_interest') AND review_on>?
               AND NOT EXISTS(SELECT 1 FROM crm_legal_evidence w WHERE w.prior_id=e.id AND w.event='withdraw')""",
            (c["id"], today))}
        entry = {"contact_id": c["id"], "email": email, "name": c["name"]}
        if opposed:
            excluded.append({**entry, "why": "opposition (STOP)"})
        elif not bases:
            excluded.append({**entry, "why": "aucune base légale marketing en cours pour l'email"})
        elif email in pending:
            excluded.append({**entry, "why": "un email lui est déjà en attente"})
        else:
            kept.append({**entry, "basis": "consent" if "consent" in bases else "legitimate_interest"})
    return {"tag": tag, "eligible": kept, "excluded": excluded}


def create(db, name, tag, brief=""):
    name, brief = _clean(name, 160, True), _clean(brief, 2000, multiline=True)
    tag = _clean(tag, 50, True).casefold()
    stamp = iso()

    def go(conn):
        cid = conn.execute("INSERT INTO marketing_campaigns(name,tag,brief,state,created_at,updated_at) VALUES (?,?,?,'draft',?,?)",
                           (name, tag, brief, stamp, stamp)).lastrowid
        _event(conn, cid, "created", "proprietaire", f"étiquette « {tag} »")
        return cid
    return campaign(db, _tx(db, go))


def update(db, cid, revision, name, tag, brief, subject, body):
    name, brief = _clean(name, 160, True), _clean(brief, 2000, multiline=True)
    tag = _clean(tag, 50, True).casefold()
    subject, body = _clean(subject, 200), _clean(body, 8000, multiline=True)

    def go(conn):
        c = _row(db, cid, revision)
        if c["state"] != "draft":
            raise Conflict("Campagne préparée ou annulée : plus modifiable")
        source = c["text_source"] if (subject, body) == (c["subject"], c["body"]) else ("owner" if subject or body else "")
        conn.execute("UPDATE marketing_campaigns SET name=?,tag=?,brief=?,subject=?,body=?,text_source=?,revision=revision+1,"
                     "updated_at=? WHERE id=?", (name, tag, brief, subject, body, source, iso(), cid))
        _event(conn, cid, "updated", "proprietaire")
    _tx(db, go)
    return campaign(db, cid)


def ask_agent(db, cid, revision):
    """Tâche pour l'agent Marketing : proposer objet et texte (aucun envoi)."""
    c = _row(db, cid, revision)
    if c["state"] != "draft":
        raise Conflict("Campagne préparée ou annulée")
    if c["task_id"]:
        t = db.task(c["task_id"])
        if t and t["status"] in ("pending", "running", "waiting"):
            raise Conflict("L'agent Marketing travaille déjà sur cette campagne")
    tid = db.add_task(
        f"Campagne email « {c['name']} » : proposer le texte"[:120], "marketing",
        f"Campagne email #{cid} « {c['name']} », destinée aux contacts du CRM portant l'étiquette « {c['tag']} » "
        "(seulement ceux qui ont une base légale marketing en cours et aucune opposition).\n"
        f"Brief du propriétaire :\n{c['brief'] or '(aucun)'}\n\n"
        f"Rédige l'objet et le texte de l'email, puis enregistre-les avec propose_campaign_text (campaign_id = {cid}). "
        "Vouvoie, reste sobre et honnête, sans promesse exagérée, un seul appel à l'action. N'ajoute ni signature légale "
        "ni phrase d'opposition : elles sont ajoutées automatiquement. Tu n'envoies rien : le propriétaire relit, "
        "prépare l'envoi et valide chaque email.", priority=3, created_by="systeme")

    def go(conn):
        cur = conn.execute("UPDATE marketing_campaigns SET task_id=?,revision=revision+1,updated_at=? WHERE id=? AND revision=?",
                           (tid, iso(), cid, revision))
        if cur.rowcount != 1:
            raise Conflict("Campagne modifiée entre-temps : recharger")
        _event(conn, cid, "agent_asked", "proprietaire", f"tâche #{tid}")
    _tx(db, go)
    return campaign(db, cid)


def agent_proposal(db, task_id, cid, subject, body):
    """Texte proposé par l'agent Marketing, uniquement sur la tâche de la campagne encore en brouillon."""
    subject, body = _clean(subject, 200, True), _clean(body, 8000, True, multiline=True)

    def go(conn):
        c = _row(db, cid)
        if c["task_id"] != task_id:
            raise Conflict("Cette tâche ne concerne pas la campagne demandée")
        if c["state"] != "draft":
            raise Conflict("Campagne déjà préparée ou annulée : texte figé")
        conn.execute("UPDATE marketing_campaigns SET subject=?,body=?,text_source='agent',revision=revision+1,updated_at=? "
                     "WHERE id=?", (subject, body, iso(), cid))
        _event(conn, cid, "text_proposed", "marketing", f"tâche #{task_id}")
    _tx(db, go)


def prepare(cfg, db, cid, revision, confirm):
    """Fige la liste et crée une demande send_email par destinataire retenu. Aucun envoi."""
    if confirm is not True:
        raise ValueError("Confirmation explicite requise")
    from .tools.business import sender_footer
    from .commerce import legal_footer
    c = _row(db, cid, revision)
    if c["state"] != "draft":
        raise Conflict("Campagne déjà préparée ou annulée")
    if not (c["subject"] and c["body"]):
        raise ValueError("Objet et texte requis avant de préparer l'envoi")
    _, missing = legal_footer(cfg)
    if missing:
        raise ValueError("Identité légale de l'expéditeur incomplète (" + ", ".join(missing) + ") : compléter Paramètres")
    from .config import test_recipients
    if test_recipients(cfg) is not None:
        raise ValueError("Mode test actif : campagne réelle impossible")
    found = audience(db, c["tag"])
    people = found["eligible"]
    limit = int(cfg.get("marketing", "max_recipients", default=MAX_RECIPIENTS_DEFAULT))
    if not people:
        raise ValueError("Aucun destinataire retenu : vérifier l'étiquette, les bases légales et les oppositions")
    if len(people) > limit:
        raise ValueError(f"{len(people)} destinataires : au plus {limit} par campagne (marketing.max_recipients)")
    body, _ = sender_footer(cfg, c["body"])
    stamp = iso()

    def go(conn):
        cur = conn.execute("UPDATE marketing_campaigns SET state='prepared',prepared_at=?,revision=revision+1,updated_at=? "
                           "WHERE id=? AND revision=? AND state='draft'", (stamp, stamp, cid, revision))
        if cur.rowcount != 1:
            raise Conflict("Campagne modifiée entre-temps : recharger")
        for p in people:
            payload = {"to": p["email"], "subject": c["subject"], "body": body, "campaign": cid}
            aid = conn.execute("INSERT INTO approvals(agent,task_id,action,payload,reason,created_at) VALUES (?,?,?,?,?,?)",
                               ("marketing", None, "send_email", json.dumps(payload, ensure_ascii=False),
                                f"Campagne « {c['name']} » (#{cid}) — base légale : "
                                + ("consentement" if p["basis"] == "consent" else "intérêt légitime"), stamp)).lastrowid
            conn.execute("INSERT INTO marketing_campaign_recipients(campaign_id,contact_id,email,basis,approval_id,created_at) "
                         "VALUES (?,?,?,?,?,?)", (cid, p["contact_id"], p["email"], p["basis"], aid, stamp))
        _event(conn, cid, "prepared", "proprietaire",
               f"{len(people)} demandes d'envoi créées ; {len(found['excluded'])} contacts écartés")
    _tx(db, go)
    db.log("marketing", "approval", f"Campagne #{cid} : {len(people)} emails en attente de validation")
    return campaign(db, cid)


def _pending(db, cid):
    return [r["approval_id"] for r in db.conn.execute(
        "SELECT r.approval_id FROM marketing_campaign_recipients r JOIN approvals a ON a.id=r.approval_id "
        "WHERE r.campaign_id=? AND a.status='pending' ORDER BY r.id", (cid,))]


def send_batch(cfg, db, cid, confirm):
    """Décision humaine explicite, par lots : valide les demandes en attente de la campagne (chacune passe par
    approvals.decide, donc par toutes ses gardes). Renvoie le bilan du lot."""
    if confirm is not True:
        raise ValueError("Confirmation explicite requise")
    from . import approvals
    c = _row(db, cid)
    if c["state"] != "prepared":
        raise Conflict("Campagne non préparée ou annulée")
    done = {"validated": 0, "blocked": []}
    for aid in _pending(db, cid)[:BATCH]:
        try:
            approvals.decide(cfg, db, aid, True, note=f"campagne #{cid}")
            done["validated"] += 1
        except (approvals.NotReady, approvals.LegalBlocked, approvals.AuthorizationDenied, ValueError) as exc:
            done["blocked"].append({"approval_id": aid, "error": str(exc)[:200]})
    done["remaining"] = len(_pending(db, cid))
    return done


def cancel(cfg, db, cid, revision, confirm):
    """Annule la campagne : brouillon abandonné, ou demandes encore en attente refusées (les emails partis restent)."""
    if confirm is not True:
        raise ValueError("Confirmation explicite requise")
    from . import approvals
    c = _row(db, cid, revision)
    if c["state"] == "cancelled":
        raise Conflict("Campagne déjà annulée")
    refused = 0
    for aid in _pending(db, cid):
        approvals.decide(cfg, db, aid, False, note=f"campagne #{cid} annulée")
        refused += 1

    def go(conn):
        cur = conn.execute("UPDATE marketing_campaigns SET state='cancelled',revision=revision+1,updated_at=? "
                           "WHERE id=? AND revision=?", (iso(), cid, revision))
        if cur.rowcount != 1:
            raise Conflict("Campagne modifiée entre-temps : recharger")
        _event(conn, cid, "cancelled", "proprietaire", f"{refused} envois en attente refusés")
    _tx(db, go)
    return campaign(db, cid)


def campaign(db, cid):
    c = _row(db, cid)
    recipients = []
    counts = {"sent": 0, "pending": 0, "refused": 0, "failed": 0, "uncertain": 0, "bounced": 0, "opposed_since": 0, "replies": 0}
    from .business.suppression import host_blocked
    for r in db.conn.execute("SELECT r.*,a.status,a.decided_at FROM marketing_campaign_recipients r JOIN approvals a "
                             "ON a.id=r.approval_id WHERE r.campaign_id=? ORDER BY r.id", (cid,)):
        r = dict(r)
        state = {"executed": "sent", "pending": "pending", "review": "pending", "processing": "pending",
                 "rejected": "refused", "error": "failed", "uncertain": "uncertain", "bounced": "bounced"}.get(r["status"], r["status"])
        counts[state] = counts.get(state, 0) + 1
        try:
            r["opposed"] = host_blocked(db.conn, r["email"])
        except ValueError:
            r["opposed"] = True
        counts["opposed_since"] += int(r["opposed"])
        r["replied"] = bool(state in ("sent", "bounced") and r["decided_at"] and db.conn.execute(
            "SELECT 1 FROM inbox WHERE lower(from_addr)=? AND received_at>? LIMIT 1", (r["email"], r["decided_at"])).fetchone())
        counts["replies"] += int(r["replied"])
        recipients.append({**r, "state": state})
    c["recipients"] = recipients
    c["counts"] = counts
    c["task"] = dict(db.task(c["task_id"])) if c["task_id"] and db.task(c["task_id"]) else None
    if c["task"]:
        c["task"] = {"id": c["task"]["id"], "status": c["task"]["status"]}
    c["events"] = [dict(e) for e in db.conn.execute("SELECT event,actor,detail,created_at FROM marketing_campaign_events "
                                                     "WHERE campaign_id=? ORDER BY id", (cid,))]
    if c["state"] == "draft":
        found = audience(db, c["tag"])
        c["audience"] = {"eligible": found["eligible"], "excluded": found["excluded"]}
    return c


def board(db):
    ids = [r[0] for r in db.conn.execute("SELECT id FROM marketing_campaigns ORDER BY id DESC LIMIT 50")]
    _crm(db)
    tags = [r[0] for r in db.conn.execute("SELECT tag FROM crm_tags GROUP BY tag ORDER BY tag LIMIT 200")]
    return {"mode": "owner", "campaigns": [campaign(db, i) for i in ids], "tags": tags}
