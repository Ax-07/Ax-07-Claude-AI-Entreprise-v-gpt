"""Demo billing and receipts, strictly local. No payment transport or parallel ledger."""
import json
import re
from datetime import date
from .crm.store import Conflict, clean
from .pipeline import integer, day
from .commercial import Commercial, fingerprint, canonical, confirmed, check_digest
from . import billing_pdf
from .. import commerce
from ..db import iso

MAX_CENTS=6_100_000_000_000
TABLES=("crm_billing_plans","crm_billing_documents","crm_billing_versions","crm_billing_intents","crm_billing_events")
DDL=(
 """CREATE TABLE IF NOT EXISTS crm_billing_plans(id INTEGER PRIMARY KEY,order_id INTEGER NOT NULL UNIQUE REFERENCES crm_demo_orders(id),
 request_digest TEXT NOT NULL,created_at TEXT NOT NULL)""",
 """CREATE TABLE IF NOT EXISTS crm_billing_documents(id INTEGER PRIMARY KEY,plan_id INTEGER NOT NULL REFERENCES crm_billing_plans(id),
 kind TEXT NOT NULL CHECK(kind IN ('invoice','deposit','balance','credit')),original_id INTEGER REFERENCES crm_billing_documents(id),
 revision INTEGER NOT NULL,version_id INTEGER,state TEXT NOT NULL CHECK(state IN ('draft','issued')),issue_seq INTEGER UNIQUE,issued_at TEXT)""",
 """CREATE TABLE IF NOT EXISTS crm_billing_versions(id INTEGER PRIMARY KEY,document_id INTEGER NOT NULL REFERENCES crm_billing_documents(id),
 seq INTEGER NOT NULL,payload TEXT NOT NULL,digest TEXT NOT NULL,created_at TEXT NOT NULL,UNIQUE(document_id,seq))""",
 """CREATE TABLE IF NOT EXISTS crm_billing_intents(id INTEGER PRIMARY KEY,document_id INTEGER NOT NULL REFERENCES crm_billing_documents(id),
 request_key TEXT NOT NULL UNIQUE,payload TEXT NOT NULL,digest TEXT NOT NULL,
 revision INTEGER NOT NULL,state TEXT NOT NULL CHECK(state IN ('proposed','authorized','rejected','succeeded','failed')),created_at TEXT NOT NULL)""",
 """CREATE TABLE IF NOT EXISTS crm_billing_events(id INTEGER PRIMARY KEY,intent_id INTEGER NOT NULL REFERENCES crm_billing_intents(id),
 event_key TEXT NOT NULL UNIQUE,payload TEXT NOT NULL,digest TEXT NOT NULL,result TEXT NOT NULL,created_at TEXT NOT NULL)""",
 "CREATE INDEX IF NOT EXISTS crm_billing_doc_plan ON crm_billing_documents(plan_id,id)",
 "CREATE INDEX IF NOT EXISTS crm_billing_intent_doc ON crm_billing_intents(document_id,id)",
)
def amount(v,minimum=0):
    return integer(v,minimum,MAX_CENTS)

def allocate(total,weights):
    """Largest remainder, stable input order, no floating point."""
    amount(total)
    if any(type(w) is not int or w<0 for w in weights) or total>sum(weights): raise ValueError("Allocation invalide")
    if not total: return [0 for _ in weights]
    den=sum(weights);parts=[divmod(total*w,den) for w in weights]
    out=[q for q,_ in parts]
    for i in sorted(range(len(parts)),key=lambda i:(-parts[i][1],i))[:total-sum(out)]: out[i]+=1
    return out

def components(lines):
    return [v for r in lines for v in (r["net_cents"],r["tax_cents"])]

def allocated_lines(lines,values):
    return [{"label":r["label"],"tax_bps":r["tax_bps"],"net_cents":values[i*2],"tax_cents":values[i*2+1]} for i,r in enumerate(lines)]

def totals(lines):
    net=sum(r["net_cents"] for r in lines);tax=sum(r["tax_cents"] for r in lines)
    amount(net+tax)
    return {"lines":lines,"net_cents":net,"tax_cents":tax,"total_cents":net+tax}

