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
    "CREATE UNIQUE INDEX IF NOT EXISTS crm_legal_one_withdrawal ON crm_legal_evidence(prior_id) WHERE event='withdraw'",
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

# Follow actual merge provenance, not arbitrary name matches or a caller-provided identity list.
GROUP="""WITH RECURSIVE linked(id) AS (
 SELECT ? UNION SELECT m.target_id FROM crm_merges m JOIN linked l ON m.source_id=l.id
 UNION SELECT m.source_id FROM crm_merges m JOIN linked l ON m.target_id=l.id
) """
def group_ids(crm,cid):
    if type(cid) is not int: raise ValueError("Invalid identity")
    crm._snapshot(cid)
    return {r[0] for r in crm.conn.execute(GROUP+"SELECT id FROM linked",(cid,))}

def withdraw(crm,cid,revision,eid):
    if type(eid) is not int: raise ValueError("Invalid evidence identity")
    with crm.transaction():
        before=crm._active(cid,revision)
        r=crm.conn.execute(GROUP+"SELECT * FROM crm_legal_evidence WHERE id=? AND contact_id IN (SELECT id FROM linked) AND event='record'",(cid,eid)).fetchone()
        if not r or crm.conn.execute("SELECT 1 FROM crm_legal_evidence WHERE prior_id=?",(eid,)).fetchone():
            raise Conflict("Unknown or withdrawn evidence")
        new=crm.conn.execute("INSERT INTO crm_legal_evidence(contact_id,purpose,channel,basis,evidence_ref,recorded_at,review_on,event,prior_id) VALUES (?,?,?,?,?,?,?,'withdraw',?)",
            (r["contact_id"],r["purpose"],r["channel"],r["basis"],r["evidence_ref"],iso(),r["review_on"],eid)).lastrowid
        # Conservative: withdrawal blocks commercial email, not just this individual declaration.
        crm._suppress(before["email"])
        crm.conn.execute("UPDATE crm_contacts SET revision=revision+1 WHERE id=?",(cid,))
        crm._history("contact",cid,revision+1,"legal_withdrawal",before,{"evidence_id":new})
        return new

def listing(crm,cid):
    if type(cid) is not int: raise ValueError("Invalid identity")
    crm._snapshot(cid)
    return [dict(r) for r in crm.conn.execute(GROUP+"SELECT * FROM crm_legal_evidence WHERE contact_id IN (SELECT id FROM linked) ORDER BY id",(cid,))]


def review_queue(crm, today=None):
    today=today or date.today().isoformat()
    return [dict(r) for r in crm.conn.execute("SELECT id,contact_id,purpose,channel,review_on FROM crm_legal_evidence e WHERE event='record' AND review_on<=? AND NOT EXISTS(SELECT 1 FROM crm_legal_evidence w WHERE w.prior_id=e.id) ORDER BY review_on,id LIMIT 200",(today,))]

def references(crm,cid,*,message_before=None,document_before=None):
    if type(cid) is not int: raise ValueError("Invalid identity")
    for cursor in (message_before,document_before):
        if cursor is not None and (type(cursor) is not int or not 1<=cursor<=9223372036854775807):
            raise ValueError("Invalid reference cursor")
    # Use only actual merged contact identities for access to metadata, not imported bare edges.
    with crm.transaction():
        group_ids(crm,cid)
        emails={r[0] for r in crm.conn.execute(GROUP+"SELECT email FROM crm_contacts WHERE id IN (SELECT id FROM linked)",(cid,))}
        messages=[dict(r) for r in crm.conn.execute(GROUP+"SELECT id,received_at,recorded_at,status FROM inbox WHERE lower(trim(from_addr)) IN (SELECT email FROM crm_contacts WHERE id IN (SELECT id FROM linked)) AND (? IS NULL OR id<?) ORDER BY id DESC LIMIT 201",(cid,message_before,message_before))]
        next_message=messages[199]["id"] if len(messages)>200 else None
        messages=messages[:200]
        documents=[]; scanned=0; last=None
        # Bounded scan, resumable even when a batch contains no matching documents.
        for r in crm.conn.execute("SELECT id,payload,decided_at FROM approvals WHERE action='send_email' AND status='executed' AND (? IS NULL OR id<?) ORDER BY id DESC LIMIT 1000",(document_before,document_before)):
            scanned+=1;last=r["id"]
            try: p=json.loads(r["payload"])
            except (ValueError,TypeError,RecursionError): continue
            if not isinstance(p,dict): continue
            recipient=p.get("to");digest=p.get("attachment_sha256")
            if isinstance(recipient,str) and recipient.strip().lower() in emails and p.get("attachment") and isinstance(digest,str) and re.fullmatch(r"[0-9a-f]{64}",digest):
                documents.append({"approval_id":r["id"],"sha256":digest,"decided_at":r["decided_at"]})
                if len(documents)==200: break
    return {"messages":messages,"documents":documents,"limit":200,
            "next_message_before":next_message,"next_document_before":last if scanned==1000 or len(documents)==200 else None}
