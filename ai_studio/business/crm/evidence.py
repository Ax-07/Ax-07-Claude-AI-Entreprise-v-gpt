"""Local evidence and references. No authorization, filesystem access or transport."""
import json
import re
from datetime import date, timedelta
from .store import clean, Conflict
from ...db import iso

DDL=(
    """CREATE TABLE IF NOT EXISTS crm_legal_evidence (
       id INTEGER PRIMARY KEY, contact_id INTEGER NOT NULL REFERENCES crm_contacts(id),
       purpose TEXT NOT NULL, channel TEXT NOT NULL, basis TEXT NOT NULL,
       evidence_ref TEXT NOT NULL, recorded_at TEXT NOT NULL, review_on TEXT NOT NULL,
       event TEXT NOT NULL CHECK(event IN ('record','withdraw')), prior_id INTEGER REFERENCES crm_legal_evidence(id))""",
    "CREATE INDEX IF NOT EXISTS crm_legal_contact_idx ON crm_legal_evidence(contact_id,id)",
    "CREATE TRIGGER IF NOT EXISTS crm_legal_no_update BEFORE UPDATE ON crm_legal_evidence BEGIN SELECT RAISE(ABORT,'Immutable evidence'); END",
    "CREATE TRIGGER IF NOT EXISTS crm_legal_no_delete BEFORE DELETE ON crm_legal_evidence BEGIN SELECT RAISE(ABORT,'Immutable evidence'); END",
    "CREATE TRIGGER IF NOT EXISTS crm_legal_no_replace BEFORE INSERT ON crm_legal_evidence WHEN EXISTS(SELECT 1 FROM crm_legal_evidence WHERE id=NEW.id) BEGIN SELECT RAISE(ABORT,'Immutable evidence'); END",
)

def install(conn):
    if not conn.in_transaction: raise RuntimeError("Transactional migration required")
    for sql in DDL: conn.execute(sql)

def record(crm,cid,revision,*,purpose,channel,basis,evidence_ref,review_on):
    purpose=clean(purpose,120,True)
    evidence_ref=clean(evidence_ref,300,True)
    if channel not in ("email","telephone","contract") or basis not in ("consent","legitimate_interest","contract","legal_obligation"):
        raise ValueError("Invalid purpose basis or channel")
    if not isinstance(review_on,str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}",review_on):
        raise ValueError("Invalid review date")
    deadline=date.fromisoformat(review_on)
    today=date.today()
    if not today<=deadline<=today+timedelta(days=1096): raise ValueError("Review date outside local policy")
    with crm.transaction():
        before=crm._active(cid,revision)
        eid=crm.conn.execute("INSERT INTO crm_legal_evidence(contact_id,purpose,channel,basis,evidence_ref,recorded_at,review_on,event) VALUES (?,?,?,?,?,?,?,'record')",
                             (cid,purpose,channel,basis,evidence_ref,iso(),review_on)).lastrowid
        crm.conn.execute("UPDATE crm_contacts SET revision=revision+1 WHERE id=?",(cid,))
        crm._history("contact",cid,revision+1,"legal_evidence",before,{"evidence_id":eid})
        return eid

def withdraw(crm,cid,revision,eid):
    if type(eid) is not int: raise ValueError("Invalid evidence identity")
    with crm.transaction():
        before=crm._active(cid,revision)
        r=crm.conn.execute("SELECT * FROM crm_legal_evidence WHERE id=? AND contact_id=? AND event='record'",(eid,cid)).fetchone()
        if not r or crm.conn.execute("SELECT 1 FROM crm_legal_evidence WHERE prior_id=?",(eid,)).fetchone():
            raise Conflict("Unknown or withdrawn evidence")
        new=crm.conn.execute("INSERT INTO crm_legal_evidence(contact_id,purpose,channel,basis,evidence_ref,recorded_at,review_on,event,prior_id) VALUES (?,?,?,?,?,?,?,'withdraw',?)",
            (cid,r["purpose"],r["channel"],r["basis"],r["evidence_ref"],iso(),r["review_on"],eid)).lastrowid
        # Conservative: withdrawal blocks commercial email, not just this individual declaration.
        crm._suppress(before["email"])
        crm.conn.execute("UPDATE crm_contacts SET revision=revision+1 WHERE id=?",(cid,))
        crm._history("contact",cid,revision+1,"legal_withdrawal",before,{"evidence_id":new})
        return new

def listing(crm,cid):
    crm._snapshot(cid) if type(cid) is int else _invalid()
    return [dict(r) for r in crm.conn.execute("SELECT * FROM crm_legal_evidence WHERE contact_id=? ORDER BY id",(cid,))]

def _invalid(): raise ValueError("Invalid identity")

def review_queue(crm, today=None):
    today=today or date.today().isoformat()
    return [dict(r) for r in crm.conn.execute("SELECT id,contact_id,purpose,channel,review_on FROM crm_legal_evidence e WHERE event='record' AND review_on<=? AND NOT EXISTS(SELECT 1 FROM crm_legal_evidence w WHERE w.prior_id=e.id) ORDER BY review_on,id LIMIT 200",(today,))]

def references(crm,cid):
    if type(cid) is not int: raise ValueError("Invalid identity")
    email=crm._snapshot(cid)["email"]
    # Only exact canonical identities in the same DB; never load attachments, paths, bodies or secrets.
    group="""WITH RECURSIVE identities(email) AS (SELECT ? UNION SELECT e.peer FROM crm_identity_edges e JOIN identities i ON i.email=e.email UNION SELECT e.email FROM crm_identity_edges e JOIN identities i ON i.email=e.peer) """
    with crm.transaction():
        emails={r[0] for r in crm.conn.execute(group+"SELECT email FROM identities",(email,))}
        messages=[dict(r) for r in crm.conn.execute(group+"SELECT id,received_at,recorded_at,status FROM inbox WHERE lower(trim(from_addr)) IN (SELECT email FROM identities) ORDER BY id DESC LIMIT 200",(email,))]
        documents=[]
        # Payloads are untrusted; only executed email attachment references with a valid digest.
        for r in crm.conn.execute("SELECT id,payload,decided_at FROM approvals WHERE action='send_email' AND status='executed' ORDER BY id DESC"):
            try: p=json.loads(r["payload"])
            except (ValueError,TypeError): continue
            if not isinstance(p,dict): continue
            recipient=p.get("to")
            digest=p.get("attachment_sha256")
            if isinstance(recipient,str) and recipient.strip().lower() in emails and p.get("attachment") and isinstance(digest,str) and re.fullmatch(r"[0-9a-f]{64}",digest):
                documents.append({"approval_id":r["id"],"sha256":digest,"decided_at":r["decided_at"]})
                if len(documents)==200: break
    return {"messages":messages,"documents":documents,"limit":200}
