"""Fictitious textual deliverables reviewed by the existing quality service.
No workspace paths, transport, executable content, mission mutation or delivery.
"""
import json
import unicodedata
from .crm.store import clean, Conflict
from .pipeline import integer
from .. import quality
from ..db import iso

TABLES=("crm_demo_deliverables","crm_demo_deliverable_decisions")
DDL=(
 """CREATE TABLE IF NOT EXISTS crm_demo_deliverables(
 id INTEGER PRIMARY KEY, order_id INTEGER NOT NULL REFERENCES crm_demo_orders(id),
 seq INTEGER NOT NULL, payload TEXT NOT NULL, digest TEXT NOT NULL, created_at TEXT NOT NULL,
 UNIQUE(order_id,seq))""",
 """CREATE TABLE IF NOT EXISTS crm_demo_deliverable_decisions(
 id INTEGER PRIMARY KEY, deliverable_id INTEGER NOT NULL UNIQUE REFERENCES crm_demo_deliverables(id),
 digest TEXT NOT NULL, verdict TEXT NOT NULL CHECK(verdict IN ('approve','reject')), reason TEXT NOT NULL, created_at TEXT NOT NULL)""",
)
def install(conn):
    if not conn.in_transaction: raise RuntimeError("Transactional migration required")
    for sql in DDL: conn.execute(sql)
    for table,key,extra in ((TABLES[0],"order_id","seq"),(TABLES[1],"deliverable_id",None)):
        for op in ("UPDATE","DELETE"):
            conn.execute(f"CREATE TRIGGER IF NOT EXISTS {table}_no_{op.lower()} BEFORE {op} ON {table} BEGIN SELECT RAISE(ABORT,'Immutable quality evidence'); END")
        clause=f"{key}=NEW.{key}"+(f" AND {extra}=NEW.{extra}" if extra else "")
        conn.execute(f"CREATE TRIGGER IF NOT EXISTS {table}_no_replace BEFORE INSERT ON {table} WHEN EXISTS(SELECT 1 FROM {table} WHERE id=NEW.id OR ({clause})) BEGIN SELECT RAISE(ABORT,'Immutable quality evidence'); END")

def listing(c,oid):
    return [dict(r) for r in c.conn.execute(
        "SELECT d.id,d.seq,d.digest,d.created_at,v.verdict,v.reason FROM crm_demo_deliverables d LEFT JOIN crm_demo_deliverable_decisions v ON v.deliverable_id=d.id WHERE d.order_id=? ORDER BY d.seq",(oid,))]

def read(c,oid,did):
    from .commercial import fingerprint,check_digest
    c.order(oid)
    r=c.get(TABLES[0],"id",did)
    if r["order_id"]!=oid: raise Conflict("Livrable étranger")
    r["data"]=json.loads(r.pop("payload"))
    check_digest(r["digest"],fingerprint(r["data"]))
    decision=c.conn.execute("SELECT verdict,reason,digest,created_at FROM crm_demo_deliverable_decisions WHERE deliverable_id=?",(did,)).fetchone()
    r["decision"]=dict(decision) if decision else None
    if decision: check_digest(decision["digest"],r["digest"])
    return r

def submit(c,oid,previous,title,text):
    from .commercial import canonical,fingerprint
    title=clean(title,120,True)
    if not isinstance(text,str) or not text.strip() or len(text)>12000 or any(unicodedata.category(x) in {"Cc","Cf"} and x not in "\n\r\t" for x in text):
        raise ValueError("Texte fictif invalide")
    with c.crm.transaction():
        o=c.order(oid)
        if o["mission"]["status"]!="paused": raise Conflict("Mission fictive non en pause")
        rows=listing(c,oid)
        expected=rows[-1]["seq"] if rows else 0
        if integer(previous,0,100)!=expected or expected>=100: raise Conflict("Version de livrable périmée ou limite atteinte")
        if rows and rows[-1]["verdict"] is None: raise Conflict("Décider la version précédente")
        report=quality.check_document("livrable-demo.md",text)
        data={"title":title,"text":text,"order_id":oid,"order_digest":o["digest"],"objective_id":o["objective_id"],"report":report,"authorization":False}
        digest=fingerprint(data)
        did=c.conn.execute("INSERT INTO crm_demo_deliverables(order_id,seq,payload,digest,created_at) VALUES (?,?,?,?,?)",
                           (oid,expected+1,canonical(data),digest,iso())).lastrowid
        c.event("order",oid,expected+1,"deliverable_submitted",digest)
        return read(c,oid,did)

def decide(c,oid,did,digest,verdict,reason,confirm):
    from .commercial import confirmed,check_digest
    confirmed(confirm);reason=clean(reason,500,True)
    if verdict not in ("approve","reject"): raise ValueError("Décision qualité invalide")
    with c.crm.transaction():
        o=c.order(oid);r=read(c,oid,did)
        check_digest(digest,r["digest"])
        rows=listing(c,oid)
        if o["mission"]["status"]!="paused" or rows[-1]["id"]!=did or r["decision"] is not None: raise Conflict("Décision périmée")
        # Re-evaluate the exact content using the common quality service, not a client report.
        current=quality.check_document("livrable-demo.md",r["data"]["text"])
        if verdict=="approve" and (r["data"]["report"]["errors"] or current["errors"]): raise Conflict("Erreurs qualité bloquantes")
        c.conn.execute("INSERT INTO crm_demo_deliverable_decisions(deliverable_id,digest,verdict,reason,created_at) VALUES (?,?,?,?,?)",
                       (did,digest,verdict,reason,iso()))
        c.event("order",oid,r["seq"],"deliverable_"+verdict,digest)
        return read(c,oid,did)
