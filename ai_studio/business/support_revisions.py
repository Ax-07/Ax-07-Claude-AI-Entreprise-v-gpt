"""Append-only simulated redelivery and feedback amendments; no external effects."""
import json
from .commercial import canonical, confirmed, check_digest
from .crm import Conflict
from .crm.store import clean
from .pipeline import integer
from . import deliverable_review

TABLE="crm_support_revisions"
DDL="""CREATE TABLE IF NOT EXISTS crm_support_revisions(
 id INTEGER PRIMARY KEY,order_id INTEGER NOT NULL REFERENCES crm_demo_orders(id),
 revision INTEGER NOT NULL CHECK(revision BETWEEN 1 AND 100),
 kind TEXT NOT NULL CHECK(kind IN ('redelivery','feedback')),
 previous_digest TEXT NOT NULL,payload TEXT NOT NULL,created_at TEXT NOT NULL,digest TEXT NOT NULL,
 UNIQUE(order_id,revision))"""

def install(conn):
    if not conn.in_transaction: raise RuntimeError("Transactional support schema required")
    conn.execute(DDL)
    for op in ("UPDATE","DELETE"):
        conn.execute(f"CREATE TRIGGER IF NOT EXISTS {TABLE}_no_{op.lower()} BEFORE {op} ON {TABLE} BEGIN SELECT RAISE(ABORT,'Immutable support amendment'); END")
    conn.execute(f"CREATE TRIGGER IF NOT EXISTS {TABLE}_no_replace BEFORE INSERT ON {TABLE} WHEN EXISTS(SELECT 1 FROM {TABLE} WHERE id=NEW.id OR (order_id=NEW.order_id AND revision=NEW.revision)) BEGIN SELECT RAISE(ABORT,'Immutable support amendment identity'); END")

def state(s,oid):
    order=s.c.order(oid)
    row=s.conn.execute("SELECT id FROM crm_support_deliveries WHERE order_id=?",(oid,)).fetchone()
    events=list(s.conn.execute("SELECT id FROM "+TABLE+" WHERE order_id=? ORDER BY revision",(oid,)))
    if not row:
        if events: raise Conflict("Amendement sans livraison initiale")
        return {"revision":0,"digest":None,"delivery":None,"feedback":None,"history":[]}
    root=s._delivery(row["id"])
    row=s.conn.execute("SELECT id FROM crm_support_feedback WHERE delivery_id=?",(root["id"],)).fetchone()
    feedback=s._feedback(row["id"]) if row else None
    delivery=root;digest=feedback["digest"] if feedback else root["digest"]
    revision=0;history=[]
    for raw in events:
        event=s._read(TABLE,raw["id"])
        if event["revision"]!=revision+1 or event["previous_digest"]!=digest: raise Conflict("Chaîne support divergente")
        data=json.loads(event["payload"])
        if event["kind"]=="redelivery":
            if set(data)!={"deliverable_id","deliverable_digest","reason"}: raise Conflict("Preuve redélivrance invalide")
            review=deliverable_review.read(s.c,oid,data["deliverable_id"])
            check_digest(data["deliverable_digest"],review["digest"])
            prior=deliverable_review.read(s.c,oid,delivery["deliverable_id"])
            if review["seq"]<=prior["seq"] or not review["decision"] or review["decision"]["verdict"]!="approve":
                raise Conflict("Redélivrance non approuvée ou non progressive")
            delivery={**data,"digest":event["digest"],"created_at":event["created_at"],"revision":event["revision"]}
            feedback=None
        elif event["kind"]=="feedback":
            if set(data)!={"delivery_digest","satisfied","note","reason"} or type(data["satisfied"]) is not bool:
                raise Conflict("Preuve retour invalide")
            check_digest(data["delivery_digest"],delivery["digest"])
            key="revision-feedback-"+str(event["id"])
            ticket=s.conn.execute("SELECT order_id,feedback_id FROM crm_support_tickets WHERE request_key=?",(key,)).fetchone()
            if data["satisfied"]:
                if ticket: raise Conflict("Ticket inattendu pour retour satisfait")
            elif not ticket or ticket["order_id"]!=oid or ticket["feedback_id"] is not None:
                raise Conflict("Ticket de retour révisé absent ou divergent")
            feedback={**data,"digest":event["digest"],"created_at":event["created_at"],"revision":event["revision"]}
        else: raise Conflict("Type amendement inconnu")
        revision=event["revision"];digest=event["digest"]
        history.append({**event,"payload":data})
    return {"revision":revision,"digest":digest,"delivery":delivery,"feedback":feedback,"history":history}

def revise(s,oid,revision,digest,kind,data,confirm):
    confirmed(confirm);integer(revision,0,99)
    if not isinstance(data,dict): raise ValueError("Amendement invalide")
    with s.crm.transaction():
        order=s.c.order(oid);current=state(s,oid)
        if current["delivery"] is None or current["revision"]!=revision: raise Conflict("Révision support périmée ou livraison absente")
        check_digest(digest,current["digest"])
        if kind=="redelivery":
            if set(data)!={"deliverable_id","deliverable_digest","reason"}: raise ValueError("Champs redélivrance invalides")
            reason=clean(data["reason"],500,True)
            did=integer(data["deliverable_id"])
            latest=deliverable_review.listing(s.c,oid)
            if not latest or latest[-1]["id"]!=did or order["mission"]["status"]!="paused": raise Conflict("Dernier livrable et mission en pause requis")
            review=deliverable_review.read(s.c,oid,did)
            prior=deliverable_review.read(s.c,oid,current["delivery"]["deliverable_id"])
            check_digest(data["deliverable_digest"],review["digest"])
            if review["seq"]<=prior["seq"] or not review["decision"] or review["decision"]["verdict"]!="approve":
                raise Conflict("Nouvelle version approuvée requise")
            s._paid(order)
            data={"deliverable_id":did,"deliverable_digest":review["digest"],"reason":reason}
        elif kind=="feedback":
            if set(data)!={"satisfied","note","reason"} or type(data["satisfied"]) is not bool:
                raise ValueError("Champs retour invalides")
            if current["revision"]==0 and current["feedback"] is None: raise Conflict("Retour initial requis")
            data={"delivery_digest":current["delivery"]["digest"],"satisfied":data["satisfied"],"note":clean(data["note"],800,True),"reason":clean(data["reason"],500,True)}
        else: raise ValueError("Amendement inconnu")
        event=s._insert(TABLE,{"order_id":oid,"revision":revision+1,"kind":kind,"previous_digest":digest,"payload":canonical(data)})
        if kind=="feedback" and not data["satisfied"]:
            s._create_ticket(oid,"revision-feedback-"+str(event["id"]),"Insatisfaction fictive révisée")
        return state(s,oid)
