"""Essential local demo support. No delivery transport, notification or agent."""
import re
from .billing import Billing, components, invoice_lines
from .commercial import confirmed, check_digest, fingerprint
from .crm import Conflict
from .crm.store import clean
from .pipeline import integer
from . import deliverable_review, support_revisions
from ..db import iso

TABLES=("crm_support_deliveries","crm_support_feedback","crm_support_tickets","crm_support_ticket_events")
DDL=(
    """CREATE TABLE IF NOT EXISTS crm_support_deliveries(
       id INTEGER PRIMARY KEY,order_id INTEGER NOT NULL UNIQUE REFERENCES crm_demo_orders(id),
       order_digest TEXT NOT NULL,deliverable_id INTEGER NOT NULL REFERENCES crm_demo_deliverables(id),
       deliverable_digest TEXT NOT NULL,created_at TEXT NOT NULL,digest TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS crm_support_feedback(
       id INTEGER PRIMARY KEY,delivery_id INTEGER NOT NULL UNIQUE REFERENCES crm_support_deliveries(id),
       delivery_digest TEXT NOT NULL,satisfied INTEGER NOT NULL CHECK(satisfied IN (0,1)),
       note TEXT NOT NULL,created_at TEXT NOT NULL,digest TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS crm_support_tickets(
       id INTEGER PRIMARY KEY,order_id INTEGER NOT NULL REFERENCES crm_demo_orders(id),
       request_key TEXT NOT NULL UNIQUE,feedback_id INTEGER UNIQUE REFERENCES crm_support_feedback(id),
       title TEXT NOT NULL,created_at TEXT NOT NULL,digest TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS crm_support_ticket_events(
       id INTEGER PRIMARY KEY,ticket_id INTEGER NOT NULL REFERENCES crm_support_tickets(id),
       revision INTEGER NOT NULL CHECK(revision BETWEEN 2 AND 101),
       state TEXT NOT NULL CHECK(state IN ('open','in_progress','resolved','closed')),
       previous_digest TEXT NOT NULL,reason TEXT NOT NULL,created_at TEXT NOT NULL,digest TEXT NOT NULL,
       UNIQUE(ticket_id,revision))""",
    "CREATE INDEX IF NOT EXISTS crm_support_ticket_order ON crm_support_tickets(order_id,id)",
)
TRANSITIONS={"open":("in_progress",),"in_progress":("resolved",),"resolved":("closed","open"),"closed":("open",)}

def record_digest(row):
    return fingerprint({k:v for k,v in row.items() if k not in ("id","digest")})