def invoice_lines(data):
    lines=[]
    for r in data["lines"]:
        label=r["name"]
        if r.get("variant"): label+=" · "+r["variant"]["name"]
        if r.get("options"): label+=" · "+", ".join(o["name"] for o in r["options"])
        if r.get("promotion"): label+=" · Promotion "+r["promotion"]["code"]
        lines.append({"label":label,"tax_bps":r["tax_bps"],"net_cents":r["net_cents"],"tax_cents":r["tax_cents"]})
    if data["fee_cents"] or data["fee_tax_cents"]:
        lines.append({"label":"Frais","tax_bps":data["fee_tax_bps"],"net_cents":data["fee_cents"],"tax_cents":data["fee_tax_cents"]})
    t=totals(lines)
    if any(t[k]!=data[k] for k in ("net_cents","tax_cents","total_cents")): raise Conflict("Totaux devis divergents")
    return lines

class Billing:
    def __init__(self,db,crm):
        self.c=Commercial(db,crm);self.db=db;self.crm=crm;self.conn=crm.conn
        with crm.transaction():
            if self.conn.execute("SELECT 1 FROM sales WHERE livemode<>0 OR id NOT LIKE 'hq-demo-payment-%'").fetchone():
                raise Conflict("Base de facturation fictive uniquement")
            # This additive exact-cent column is installed only in the isolated demo DB.
            if "amount_cents" not in {r[1] for r in self.conn.execute("PRAGMA table_info(sales)")}:
                self.conn.execute("ALTER TABLE sales ADD COLUMN amount_cents INTEGER")
            for sql in DDL: self.conn.execute(sql)
            for table in TABLES:
                self.conn.execute(f"CREATE TRIGGER IF NOT EXISTS {table}_no_delete BEFORE DELETE ON {table} BEGIN SELECT RAISE(ABORT,'Billing evidence immutable'); END")
                self.conn.execute(f"CREATE TRIGGER IF NOT EXISTS {table}_id_fixed BEFORE UPDATE OF id ON {table} WHEN OLD.id<>NEW.id BEGIN SELECT RAISE(ABORT,'Billing identity immutable'); END")
            for table,key,extra in ((TABLES[0],"order_id",None),(TABLES[1],"issue_seq",None),(TABLES[2],"document_id","seq"),(TABLES[3],"request_key",None),(TABLES[4],"event_key",None)):
                clause=f"{key}=NEW.{key}"+(f" AND {extra}=NEW.{extra}" if extra else "")
                self.conn.execute(f"CREATE TRIGGER IF NOT EXISTS {table}_no_replace BEFORE INSERT ON {table} WHEN EXISTS(SELECT 1 FROM {table} WHERE id=NEW.id OR ({clause})) BEGIN SELECT RAISE(ABORT,'Billing duplicate'); END")
            for table in (TABLES[0],TABLES[2],TABLES[4]):
                self.conn.execute(f"CREATE TRIGGER IF NOT EXISTS {table}_no_update BEFORE UPDATE ON {table} BEGIN SELECT RAISE(ABORT,'Billing version immutable'); END")
            self.conn.execute("CREATE TRIGGER IF NOT EXISTS crm_billing_doc_guard BEFORE UPDATE ON crm_billing_documents WHEN OLD.state='issued' OR NEW.plan_id<>OLD.plan_id OR NEW.kind<>OLD.kind OR NEW.original_id IS NOT OLD.original_id OR NOT EXISTS(SELECT 1 FROM crm_billing_versions WHERE id=NEW.version_id AND document_id=NEW.id) BEGIN SELECT RAISE(ABORT,'Billing document frozen or foreign version'); END")
            self.conn.execute("CREATE TRIGGER IF NOT EXISTS crm_billing_issue_guard BEFORE UPDATE ON crm_billing_documents WHEN (OLD.version_id IS NOT NULL AND NEW.revision<>OLD.revision+1) OR (NEW.state='issued' AND (NEW.issue_seq IS NULL OR NEW.issued_at IS NULL OR NEW.version_id<>OLD.version_id)) OR (NEW.state='draft' AND (NEW.issue_seq IS NOT NULL OR NEW.issued_at IS NOT NULL)) BEGIN SELECT RAISE(ABORT,'Invalid billing revision or issue'); END")
            self.conn.execute("CREATE TRIGGER IF NOT EXISTS crm_billing_intent_guard BEFORE UPDATE ON crm_billing_intents WHEN NEW.document_id<>OLD.document_id OR NEW.request_key<>OLD.request_key OR NEW.payload<>OLD.payload OR NEW.digest<>OLD.digest OR NEW.revision<>OLD.revision+1 OR NOT ((OLD.state='proposed' AND NEW.state IN ('authorized','rejected')) OR (OLD.state='authorized' AND NEW.state IN ('succeeded','failed','rejected'))) BEGIN SELECT RAISE(ABORT,'Billing intent frozen'); END")
            for op in ("UPDATE","DELETE"):
                self.conn.execute(f"CREATE TRIGGER IF NOT EXISTS crm_billing_sales_no_{op.lower()} BEFORE {op} ON sales WHEN OLD.id LIKE 'hq-demo-payment-%' BEGIN SELECT RAISE(ABORT,'Demo receipt immutable'); END")
            self.conn.execute("CREATE TRIGGER IF NOT EXISTS crm_billing_sales_no_replace BEFORE INSERT ON sales WHEN EXISTS(SELECT 1 FROM sales WHERE id=NEW.id AND id LIKE 'hq-demo-payment-%') BEGIN SELECT RAISE(ABORT,'Demo receipt immutable'); END")
            self.conn.execute("INSERT OR IGNORE INTO crm_schema_features VALUES ('billing-e1',1)")
            self.conn.execute("INSERT OR IGNORE INTO crm_schema_features VALUES ('billing-e2',2)")

    def get(self,table,key,value):
        return self.c.get(table,key,value)

    def doc(self,did):
        d=self.get(TABLES[1],"id",did)
        v=self.c.read_version(TABLES[2],d.pop("version_id"))
        if v["document_id"]!=did: raise Conflict("Version facture étrangère")
        data=v["data"]
        if not isinstance(data.get("lines"),list) or not data["lines"] or any(
                type(r["net_cents"]) is not int or r["net_cents"]<0 or type(r["tax_cents"]) is not int or r["tax_cents"]<0 for r in data["lines"]):
            raise Conflict("Lignes de facturation invalides")
        t=totals(data["lines"])
        if any(t[k]!=data[k] for k in ("net_cents","tax_cents","total_cents")) or data["currency"]!="EUR" or data["authorization"] is not False:
            raise Conflict("Totaux de facturation divergents")
        if (d["state"]=="issued")!=(d["issue_seq"] is not None and d["issued_at"] is not None): raise Conflict("Émission incohérente")
        plan=self.get(TABLES[0],"id",d["plan_id"])
        if plan["order_id"]!=data["order_id"]: raise Conflict("Document hors plan")
        order=self.c.order(plan["order_id"])
        if data["order_digest"]!=order["digest"] or data["quote_version_id"]!=order["quote_version_id"]: raise Conflict("Ancre commande divergente")
        d["version"]=v;d["number"]=("AV-DEMO-" if d["kind"]=="credit" else "FAC-DEMO-")+f'{d["issue_seq"]:06d}' if d["issue_seq"] else None
        return d

    def new_doc(self,pid,kind,data,original_id=None):
        did=self.conn.execute("INSERT INTO crm_billing_documents(plan_id,kind,original_id,revision,state) VALUES (?,?,?,1,'draft')",
                              (pid,kind,original_id)).lastrowid
        vid,_=self.c.version(TABLES[2],"document_id",did,data)
        self.conn.execute("UPDATE crm_billing_documents SET version_id=? WHERE id=?",(vid,did))
        return self.doc(did)

    def plan(self,oid,digest,deposit_bps,due_on,balance_due_on,terms):
        deposit_bps=integer(deposit_bps,0,9999);due_on=day(due_on);balance_due_on=day(balance_due_on)
        terms=clean(terms,1000,True)
        if balance_due_on<due_on: raise ValueError("Échéances invalides")
        with self.crm.transaction():
            o=self.c.order(oid);check_digest(digest,o["digest"])
            request=fingerprint({"order_id":oid,"digest":digest,"deposit_bps":deposit_bps,"due_on":due_on,"balance_due_on":balance_due_on,"terms":terms})
            old=self.conn.execute("SELECT id,request_digest FROM crm_billing_plans WHERE order_id=?",(oid,)).fetchone()
            if old:
                check_digest(request,old["request_digest"])
                return self.plan_docs(old["id"])
            if due_on<date.today().isoformat(): raise ValueError("Échéance passée")
            v=self.c.read_version("crm_quote_versions",o["quote_version_id"]);q=v["data"]
            lines=invoice_lines(q);weights=components(lines)
            total=q["total_cents"];deposit=(total*deposit_bps+5000)//10000
            if deposit_bps and not 0<deposit<total: raise ValueError("Acompte ou solde nul")
            pid=self.conn.execute("INSERT INTO crm_billing_plans(order_id,request_digest,created_at) VALUES (?,?,?)",(oid,request,iso())).lastrowid
            common={"order_id":oid,"order_digest":digest,"order_number":o["number"],"quote_number":self.c.quote(o["quote_id"])["number"],"quote_version_id":v["id"],
                    "customer":q["customer"],"currency":"EUR","terms":terms,"authorization":False}
            if deposit_bps:
                split=allocate(deposit,weights)
                self.new_doc(pid,"deposit",{**common,"due_on":due_on,**totals(allocated_lines(lines,split))})
                self.new_doc(pid,"balance",{**common,"due_on":balance_due_on,**totals(allocated_lines(lines,[a-b for a,b in zip(weights,split)]))})
            else:
                self.new_doc(pid,"invoice",{**common,"due_on":due_on,**totals(lines)})
            return self.plan_docs(pid)

    def plan_docs(self,pid):
        return [self.doc(r[0]) for r in self.conn.execute("SELECT id FROM crm_billing_documents WHERE plan_id=? ORDER BY id",(pid,))]

    def revise(self,did,revision,digest,due_on,terms):
        due_on=day(due_on);terms=clean(terms,1000,True)
        if due_on<date.today().isoformat(): raise ValueError("Échéance passée")
        with self.crm.transaction():
            d=self.doc(did);v=d["version"];check_digest(digest,v["digest"])
            if d["state"]!="draft" or d["revision"]!=integer(revision): raise Conflict("Document figé ou périmé")
            data={**v["data"],"due_on":due_on,"terms":terms}
            vid,_=self.c.version(TABLES[2],"document_id",did,data)
            self.conn.execute("UPDATE crm_billing_documents SET version_id=?,revision=revision+1 WHERE id=?",(vid,did))
            return self.doc(did)

    def credits(self,did):
        return [self.doc(r[0]) for r in self.conn.execute("SELECT id FROM crm_billing_documents WHERE original_id=? AND state='issued' ORDER BY id",(did,))]

    def remaining_components(self,d):
        values=components(d["version"]["data"]["lines"])
        for credit in self.credits(d["id"]):
            other=components(credit["version"]["data"]["lines"])
            if len(other)!=len(values): raise Conflict("Avoir divergent")
            values=[a-b for a,b in zip(values,other)]
        if any(v<0 for v in values): raise Conflict("Avoir excessif")
        return values

    def credit(self,did,digest,credit_cents,reason,after_payment=False):
        if type(after_payment) is not bool: raise ValueError("Mode avoir invalide")
        credit_cents=amount(credit_cents,1);reason=clean(reason,1000,True)
        with self.crm.transaction():
            d=self.doc(did);v=d["version"];check_digest(digest,v["digest"])
            if d["kind"]=="credit" or d["state"]!="issued": raise Conflict("Facture émise requise")
            if self.conn.execute("SELECT 1 FROM crm_billing_documents WHERE original_id=? AND state='draft'",(did,)).fetchone(): raise Conflict("Avoir brouillon déjà présent")
            if self.conn.execute("SELECT count(*) FROM crm_billing_documents WHERE original_id=?",(did,)).fetchone()[0]>=100: raise Conflict("Limite avoirs")
            balance=self.balance(did)
            if after_payment:
                if not balance["received_cents"] or balance["reserved_cents"] or credit_cents>sum(self.remaining_components(d)): raise Conflict("Avoir payé incompatible ou excessif")
            elif credit_cents>balance["available_cents"]: raise Conflict("Avoir supérieur au reste disponible")
            data=v["data"];values=allocate(credit_cents,self.remaining_components(d))
            snapshot={**data,**totals(allocated_lines(data["lines"],values)),"original_number":d["number"],"original_digest":v["digest"],"terms":reason,"after_payment":after_payment}
            return self.new_doc(d["plan_id"],"credit",snapshot,did)

    def issue(self,did,revision,digest,confirm):
        confirmed(confirm)
        with self.crm.transaction():
            d=self.doc(did);v=d["version"];check_digest(digest,v["digest"])
            if d["state"]!="draft" or d["revision"]!=integer(revision): raise Conflict("Document figé ou périmé")
            if d["kind"]=="credit":
                orig=self.doc(d["original_id"])
                check_digest(v["data"]["original_digest"],orig["version"]["digest"])
                balance=self.balance(orig["id"])
                if v["data"].get("after_payment") is True:
                    if not balance["received_cents"] or balance["reserved_cents"] or v["data"]["total_cents"]>sum(self.remaining_components(orig)): raise Conflict("Avoir payé incompatible ou excessif")
                elif v["data"]["total_cents"]>balance["available_cents"]: raise Conflict("Avoir supérieur au reste disponible")
                if components(v["data"]["lines"])!=allocate(v["data"]["total_cents"],self.remaining_components(orig)): raise Conflict("Répartition avoir périmée")
            else:
                if v["data"]["due_on"]<date.today().isoformat(): raise Conflict("Échéance dépassée")
                if d["kind"]=="balance" and self.conn.execute("SELECT 1 FROM crm_billing_documents WHERE plan_id=? AND kind='deposit' AND state<>'issued'",(d["plan_id"],)).fetchone():
                    raise Conflict("Émettre l'acompte avant le solde")
            if billing_pdf.inspect(d,v)["errors"]: raise Conflict("Contrôle qualité du document refusé")
            seq=self.conn.execute("SELECT COALESCE(MAX(issue_seq),0)+1 FROM crm_billing_documents").fetchone()[0]
            self.conn.execute("UPDATE crm_billing_documents SET state='issued',revision=revision+1,issue_seq=?,issued_at=? WHERE id=?",(seq,iso(),did))
            self.c.event("order",v["data"]["order_id"],revision+1,"billing_issued",digest)
            if d["kind"]=="credit": self.balance(d["original_id"])
            return self.doc(did)

    def intent(self,iid):
        r=self.get(TABLES[3],"id",iid);r["data"]=json.loads(r.pop("payload"))
        check_digest(r["digest"],fingerprint(r["data"]))
        if r["data"]["document_id"]!=r["document_id"] or r["data"]["request_key"]!=r["request_key"]: raise Conflict("Intention incohérente")
        return r

    def intents(self,did):
        return [self.intent(r[0]) for r in self.conn.execute("SELECT id FROM crm_billing_intents WHERE document_id=? ORDER BY id",(did,))]

    def validate_events(self,i):
        terminal=[]
        for row in self.conn.execute("SELECT event_key,payload,digest,result FROM crm_billing_events WHERE intent_id=? ORDER BY id",(i["id"],)):
            event=json.loads(row["payload"]);result=json.loads(row["result"])
            check_digest(row["digest"],fingerprint(event))
            expected=self.fixture_event(i["id"],event.get("type"))
            if canonical(event)!=canonical(expected) or row["event_key"]!=expected["event_key"] or result.get("intent_id")!=i["id"]:
                raise Conflict("Journal webhook fictif divergent")
            kind=event["type"]
            if kind in ("succeeded","failed"):
                if result!={"status":kind,"intent_id":i["id"],"receipt_id":"hq-demo-payment-"+str(i["id"]) if kind=="succeeded" else None}:
                    raise Conflict("Résultat terminal divergent")
                terminal.append(kind)
            else:
                status="ignored_terminal" if terminal else "processing"
                if result!={"status":status,"intent_id":i["id"],"receipt_id":None}: raise Conflict("Résultat processing divergent")
        if terminal!=([i["state"]] if i["state"] in ("succeeded","failed") else []):
            raise Conflict("Preuve terminale absente ou divergente")

    def refund_limits(self,did,receipt_intent_id,credit_id,exclude=None):
        """Read exact original payment and issued credit; caller holds CRM transaction."""
        source=self.intent(receipt_intent_id);credit=self.doc(credit_id)
        if (source["document_id"]!=did or source["data"].get("kind","payment")!="payment" or source["state"]!="succeeded"
                or credit["kind"]!="credit" or credit["state"]!="issued" or credit["original_id"]!=did):
            raise Conflict("Reçu ou avoir étranger")
        sale=self.conn.execute("SELECT amount_cents FROM sales WHERE id=?",("hq-demo-payment-"+str(receipt_intent_id),)).fetchone()
        if sale is None or sale[0]!=source["data"]["amount_cents"]: raise Conflict("Reçu original divergent")
        receipt_left=sale[0];credit_left=credit["version"]["data"]["total_cents"]
        for other in self.intents(did):
            x=other["data"]
            if other["id"]==exclude or other["state"] not in ("authorized","succeeded") or x.get("kind")!="refund": continue
            if x["receipt_intent_id"]==receipt_intent_id: receipt_left-=x["amount_cents"]
            if x["credit_id"]==credit_id: credit_left-=x["amount_cents"]
        if min(receipt_left,credit_left)<0: raise Conflict("Remboursement excessif")
        return source,credit,min(receipt_left,credit_left)

    def propose_refund(self,did,digest,receipt_intent_id,credit_id,amount_cents,request_key):
        amount_cents=amount(amount_cents,1);receipt_intent_id=integer(receipt_intent_id);credit_id=integer(credit_id)
        if not isinstance(request_key,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}",request_key): raise ValueError("Clé fictive invalide")
        with self.crm.transaction():
            d=self.doc(did);check_digest(digest,d["version"]["digest"])
            source,credit,limit=self.refund_limits(did,receipt_intent_id,credit_id)
            data={"version":1,"kind":"refund","mode":"fixture","provider":"stripe-fixture","document_id":did,"document_digest":digest,
                  "amount_cents":amount_cents,"currency":"EUR","request_key":request_key,"order_id":d["version"]["data"]["order_id"],
                  "receipt_intent_id":receipt_intent_id,"receipt_digest":source["digest"],"credit_id":credit_id,"credit_digest":credit["version"]["digest"]}
            fp=fingerprint(data)
            prior=self.conn.execute("SELECT id,digest FROM crm_billing_intents WHERE request_key=?",(request_key,)).fetchone()
            if prior:
                check_digest(fp,prior["digest"]);return self.intent(prior["id"])
            if len(self.intents(did))>=100: raise Conflict("Limite intentions")
            if amount_cents>min(limit,self.balance(did)["refund_available_cents"]): raise Conflict("Remboursement supérieur au disponible")
            iid=self.conn.execute("INSERT INTO crm_billing_intents(document_id,request_key,payload,digest,revision,state,created_at) VALUES (?,?,?,?,1,'proposed',?)",
                                  (did,request_key,canonical(data),fp,iso())).lastrowid
            return self.intent(iid)

    def balance(self,did):
        d=self.doc(did)
        if d["kind"]=="credit" or d["state"]!="issued": raise Conflict("Facture émise requise")
        total=d["version"]["data"]["total_cents"];credit=sum(x["version"]["data"]["total_cents"] for x in self.credits(did))
        received=reserved=refunded=refund_reserved=0
        for i in self.intents(did):
            self.validate_events(i)
            data=i["data"]
            check_digest(data["document_digest"],d["version"]["digest"])
            refund=data.get("kind","payment")=="refund"
            if data.get("kind","payment") not in ("payment","refund"): raise Conflict("Type de règlement inconnu")
            if refund:
                source,credit_doc,limit=self.refund_limits(did,data["receipt_intent_id"],data["credit_id"],i["id"])
                check_digest(data["receipt_digest"],source["digest"]);check_digest(data["credit_digest"],credit_doc["version"]["digest"])
                if i["state"] in ("authorized","succeeded") and data["amount_cents"]>limit: raise Conflict("Remboursement excessif")
            signed=-data["amount_cents"] if refund else data["amount_cents"]
            sale=self.conn.execute("SELECT * FROM sales WHERE id=?",("hq-demo-payment-"+str(i["id"]),)).fetchone()
            if i["state"]=="succeeded":
                if (sale is None or sale["amount_cents"]!=signed or sale["currency"]!="EUR"
                        or sale["livemode"]!=0 or sale["stage"]!="historique" or sale["task_id"] is not None
                        or sale["payment_link"] is not None or sale["customer_email"]!=d["version"]["data"]["customer"]["email"]
                        or sale["amount"]!=signed/100): raise Conflict("Reçu fictif absent ou divergent")
                if refund: refunded-=sale["amount_cents"]
                else: received+=sale["amount_cents"]
            elif sale is not None: raise Conflict("Reçu sans règlement confirmé")
            if i["state"]=="authorized":
                if refund: refund_reserved+=data["amount_cents"]
                else: reserved+=data["amount_cents"]
        self.remaining_components(d)
        net=received-refunded
        signed_due=total-credit-net
        due=max(0,signed_due);refund_due=max(0,-signed_due)
        if net<0 or reserved>due or refund_reserved>refund_due: raise Conflict("Rapprochement incohérent")
        return {"total_cents":total,"credit_cents":credit,"received_cents":received,"refunded_cents":refunded,"net_received_cents":net,
                "due_cents":due,"reserved_cents":reserved,"refund_due_cents":refund_due,"refund_reserved_cents":refund_reserved,
                "refund_available_cents":refund_due-refund_reserved,"available_cents":due-reserved,
                "status":"refund_due_demo" if refund_due else "settled_demo" if due==0 else "partial_demo" if net or credit else "unpaid_demo"}

    def propose_payment(self,did,digest,amount_cents,request_key):
        amount_cents=amount(amount_cents,1)
        if not isinstance(request_key,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}",request_key): raise ValueError("Clé fictive invalide")
        with self.crm.transaction():
            d=self.doc(did);check_digest(digest,d["version"]["digest"])
            if d["state"]!="issued" or d["kind"]=="credit": raise Conflict("Facture émise requise")
            data={"version":1,"mode":"fixture","provider":"stripe-fixture","document_id":did,"document_digest":digest,"amount_cents":amount_cents,
                  "currency":"EUR","request_key":request_key,"order_id":d["version"]["data"]["order_id"]}
            fp=fingerprint(data)
            prior=self.conn.execute("SELECT id,digest FROM crm_billing_intents WHERE request_key=?",(request_key,)).fetchone()
            if prior:
                check_digest(fp,prior["digest"]);return self.intent(prior["id"])
            if len(self.intents(did))>=100: raise Conflict("Limite intentions")
            if amount_cents>self.balance(did)["available_cents"]: raise Conflict("Montant supérieur au reste disponible")
            iid=self.conn.execute("INSERT INTO crm_billing_intents(document_id,request_key,payload,digest,revision,state,created_at) VALUES (?,?,?,?,1,'proposed',?)",
                                  (did,request_key,canonical(data),fp,iso())).lastrowid
            return self.intent(iid)

    def decide_payment(self,iid,revision,digest,decision,confirm):
        confirmed(confirm)
        if decision not in ("approve","reject"): raise ValueError("Décision invalide")
        with self.crm.transaction():
            i=self.intent(iid);check_digest(digest,i["digest"])
            if i["revision"]!=integer(revision) or i["state"] not in ("proposed","authorized"): raise Conflict("Intention périmée")
            if decision=="approve":
                if i["state"]!="proposed": raise Conflict("Intention déjà autorisée")
                data=i["data"];balance=self.balance(i["document_id"])
                limit=balance["available_cents"]
                if data.get("kind")=="refund":
                    _,_,cap=self.refund_limits(i["document_id"],data["receipt_intent_id"],data["credit_id"],i["id"])
                    limit=min(cap,balance["refund_available_cents"])
                if data["amount_cents"]>limit: raise Conflict("Montant non disponible")
                state="authorized"
            else: state="rejected"
            self.conn.execute("UPDATE crm_billing_intents SET state=?,revision=revision+1 WHERE id=?",(state,iid))
            self.c.event("order",i["data"]["order_id"],revision+1,"billing_"+i["data"].get("kind","payment")+"_"+state,digest)
            return self.intent(iid)

    def fixture_event(self,iid,kind):
        if kind not in ("processing","succeeded","failed"): raise ValueError("Événement fictif inconnu")
        i=self.intent(iid)
        event={"version":1,"mode":"fixture","provider":"stripe-fixture","event_key":f"evt-demo-{iid}-{kind}",
                "intent_id":iid,"intent_digest":i["digest"],"type":kind,"amount_cents":i["data"]["amount_cents"],"currency":"EUR"}
        if i["data"].get("kind")=="refund":
            event.update(operation="refund",receipt_intent_id=i["data"]["receipt_intent_id"],credit_id=i["data"]["credit_id"])
        return event

    def apply_event(self,iid,event,confirm):
        confirmed(confirm)
        if not isinstance(event,dict): raise ValueError("Événement invalide")
        with self.crm.transaction():
            i=self.intent(iid);expected=self.fixture_event(iid,event.get("type"))
            if canonical(event)!=canonical(expected): raise Conflict("Événement fictif divergent")
            fp=fingerprint(expected)
            prior=self.conn.execute("SELECT digest,result FROM crm_billing_events WHERE event_key=?",(expected["event_key"],)).fetchone()
            if prior:
                check_digest(fp,prior["digest"])
                self.balance(i["document_id"])
                return json.loads(prior["result"])
            kind=expected["type"]
            if kind=="processing" and i["state"] in ("succeeded","failed"):
                result={"status":"ignored_terminal","intent_id":iid,"receipt_id":None}
            else:
                if i["state"]!="authorized": raise Conflict("Autorisation fictive exacte requise")
                receipt=None
                if kind=="succeeded":
                    self.balance(i["document_id"])
                    d=self.doc(i["document_id"]);customer=d["version"]["data"]["customer"]
                    receipt=commerce.record_demo_receipt(self.db,receipt_id="hq-demo-payment-"+str(iid),amount_cents=-i["data"]["amount_cents"] if i["data"].get("kind")=="refund" else i["data"]["amount_cents"],
                                                         email=customer["email"],name=customer["name"],product=d["number"])
                if kind!="processing":
                    self.conn.execute("UPDATE crm_billing_intents SET state=?,revision=revision+1 WHERE id=?",(kind,iid))
                result={"status":kind,"intent_id":iid,"receipt_id":receipt}
            self.conn.execute("INSERT INTO crm_billing_events(intent_id,event_key,payload,digest,result,created_at) VALUES (?,?,?,?,?,?)",
                              (iid,expected["event_key"],canonical(expected),fp,canonical(result),iso()))
            self.balance(i["document_id"])
            return result

    def versions(self,did):
        self.doc(did)
        return [self.c.read_version(TABLES[2],r[0]) for r in self.conn.execute("SELECT id FROM crm_billing_versions WHERE document_id=? ORDER BY seq",(did,))]

    def document_version(self,did,vid):
        with self.crm.transaction():
            d=self.doc(did);v=self.c.read_version(TABLES[2],vid)
            if v["document_id"]!=did: raise Conflict("Version facture étrangère")
            return d,v

    def board(self):
        with self.crm.transaction():
            docs=[self.doc(r[0]) for r in self.conn.execute("SELECT id FROM crm_billing_documents ORDER BY id")]
            for d in docs:
                d["balance"]=self.balance(d["id"]) if d["state"]=="issued" and d["kind"]!="credit" else None
                d["intents"]=self.intents(d["id"])
            expected={"hq-demo-payment-"+str(i["id"]) for d in docs for i in d["intents"] if i["state"]=="succeeded"}
            actual={r[0] for r in self.conn.execute("SELECT id FROM sales")}
            if actual!=expected: raise Conflict("Reçus fictifs orphelins ou manquants")
            orders=[self.c.order(r[0]) for r in self.conn.execute("SELECT id FROM crm_demo_orders ORDER BY id")]
            for o in orders:
                plan=self.conn.execute("SELECT id FROM crm_billing_plans WHERE order_id=?",(o["id"],)).fetchone()
                o["plan_id"]=plan["id"] if plan else None
                related=[d for d in docs if d["version"]["data"]["order_id"]==o["id"] and d["kind"]!="credit"]
                if plan:
                    q=self.c.read_version("crm_quote_versions",o["quote_version_id"])["data"]
                    expected=components(invoice_lines(q));actual=[0]*len(expected)
                    for d in related:
                        data=d["version"]["data"];values=components(data["lines"])
                        if d["plan_id"]!=plan["id"] or len(values)!=len(expected) or data["order_digest"]!=o["digest"]: raise Conflict("Document hors plan")
                        actual=[a+b for a,b in zip(actual,values)]
                    if actual!=expected: raise Conflict("Plan non réconcilié avec commande")
                o["billing_summary"]={"issued_cents":sum(d["balance"]["total_cents"] for d in related if d["balance"]),
                    "received_cents":sum(d["balance"]["received_cents"] for d in related if d["balance"]),
                    "credit_cents":sum(d["balance"]["credit_cents"] for d in related if d["balance"]),
                    "refunded_cents":sum(d["balance"]["refunded_cents"] for d in related if d["balance"]),
                    "net_received_cents":sum(d["balance"]["net_received_cents"] for d in related if d["balance"]),
                    "refund_due_cents":sum(d["balance"]["refund_due_cents"] for d in related if d["balance"]),
                    "due_cents":sum(d["balance"]["due_cents"] for d in related if d["balance"]),
                    "draft_cents":sum(d["version"]["data"]["total_cents"] for d in related if not d["balance"])}
                summary=o["billing_summary"]
                summary["status"]="not_billed_demo" if not plan else "draft_demo" if any(not d["balance"] for d in related) else "refund_due_demo" if summary["refund_due_cents"] else "settled_demo" if summary["due_cents"]==0 else "partial_demo" if summary["received_cents"] or summary["credit_cents"] else "unpaid_demo"
            return {"mode":"demo","authorization":False,"currency":"EUR","orders":orders,"documents":docs,
                    "events":[dict(r) for r in self.conn.execute("SELECT id,intent_id,event_key,digest,result,created_at FROM crm_billing_events ORDER BY id DESC LIMIT 200")]}
