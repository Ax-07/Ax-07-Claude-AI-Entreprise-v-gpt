"""Conservative local review policy; never deletes, authorizes or schedules an external action."""
from datetime import date,timedelta
from .store import clean, Conflict
from .evidence import GROUP, group_ids
from ...db import iso

POLICY_VERSION=1
# Review intervals, not a legal determination or an instruction to erase.
POLICY={"prospection":365,"relation_contractuelle":365,"preuve_opposition":1095,
        "document_contractuel":365,"piece_financiere":365,"preuve_base_legale":365}
DDL=(
    """CREATE TABLE IF NOT EXISTS crm_retention_reviews (
        id INTEGER PRIMARY KEY, contact_id INTEGER NOT NULL REFERENCES crm_contacts(id),
        category TEXT NOT NULL, policy_version INTEGER NOT NULL, decision TEXT NOT NULL,
        reason TEXT NOT NULL, recorded_at TEXT NOT NULL, next_review_on TEXT NOT NULL)""",
    "CREATE INDEX IF NOT EXISTS crm_retention_lookup ON crm_retention_reviews(contact_id,category,id)",
    "CREATE TRIGGER IF NOT EXISTS crm_retention_no_update BEFORE UPDATE ON crm_retention_reviews BEGIN SELECT RAISE(ABORT,'Immutable review'); END",
    "CREATE TRIGGER IF NOT EXISTS crm_retention_no_delete BEFORE DELETE ON crm_retention_reviews BEGIN SELECT RAISE(ABORT,'Immutable review'); END",
    "CREATE TRIGGER IF NOT EXISTS crm_retention_no_replace BEFORE INSERT ON crm_retention_reviews WHEN EXISTS(SELECT 1 FROM crm_retention_reviews WHERE id=NEW.id) BEGIN SELECT RAISE(ABORT,'Immutable review'); END",
)
def install(conn):
    if not conn.in_transaction: raise RuntimeError("Transactional migration required")
    for sql in DDL: conn.execute(sql)

def decide(crm,cid,revision,category,decision,reason):
    if not isinstance(category,str) or category not in POLICY or decision not in ("conserver","restreindre","soumettre_revue"):
        raise ValueError("Invalid review decision")
    reason=clean(reason,500,True)
    with crm.transaction():
        before=crm._active(cid,revision)
        # A later review never revokes an existing commercial STOP, even after a merge.
        previous=crm.conn.execute(GROUP+"SELECT id,decision FROM crm_retention_reviews WHERE contact_id IN (SELECT id FROM linked) AND category=? ORDER BY id DESC LIMIT 1",(cid,category)).fetchone()
        if previous and previous["decision"]=="restreindre" and decision=="conserver":
            raise Conflict("Restriction conservée : soumettre à revue avant toute décision de conservation")
        deadline=(date.today()+timedelta(days=POLICY[category])).isoformat()
        rid=crm.conn.execute("INSERT INTO crm_retention_reviews(contact_id,category,policy_version,decision,reason,recorded_at,next_review_on) VALUES (?,?,?,?,?,?,?)",
             (cid,category,POLICY_VERSION,decision,reason,iso(),deadline)).lastrowid
        if decision=="restreindre":
            crm._suppress(before["email"])
        crm.conn.execute("UPDATE crm_contacts SET revision=revision+1 WHERE id=?",(cid,))
        crm._history("contact",cid,revision+1,"retention_review",before,{"review_id":rid,"previous_review_id":previous["id"] if previous else None,"effective_email_stop":crm.is_suppressed(before["email"])})
        return {"id":rid,"next_review_on":deadline,"revision":revision+1,"effective_email_stop":crm.is_suppressed(before["email"])}

def listing(crm,cid):
    group_ids(crm,cid)
    return [dict(r) for r in crm.conn.execute(GROUP+"SELECT * FROM crm_retention_reviews WHERE contact_id IN (SELECT id FROM linked) ORDER BY id",(cid,))]

def dossier(crm,cid):
    from . import evidence
    # Export in local memory, no filesystem/network. Includes original IDs and provenance;
    # explicitly not importable as authority or a new proof.
    group_ids(crm,cid)
    ids=sorted(group_ids(crm,cid))
    return {"policy_version":POLICY_VERSION,"review_intervals_days":dict(POLICY),
            "contacts":[crm._snapshot(i) for i in ids],
            "history":[h for i in ids for h in crm.history(i)],
            "legal_evidence":evidence.listing(crm,cid),"retention_reviews":listing(crm,cid),
            "references":evidence.references(crm,cid),"authorization":False}

def due(crm,today=None):
    today=today or date.today().isoformat()
    return [dict(r) for r in crm.conn.execute(
        "SELECT id,contact_id,category,decision,next_review_on FROM crm_retention_reviews r "
        "WHERE next_review_on<=? AND NOT EXISTS(SELECT 1 FROM crm_retention_reviews n "
        "WHERE n.contact_id=r.contact_id AND n.category=r.category AND n.id>r.id) "
        "ORDER BY next_review_on,id LIMIT 200",(today,))]