class Support:
    def __init__(self,db,crm):
        self.b=Billing(db,crm)
        self.c=self.b.c
        self.crm=crm
        self.conn=crm.conn
        with crm.transaction():
            for sql in DDL: self.conn.execute(sql)
            for table,condition in zip(TABLES,(
                "order_id=NEW.order_id",
                "delivery_id=NEW.delivery_id",
                "request_key=NEW.request_key OR (NEW.feedback_id IS NOT NULL AND feedback_id=NEW.feedback_id)",
                "(ticket_id=NEW.ticket_id AND revision=NEW.revision)")):
                for op in ("UPDATE","DELETE"):
                    self.conn.execute(f"CREATE TRIGGER IF NOT EXISTS {table}_no_{op.lower()} BEFORE {op} ON {table} BEGIN SELECT RAISE(ABORT,'Immutable support evidence'); END")
                self.conn.execute(f"CREATE TRIGGER IF NOT EXISTS {table}_no_replace BEFORE INSERT ON {table} WHEN EXISTS(SELECT 1 FROM {table} WHERE id=NEW.id OR {condition}) BEGIN SELECT RAISE(ABORT,'Immutable support identity'); END")
            self.conn.execute("INSERT OR IGNORE INTO crm_schema_features VALUES ('support-i-essential',1)")
            support_revisions.install(self.conn)
            self.conn.execute("INSERT OR IGNORE INTO crm_schema_features VALUES ('support-i-revisions',1)")

    def _insert(self,table,data):
        # Internal table names/keys only, never HTTP identifiers.
        data={**data,"created_at":iso()}
        data["digest"]=record_digest(data)
        keys=",".join(data)
        values=",".join("?" for _ in data)
        ident=self.conn.execute(f"INSERT INTO {table}({keys}) VALUES ({values})",tuple(data.values())).lastrowid
        return {"id":ident,**data}

    def _read(self,table,ident):
        row=self.c.get(table,"id",ident)
        check_digest(row["digest"],record_digest(row))
        return row

    def _paid(self,order):
        # Reuse E's exact-cent components and balances under the same lock as
        # the delivery proof. No payment state, new receipt or ledger is written.
        plan=self.conn.execute("SELECT id FROM crm_billing_plans WHERE order_id=?",(order["id"],)).fetchone()
        if not plan: raise Conflict("Plan de facturation fictif requis")
        docs=self.b.plan_docs(plan["id"])
        main=[d for d in docs if d["kind"]!="credit"]
        expected=components(invoice_lines(self.c.quote(order["quote_id"])["version"]["data"]))
        actual=[0]*len(expected)
        if not main: raise Conflict("Facture fictive requise")
        for d in main:
            if d["state"]!="issued": raise Conflict("Toutes les factures doivent être émises")
            values=components(d["version"]["data"]["lines"])
            if len(values)!=len(expected): raise Conflict("Plan non réconcilié")
            actual=[a+b for a,b in zip(actual,values)]
            balance=self.b.balance(d["id"])
            if balance["due_cents"] or balance["refund_due_cents"]:
                raise Conflict("Règlement fictif non soldé")
            if any(i["state"] not in ("succeeded","failed","rejected") for i in self.b.intents(d["id"])):
                raise Conflict("Intention de règlement non terminale")
        if actual!=expected: raise Conflict("Plan non réconcilié")

    def _delivery(self,ident):
        row=self._read(TABLES[0],ident)
        order=self.c.order(row["order_id"])
        check_digest(row["order_digest"],order["digest"])
        review=deliverable_review.read(self.c,order["id"],row["deliverable_id"])
        check_digest(row["deliverable_digest"],review["digest"])
        if not review["decision"] or review["decision"]["verdict"]!="approve":
            raise Conflict("Preuve qualité absente")
        return row

    def deliver(self,order_id,order_digest,deliverable_id,deliverable_digest,confirm):
        confirmed(confirm)
        integer(deliverable_id)
        with self.crm.transaction():
            order=self.c.order(order_id)
            check_digest(order_digest,order["digest"])
            prior=self.conn.execute("SELECT id FROM crm_support_deliveries WHERE order_id=?",(order_id,)).fetchone()
            if prior:
                row=self._delivery(prior["id"])
                if row["deliverable_id"]!=deliverable_id: raise Conflict("Commande déjà livrée dans cette simulation")
                check_digest(deliverable_digest,row["deliverable_digest"])
                return row
            if order["mission"]["status"]!="paused": raise Conflict("Mission fictive en pause requise")
            reviews=deliverable_review.listing(self.c,order_id)
            if not reviews or reviews[-1]["id"]!=deliverable_id:
                raise Conflict("Dernière version du livrable requise")
            review=deliverable_review.read(self.c,order_id,deliverable_id)
            check_digest(deliverable_digest,review["digest"])
            if not review["decision"] or review["decision"]["verdict"]!="approve":
                raise Conflict("Livrable non approuvé")
            self._paid(order)
            return self._insert(TABLES[0],{"order_id":order_id,"order_digest":order_digest,
                                "deliverable_id":deliverable_id,"deliverable_digest":deliverable_digest})

    def _feedback(self,ident):
        row=self._read(TABLES[1],ident)
        delivery=self._delivery(row["delivery_id"])
        check_digest(row["delivery_digest"],delivery["digest"])
        return row

    def feedback(self,delivery_id,digest,satisfied,note,confirm):
        confirmed(confirm)
        if type(satisfied) is not bool: raise ValueError("Satisfaction fictive booléenne requise")
        note=clean(note,800,True)
        with self.crm.transaction():
            delivery=self._delivery(delivery_id)
            check_digest(digest,delivery["digest"])
            prior=self.conn.execute("SELECT id FROM crm_support_feedback WHERE delivery_id=?",(delivery_id,)).fetchone()
            if prior:
                row=self._feedback(prior["id"])
                if row["satisfied"]!=int(satisfied) or row["note"]!=note: raise Conflict("Retour déjà figé")
                return row
            if self.conn.execute("SELECT 1 FROM crm_support_revisions WHERE order_id=?",(delivery["order_id"],)).fetchone():
                raise Conflict("Retour initial périmé, utiliser la révision courante")
            row=self._insert(TABLES[1],{"delivery_id":delivery_id,"delivery_digest":digest,
                                        "satisfied":int(satisfied),"note":note})
            if not satisfied:
                self._create_ticket(delivery["order_id"],"feedback-"+str(row["id"]),"Insatisfaction fictive",row["id"])
            return row

    def _ticket(self,ident):
        row=self._read(TABLES[2],ident)
        self.c.order(row["order_id"])
        if row["feedback_id"] is not None:
            feedback=self._feedback(row["feedback_id"])
            delivery=self._delivery(feedback["delivery_id"])
            if feedback["satisfied"] or delivery["order_id"]!=row["order_id"]: raise Conflict("Ancre retour divergente")
        state="open";revision=1;digest=row["digest"];history=[]
        for raw in self.conn.execute("SELECT * FROM crm_support_ticket_events WHERE ticket_id=? ORDER BY revision",(ident,)):
            event=dict(raw)
            check_digest(event["digest"],record_digest(event))
            if event["revision"]!=revision+1 or event["previous_digest"]!=digest or event["state"] not in TRANSITIONS[state]:
                raise Conflict("Historique ticket divergent")
            state=event["state"];revision=event["revision"];digest=event["digest"];history.append(event)
        return {**row,"state":state,"revision":revision,"current_digest":digest,"history":history}

    def _create_ticket(self,order_id,key,title,feedback_id=None):
        self.c.order(order_id)
        prior=self.conn.execute("SELECT id FROM crm_support_tickets WHERE request_key=?",(key,)).fetchone()
        if prior:
            row=self._ticket(prior["id"])
            if (row["order_id"],row["title"],row["feedback_id"])!=(order_id,title,feedback_id): raise Conflict("Rejeu ticket incompatible")
            return row
        if self.conn.execute("SELECT COUNT(*) FROM crm_support_tickets WHERE order_id=?",(order_id,)).fetchone()[0]>=100:
            raise Conflict("Limite de tickets par commande atteinte")
        row=self._insert(TABLES[2],{"order_id":order_id,"request_key":key,"feedback_id":feedback_id,"title":title})
        return self._ticket(row["id"])

    def create_ticket(self,order_id,order_digest,key,title,confirm):
        confirmed(confirm)
        title=clean(title,160,True)
        if not isinstance(key,str) or not re.fullmatch(r"manual-[A-Za-z0-9_-]{1,80}",key):
            raise ValueError("Clé ticket fictif invalide")
        with self.crm.transaction():
            check_digest(order_digest,self.c.order(order_id)["digest"])
            return self._create_ticket(order_id,key,title)

    def transition(self,ident,revision,digest,state,reason,confirm):
        confirmed(confirm)
        integer(revision,1,100)
        reason=clean(reason,500,True)
        with self.crm.transaction():
            row=self._ticket(ident)
            if row["revision"]!=revision: raise Conflict("Révision ticket périmée")
            check_digest(digest,row["current_digest"])
            if state not in TRANSITIONS[row["state"]]: raise Conflict("Transition ticket interdite")
            self._insert(TABLES[3],{"ticket_id":ident,"revision":revision+1,"state":state,
                                  "previous_digest":digest,"reason":reason})
            return self._ticket(ident)

    def revise(self,oid,revision,digest,kind,data,confirm):
        return support_revisions.revise(self,oid,revision,digest,kind,data,confirm)

    def board(self,after=0,limit=25):
        integer(after,0);integer(limit,1,25)
        with self.crm.transaction():
            ids=[r[0] for r in self.conn.execute("SELECT id FROM crm_demo_orders WHERE id>? ORDER BY id LIMIT ?",(after,limit+1))]
            out=[]
            for oid in ids[:limit]:
                order=self.c.order(oid)
                latest=deliverable_review.listing(self.c,oid)
                candidate=None
                if latest:
                    review=deliverable_review.read(self.c,oid,latest[-1]["id"])
                    if review["decision"] and review["decision"]["verdict"]=="approve":
                        candidate={"id":review["id"],"digest":review["digest"],"seq":review["seq"]}
                row=self.conn.execute("SELECT id FROM crm_support_deliveries WHERE order_id=?",(oid,)).fetchone()
                delivery=self._delivery(row["id"]) if row else None
                row=self.conn.execute("SELECT id FROM crm_support_feedback WHERE delivery_id=?",(delivery["id"],)).fetchone() if delivery else None
                feedback=self._feedback(row["id"]) if row else None
                tickets=[self._ticket(r[0]) for r in self.conn.execute("SELECT id FROM crm_support_tickets WHERE order_id=? ORDER BY id",(oid,))]
                if feedback and not feedback["satisfied"] and sum(t["feedback_id"]==feedback["id"] for t in tickets)!=1:
                    raise Conflict("Ticket de retour absent ou divergent")
                out.append({"id":oid,"number":order["number"],"digest":order["digest"],"candidate":candidate,
                            "delivery":delivery,"feedback":feedback,"tickets":tickets,
                            "current":support_revisions.state(self,oid)})
            return {"mode":"demo","authorization":False,"orders":out,"after":after,
                    "next_after":ids[limit-1] if len(ids)>limit else None}
