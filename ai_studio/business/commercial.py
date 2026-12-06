"""Documents commerciaux : catalogue d'offres et devis. Aucun paiement, encaissement, livraison ni agent.

Deux modes :
- démonstration isolée (défaut) : base fictive, numéros DEV-DEMO, conversion en commande fictive ;
- réel (owner_legal = profil légal complet, 05/12/2026) : vrais clients du CRM, numéros DEV-000001
  continus (aucune suppression possible), mentions légales figées dans chaque version, TVA à 0 %
  imposée en franchise, PDF sans mention fictive. Pas de conversion en commande à ce stade.
"""
import hashlib
import json
import re
from decimal import Decimal, InvalidOperation
from datetime import date
from .crm.store import clean, Conflict
from .pipeline import integer, day
from . import quote_pdf, pricing, deliverable_review
from ..agents import ROLES
from ..db import iso
from .. import missions

KINDS=("service","physical","digital","subscription","training","pack","recurring","custom")
DDL=(
 """CREATE TABLE IF NOT EXISTS crm_catalog_items(offer_id INTEGER PRIMARY KEY REFERENCES offers(id),
 reference TEXT NOT NULL UNIQUE,revision INTEGER NOT NULL,current_version INTEGER,pending_version INTEGER,archived INTEGER NOT NULL DEFAULT 0)""",
 """CREATE TABLE IF NOT EXISTS crm_catalog_versions(id INTEGER PRIMARY KEY,offer_id INTEGER NOT NULL REFERENCES crm_catalog_items(offer_id),
 seq INTEGER NOT NULL,payload TEXT NOT NULL,digest TEXT NOT NULL,created_at TEXT NOT NULL,UNIQUE(offer_id,seq))""",
 """CREATE TABLE IF NOT EXISTS crm_quotes(id INTEGER PRIMARY KEY,contact_id INTEGER NOT NULL REFERENCES crm_contacts(id),
 revision INTEGER NOT NULL,version_id INTEGER,state TEXT NOT NULL CHECK(state IN ('draft','submitted','validated','accepted','refused','converted')))""",
 """CREATE TABLE IF NOT EXISTS crm_quote_versions(id INTEGER PRIMARY KEY,quote_id INTEGER NOT NULL REFERENCES crm_quotes(id),
 seq INTEGER NOT NULL,payload TEXT NOT NULL,digest TEXT NOT NULL,created_at TEXT NOT NULL,UNIQUE(quote_id,seq))""",
 """CREATE TABLE IF NOT EXISTS crm_demo_orders(id INTEGER PRIMARY KEY,quote_id INTEGER NOT NULL UNIQUE REFERENCES crm_quotes(id),
 quote_version_id INTEGER NOT NULL REFERENCES crm_quote_versions(id),accepted_revision INTEGER NOT NULL,digest TEXT NOT NULL,
 objective_id INTEGER NOT NULL UNIQUE REFERENCES objectives(id),created_at TEXT NOT NULL)""",
 """CREATE TABLE IF NOT EXISTS crm_commercial_history(id INTEGER PRIMARY KEY,entity TEXT NOT NULL,entity_id INTEGER NOT NULL,
 revision INTEGER NOT NULL,event TEXT NOT NULL,digest TEXT NOT NULL,created_at TEXT NOT NULL)""",
 "CREATE INDEX IF NOT EXISTS crm_commercial_history_lookup ON crm_commercial_history(entity,entity_id,id)",
)
TABLES=("crm_catalog_items","crm_catalog_versions","crm_quotes","crm_quote_versions","crm_demo_orders","crm_commercial_history")
IMMUTABLE=("crm_catalog_versions","crm_quote_versions","crm_demo_orders","crm_commercial_history")

def canonical(data):
    return json.dumps(data,ensure_ascii=True,sort_keys=True,separators=(",",":"),allow_nan=False)

def fingerprint(data):
    return hashlib.sha256(canonical(data).encode("ascii")).hexdigest()

def check_digest(expected,actual):
    if not isinstance(expected,str) or expected!=actual: raise Conflict("Document modifié ou empreinte incorrecte")

def confirmed(value):
    if value is not True: raise ValueError("Confirmation humaine fictive explicite obligatoire")

def cents(value):
    return integer(value,0,100_000_000)

def bps(value):
    return integer(value,0,10000)

def rounded(value,rate):
    return (value*rate+5000)//10000

def legacy_cents(value):
    try:
        n=Decimal(str(value))*100
        if not n.is_finite() or n!=n.to_integral_value(): raise ValueError("Tarif historique non exact au centime")
        return cents(int(n))
    except (InvalidOperation,OverflowError) as exc:
        raise ValueError("Tarif historique invalide") from exc

def offer_fields(data):
    required={"name","kind","description","price_cents","tax_bps","agent","delay_hours"}
    if not isinstance(data,dict) or not required<=set(data) or set(data)-required-{"cost_cents","variants","options","promotions"}:
        raise ValueError("Champs offre invalides")
    if not isinstance(data["kind"],str) or not isinstance(data["agent"],str) or data["kind"] not in KINDS or data["agent"] not in ROLES: raise ValueError("Type ou rôle inconnu")
    return {"name":clean(data["name"],120,True),"kind":data["kind"],"description":clean(data["description"],1000),
            "price_cents":cents(data["price_cents"]),"tax_bps":bps(data["tax_bps"]),"agent":data["agent"],
            "delay_hours":integer(data["delay_hours"],1,87600),"currency":"EUR",**pricing.extras(data)}

QUOTE_LIMIT={"demo":200,"owner":100000}


class Commercial:
    def __init__(self,db,crm,*,owner_legal=None):
        self.db=db;self.crm=crm;self.conn=crm.conn
        self.legal=owner_legal
        self.mode="owner" if owner_legal is not None else "demo"
        if self.mode=="owner":
            if not isinstance(owner_legal,dict): raise ValueError("Profil légal invalide")
            if db.kv_get("crm_demo_initialized")=="1": raise ValueError("Base de démonstration : mode réel interdit")
        elif db.kv_get("crm_demo_initialized")!="1" or self.conn.execute("SELECT 1 FROM crm_contacts WHERE email NOT LIKE '%.invalid'").fetchone():
            raise ValueError("Base de démonstration fictive obligatoire")
        with crm.transaction():
            for sql in DDL: self.conn.execute(sql)
            for table in TABLES:
                key="offer_id" if table=="crm_catalog_items" else "id"
                self.conn.execute(f"CREATE TRIGGER IF NOT EXISTS {table}_no_delete BEFORE DELETE ON {table} BEGIN SELECT RAISE(ABORT,'Commercial evidence immutable'); END")
                self.conn.execute(f"CREATE TRIGGER IF NOT EXISTS {table}_no_replace BEFORE INSERT ON {table} WHEN EXISTS(SELECT 1 FROM {table} WHERE {key}=NEW.{key}) BEGIN SELECT RAISE(ABORT,'Commercial identity immutable'); END")
                self.conn.execute(f"CREATE TRIGGER IF NOT EXISTS {table}_id_fixed BEFORE UPDATE OF {key} ON {table} WHEN NEW.{key}<>OLD.{key} BEGIN SELECT RAISE(ABORT,'Commercial identity immutable'); END")
            for table in IMMUTABLE:
                self.conn.execute(f"CREATE TRIGGER IF NOT EXISTS {table}_no_update BEFORE UPDATE ON {table} BEGIN SELECT RAISE(ABORT,'Commercial version immutable'); END")
            for table,key,extra in (("crm_catalog_versions","offer_id","seq"),("crm_quote_versions","quote_id","seq"),("crm_demo_orders","quote_id",None),("crm_demo_orders","objective_id",None),("crm_catalog_items","reference",None)):
                clause=f"{key}=NEW.{key}"+(f" AND {extra}=NEW.{extra}" if extra else "")
                self.conn.execute(f"CREATE TRIGGER IF NOT EXISTS {table}_{key}_unique BEFORE INSERT ON {table} WHEN EXISTS(SELECT 1 FROM {table} WHERE {clause}) BEGIN SELECT RAISE(ABORT,'Commercial duplicate'); END")
            self.conn.execute("CREATE TRIGGER IF NOT EXISTS crm_catalog_reference_fixed BEFORE UPDATE OF reference ON crm_catalog_items WHEN OLD.reference<>NEW.reference BEGIN SELECT RAISE(ABORT,'Reference immutable'); END")
            self.conn.execute("CREATE TRIGGER IF NOT EXISTS crm_catalog_no_reactivate BEFORE UPDATE ON crm_catalog_items WHEN OLD.archived=1 BEGIN SELECT RAISE(ABORT,'Archived offer immutable'); END")
            self.conn.execute("CREATE TRIGGER IF NOT EXISTS crm_catalog_pointer_guard BEFORE UPDATE ON crm_catalog_items WHEN (NEW.current_version IS NOT NULL AND NOT EXISTS(SELECT 1 FROM crm_catalog_versions WHERE id=NEW.current_version AND offer_id=NEW.offer_id)) OR (NEW.pending_version IS NOT NULL AND NOT EXISTS(SELECT 1 FROM crm_catalog_versions WHERE id=NEW.pending_version AND offer_id=NEW.offer_id)) BEGIN SELECT RAISE(ABORT,'Foreign offer version'); END")
            self.conn.execute("CREATE TRIGGER IF NOT EXISTS crm_quote_pointer_guard BEFORE UPDATE ON crm_quotes WHEN NEW.version_id IS NULL OR NOT EXISTS(SELECT 1 FROM crm_quote_versions WHERE id=NEW.version_id AND quote_id=NEW.id) OR OLD.contact_id<>NEW.contact_id OR (OLD.state<>'draft' AND OLD.version_id<>NEW.version_id) BEGIN SELECT RAISE(ABORT,'Foreign or frozen quote version'); END")
            self.conn.execute("CREATE TRIGGER IF NOT EXISTS crm_quote_state_guard BEFORE UPDATE OF state ON crm_quotes WHEN OLD.state<>NEW.state AND NOT ((OLD.state='draft' AND NEW.state='submitted') OR (OLD.state='submitted' AND NEW.state IN ('draft','validated')) OR (OLD.state='validated' AND NEW.state IN ('accepted','refused')) OR (OLD.state='accepted' AND NEW.state='converted')) BEGIN SELECT RAISE(ABORT,'Invalid quote transition'); END")
            deliverable_review.install(self.conn)
            self.conn.execute("INSERT OR IGNORE INTO crm_schema_features VALUES ('commercial-d1',1)")
            self.conn.execute("INSERT OR IGNORE INTO crm_schema_features VALUES ('commercial-d2',2)")

    def get(self,table,key,value):
        # table/key are internal constants, never caller input.
        r=self.conn.execute(f"SELECT * FROM {table} WHERE {key}=?",(integer(value),)).fetchone()
        if not r: raise Conflict("Identité commerciale inconnue")
        return dict(r)

    def event(self,entity,eid,revision,event,digest):
        self.conn.execute("INSERT INTO crm_commercial_history(entity,entity_id,revision,event,digest,created_at) VALUES (?,?,?,?,?,?)",
                          (entity,eid,revision,event,digest,iso()))

    def version(self,table,key,eid,data):
        n=self.conn.execute(f"SELECT COALESCE(MAX(seq),0)+1 FROM {table} WHERE {key}=?",(eid,)).fetchone()[0]
        if n>100: raise Conflict("Limite de versions atteinte")
        digest=fingerprint(data)
        vid=self.conn.execute(f"INSERT INTO {table}({key},seq,payload,digest,created_at) VALUES (?,?,?,?,?)",(eid,n,canonical(data),digest,iso())).lastrowid
        return vid,digest

    def read_version(self,table,vid):
        r=self.get(table,"id",vid)
        r["data"]=json.loads(r.pop("payload"))
        check_digest(r["digest"],fingerprint(r["data"]))
        return r

    def item(self,oid):
        r=self.get("crm_catalog_items","offer_id",oid)
        for k in ("current_version","pending_version"):
            r[k]=self.read_version("crm_catalog_versions",r[k]) if r[k] is not None else None
            if r[k] is not None and r[k]["offer_id"]!=oid: raise Conflict("Version étrangère")
        return r

    def propose_offer(self,reference,data,oid=None,revision=None,legacy_id=None):
        data=offer_fields(data) if legacy_id is None else None
        with self.crm.transaction():
            return self._propose_offer(reference,data,oid,revision,legacy_id)

    def duplicate_offer(self,oid,revision,digest,reference,confirm):
        confirmed(confirm)
        with self.crm.transaction():
            item=self.item(oid);v=item["current_version"]
            if item["archived"] or not v or item["revision"]!=integer(revision): raise Conflict("Offre source indisponible")
            check_digest(digest,v["digest"])
            data=dict(v["data"]);data.pop("currency")
            new=self._propose_offer(reference,offer_fields(data),None,None,None)
            self.event("offer",new["offer_id"],new["revision"],"duplicated_from_"+str(oid),v["digest"])
            return new

    def _propose_offer(self,reference,data,oid,revision,legacy_id):
        if oid is None:
            if self.conn.execute("SELECT count(*) FROM crm_catalog_items").fetchone()[0]>=200: raise Conflict("Limite catalogue")
            if legacy_id is not None:
                old=self.get("offers","id",legacy_id)
                if old["status"]!="active": raise Conflict("Offre historique non active")
                if self.conn.execute("SELECT 1 FROM crm_catalog_items WHERE offer_id=?",(legacy_id,)).fetchone(): raise Conflict("Offre déjà référencée")
                oid=legacy_id;reference=f"LEGACY-{oid}"
                data=offer_fields({"name":old["name"],"kind":"service","description":old["summary"],
                    "price_cents":legacy_cents(old["price_eur"]),"tax_bps":0,"agent":old["producer"],"delay_hours":old["delay_hours"]})
            else:
                reference=clean(reference,40,True)
                if not re.fullmatch(r"[A-Z0-9][A-Z0-9_-]{0,39}",reference): raise ValueError("Référence ASCII majuscule invalide")
                if self.conn.execute("SELECT 1 FROM crm_catalog_items WHERE reference=?",(reference,)).fetchone(): raise Conflict("Référence existante")
                # Reuse the legacy offer identity. Never activate or project an approved price into legacy commerce.
                stamp=iso()
                name=("CATALOGUE-" if self.mode=="owner" else "DEMO-")+reference
                summary,author=(("Identité catalogue devis","owner-catalog") if self.mode=="owner" else ("Identité catalogue démo","owner-demo"))
                if self.conn.execute("SELECT 1 FROM offers WHERE name=? COLLATE NOCASE",(name,)).fetchone(): raise Conflict("Identité offre existante")
                oid=self.conn.execute("INSERT INTO offers(name,price_eur,summary,status,created_by,created_at,updated_at) VALUES (?,0,?,'draft',?,?,?)",(name,summary,author,stamp,stamp)).lastrowid
            if self.conn.execute("SELECT 1 FROM crm_catalog_items WHERE reference=?",(reference,)).fetchone(): raise Conflict("Référence existante")
            self.conn.execute("INSERT INTO crm_catalog_items(offer_id,reference,revision) VALUES (?,?,1)",(oid,reference))
            rev=1
        else:
            if legacy_id is not None: raise ValueError("Adoption et modification distinctes")
            item=self.item(oid)
            if item["archived"] or item["pending_version"] or item["revision"]!=integer(revision): raise Conflict("Offre archivée, en attente ou périmée")
            rev=revision+1
        vid,digest=self.version("crm_catalog_versions","offer_id",oid,data)
        self.conn.execute("UPDATE crm_catalog_items SET pending_version=?,revision=? WHERE offer_id=?",(vid,rev,oid))
        self.event("offer",oid,rev,"proposed",digest)
        return self.item(oid)

    def decide_offer(self,oid,revision,digest,decision,confirm):
        confirmed(confirm)
        if decision not in ("approve","reject","archive"): raise ValueError("Décision inconnue")
        with self.crm.transaction():
            r=self.item(oid)
            if r["archived"] or r["revision"]!=integer(revision): raise Conflict("Offre périmée ou archivée")
            if decision=="archive":
                if r["pending_version"] or not r["current_version"]: raise Conflict("Offre non archivable")
                check_digest(digest,r["current_version"]["digest"])
                self.conn.execute("UPDATE crm_catalog_items SET archived=1,revision=revision+1 WHERE offer_id=?",(oid,))
            else:
                pending=r["pending_version"]
                if not pending: raise Conflict("Aucune proposition")
                check_digest(digest,pending["digest"])
                self.conn.execute("UPDATE crm_catalog_items SET current_version=?,pending_version=NULL,revision=revision+1 WHERE offer_id=?",
                                  (pending["id"] if decision=="approve" else (r["current_version"] or {}).get("id"),oid))
            self.event("offer",oid,revision+1,decision,digest)
            return self.item(oid)

    def quote(self,qid):
        r=self.get("crm_quotes","id",qid)
        r["version"]=self.read_version("crm_quote_versions",r.pop("version_id"))
        if r["version"]["quote_id"]!=qid: raise Conflict("Version devis étrangère")
        r["number"]=f"DEV-{qid:06d}" if self.mode=="owner" else f"DEV-DEMO-{qid:06d}"
        return r

    def snapshot_quote(self,cid,contact_revision,data):
        required={"lines","valid_until","terms","delivery","fee_cents","fee_tax_bps"}|({"client_type"} if self.mode=="owner" else set())
        if not isinstance(data,dict) or not required<=set(data) or set(data)-required-{"opportunity","fee_cost_cents"}: raise ValueError("Champs devis invalides")
        c=self.crm._active(integer(cid),integer(contact_revision))
        organization=self.crm._org_snapshot(c["organization_id"]) if c["organization_id"] else None
        org=organization["name"] if organization else ""
        if self.mode=="demo":
            if not c["email"].endswith(".invalid"): raise ValueError("Client fictif requis")
        else:
            seller=self.seller(data["client_type"])
            address=(organization or {}).get("professional_address") or c.get("professional_address") or ""
            if not address: raise ValueError("Adresse du client requise : compléter la fiche CRM (contact ou entreprise)")
        today=date.today().isoformat()
        valid=day(data["valid_until"])
        if valid<today: raise ValueError("Validité dépassée")
        raw=data["lines"]
        if not isinstance(raw,list) or not 1<=len(raw)<=30: raise ValueError("Nombre de lignes invalide")
        opportunity=self.opportunity_reference(cid,data.get("opportunity"))
        lines=[]
        for line in raw:
            if not isinstance(line,dict) or not {"offer_id","version_id","quantity","discount_bps"}<=set(line) or set(line)-{"offer_id","version_id","quantity","discount_bps","variant","options","promotion"}: raise ValueError("Ligne invalide")
            item=self.item(line["offer_id"]);v=item["current_version"]
            if item["archived"] or not v or v["id"]!=integer(line["version_id"]): raise Conflict("Tarif non approuvé, archivé ou périmé")
            qty=integer(line["quantity"],1,1000)
            unit,cost,discount,selection=pricing.line_selection(v["data"],line,today)
            tax_rate=v["data"]["tax_bps"];gross=unit*qty
            rebate=rounded(gross,discount);net=gross-rebate;tax=rounded(net,tax_rate)
            lines.append({"offer_id":item["offer_id"],"version_id":v["id"],"version_digest":v["digest"],"reference":item["reference"],
                "name":v["data"]["name"],"quantity":qty,"unit_cents":unit,"discount_bps":discount,"tax_bps":tax_rate,
                "discount_cents":rebate,"net_cents":net,"tax_cents":tax,"total_cents":net+tax,**selection,
                **pricing.estimate(net,None if cost is None else cost*qty)})
        fee=cents(data["fee_cents"]);fee_rate=bps(data["fee_tax_bps"]);fee_tax=rounded(fee,fee_rate)
        net=sum(x["net_cents"] for x in lines)+fee;tax=sum(x["tax_cents"] for x in lines)+fee_tax
        fee_cost=pricing.optional_cost(data.get("fee_cost_cents",0 if not fee else None))
        costs=[r["estimated_cost_cents"] for r in lines]+[fee_cost]
        customer={"id":cid,"name":c["name"],"email":c["email"],"organization":org}
        extra={}
        if self.mode=="owner":
            if seller["vat_exempt"] and (fee_rate or any(x["tax_bps"] for x in lines)):
                raise ValueError("Franchise de TVA : taux de TVA à 0 % attendu sur toutes les lignes et les frais")
            customer["address"]=address
            extra={"seller":seller}
        return {**extra,"opportunity":opportunity,"fee_cost_cents":fee_cost,**pricing.estimate(net,None if None in costs else sum(costs)),
                "customer":customer,"currency":"EUR","issued_on":today,
                "valid_until":valid,"terms":clean(data["terms"],1000),"delivery":clean(data["delivery"],300),
                "lines":lines,"fee_cents":fee,"fee_tax_bps":fee_rate,"fee_tax_cents":fee_tax,"net_cents":net,"tax_cents":tax,"total_cents":net+tax}

    def seller(self,client_type):
        """Mentions légales figées dans la version du devis (profil légal du moment)."""
        from . import legal_profile
        if client_type not in ("pro","particulier"): raise ValueError("Type de client : pro ou particulier")
        # La validité figure en date explicite sur le devis (champ valid_until) : pas de durée en doublon.
        mentions=[m for m in legal_profile.mentions(self.legal,document="devis",client=client_type) if not m.startswith("Devis valable")]
        return {"client_type":client_type,"vat_exempt":self.legal["vat_exempt"],"mentions":mentions,
                "validity_days":self.legal["quote_validity_days"]}

    def opportunity_reference(self,cid,reference):
        if reference is None: return None
        if not isinstance(reference,dict) or set(reference)!={"id","revision"}: raise ValueError("Référence opportunité invalide")
        oid=integer(reference["id"]);rev=integer(reference["revision"])
        if not self.conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='crm_opportunities'").fetchone(): raise Conflict("Pipeline absent")
        o=self.conn.execute("SELECT o.*,s.kind FROM crm_opportunities o JOIN crm_pipeline_stages s ON s.id=o.stage_id WHERE o.id=?",(oid,)).fetchone()
        from .crm.evidence import group_ids
        if not o or o["revision"]!=rev or o["kind"]!="open" or o["contact_id"] not in group_ids(self.crm,cid): raise Conflict("Opportunité étrangère, clôturée ou périmée")
        return {"id":oid,"revision":rev,"title":o["title"],"contact_id":o["contact_id"]}

    def save_quote(self,cid,contact_revision,data,qid=None,revision=None):
        with self.crm.transaction():
            if qid is not None:
                q=self.quote(qid)
                if q["state"]!="draft" or q["revision"]!=integer(revision) or q["contact_id"]!=cid: raise Conflict("Devis non modifiable ou périmé")
                rev=revision+1
            else:
                if self.conn.execute("SELECT count(*) FROM crm_quotes").fetchone()[0]>=QUOTE_LIMIT[self.mode]: raise Conflict("Limite devis")
                qid=self.conn.execute("INSERT INTO crm_quotes(contact_id,revision,state) VALUES (?,1,'draft')",(integer(cid),)).lastrowid
                rev=1
            snap=self.snapshot_quote(cid,contact_revision,data)
            vid,digest=self.version("crm_quote_versions","quote_id",qid,snap)
            self.conn.execute("UPDATE crm_quotes SET version_id=?,revision=? WHERE id=?",(vid,rev,qid))
            self.event("quote",qid,rev,"draft",digest)
            return self.quote(qid)

    def decide_quote(self,qid,revision,digest,decision,confirm):
        confirmed(confirm)
        states={"submit":("draft","submitted"),"validate":("submitted","validated"),"accept":("validated","accepted"),
                "refuse":("validated","refused"),"revise":("submitted","draft")}
        if not isinstance(decision,str) or decision not in states: raise ValueError("Transition inconnue")
        with self.crm.transaction():
            q=self.quote(qid);v=q["version"]
            check_digest(digest,v["digest"])
            source,target=states[decision]
            if q["revision"]!=integer(revision) or q["state"]!=source: raise Conflict("Transition ou révision périmée")
            if decision in ("submit","validate","accept") and v["data"]["valid_until"]<date.today().isoformat(): raise Conflict("Devis expiré")
            if decision=="validate" and quote_pdf.inspect(q["number"],v["seq"],v["data"])["errors"]: raise Conflict("Contrôle qualité refusé")
            self.conn.execute("UPDATE crm_quotes SET state=?,revision=revision+1 WHERE id=?",(target,qid))
            self.event("quote",qid,revision+1,target,digest)
            if self.mode=="owner" and target in ("accepted","refused"):
                # Lot 4 : l'opportunité citée suit le devis, dans la même transaction.
                from .pipeline import quote_outcome
                quote_outcome(self.conn,self.quote(qid),"owner")
            return self.quote(qid)

    def convert(self,qid,revision,digest,confirm):
        if self.mode=="owner": raise ValueError("Commande réelle depuis un devis : pas encore disponible")
        confirmed(confirm)
        integer(revision)
        with self.crm.transaction():
            q=self.quote(qid);v=q["version"]
            check_digest(digest,v["digest"])
            prior=self.conn.execute("SELECT * FROM crm_demo_orders WHERE quote_id=?",(qid,)).fetchone()
            if prior:
                if prior["accepted_revision"]!=revision or prior["digest"]!=digest or q["state"]!="converted": raise Conflict("Rejeu incompatible")
                return self.order(prior["id"])
            if q["state"]!="accepted" or q["revision"]!=revision: raise Conflict("Acceptation fictive requise")
            # No sales row or task: unpaid operational intent, linked to a paused existing objective.
            oid=self.conn.execute("INSERT INTO objectives(text,status,created_at,activity) VALUES (?,'paused',?,'services')",
                                  ("Mission fictive — "+q["number"]+" — aucun lancement",iso())).lastrowid
            order=self.conn.execute("INSERT INTO crm_demo_orders(quote_id,quote_version_id,accepted_revision,digest,objective_id,created_at) VALUES (?,?,?,?,?,?)",
                                    (qid,v["id"],revision,digest,oid,iso())).lastrowid
            self.conn.execute("UPDATE crm_quotes SET state='converted',revision=revision+1 WHERE id=?",(qid,))
            self.event("quote",qid,revision+1,"converted",digest)
            self.event("order",order,1,"unpaid_demo",digest)
            return self.order(order)

    def order(self,oid):
        r=self.get("crm_demo_orders","id",oid);v=self.read_version("crm_quote_versions",r["quote_version_id"])
        if v["quote_id"]!=r["quote_id"]: raise Conflict("Version commande étrangère")
        check_digest(r["digest"],v["digest"])
        mission=self.get("objectives","id",r["objective_id"])
        return {**r,"opportunity":v["data"].get("opportunity"),"number":f"CMD-DEMO-{oid:06d}","state":"awaiting_payment_demo","paid":False,
                "total_cents":v["data"]["total_cents"],"mission":{"id":mission["id"],"kind":"objectif","status":mission["status"]}}

    def mission(self,oid):
        o=self.order(oid)
        m=missions.detail(self.db,"objectif",o["objective_id"])
        return {"id":m["id"],"kind":"objectif","status":m["status"],"issues":m["issues"],"declared_done":m["declared_done"],"authorization":False}

    def history(self,entity,eid,after=0):
        if entity not in ("offer","quote","order"): raise ValueError("Type historique inconnu")
        integer(eid);integer(after,0)
        rows=[dict(r) for r in self.conn.execute("SELECT * FROM crm_commercial_history WHERE entity=? AND entity_id=? AND id>? ORDER BY id LIMIT 101",(entity,eid,after))]
        return {"rows":rows[:100],"next_after":rows[99]["id"] if len(rows)>100 else None}

    def versions(self,entity,eid):
        table,key={"offer":("crm_catalog_versions","offer_id"),"quote":("crm_quote_versions","quote_id")}.get(entity,(None,None))
        if table is None: raise ValueError("Type versions inconnu")
        return [self.read_version(table,r[0]) for r in self.conn.execute(f"SELECT id FROM {table} WHERE {key}=? ORDER BY seq",(integer(eid),))]

    def quote_document(self,qid,vid):
        with self.crm.transaction():
            q=self.quote(qid);v=self.read_version("crm_quote_versions",vid)
            if v["quote_id"]!=qid: raise Conflict("Version devis étrangère")
            return q["number"],v

    def board(self):
        with self.crm.transaction():
            owner=self.mode=="owner"
            return {"mode":self.mode,"authorization":False,"currency":"EUR","kinds":list(KINDS),"agents":sorted(ROLES),
                "vat_exempt":self.legal["vat_exempt"] if owner else None,
                "clientele":self.legal["clientele"] if owner else None,
                "opportunities":[dict(r) for r in self.conn.execute("SELECT o.id,o.revision,o.title,o.contact_id FROM crm_opportunities o JOIN crm_pipeline_stages s ON s.id=o.stage_id WHERE s.kind='open' ORDER BY o.id")] if self.conn.execute("SELECT 1 FROM sqlite_master WHERE name='crm_opportunities' AND type='table'").fetchone() else [],
                "catalog":[self.item(r[0]) for r in self.conn.execute("SELECT offer_id FROM crm_catalog_items ORDER BY offer_id")],
                "legacy":[dict(r) for r in self.conn.execute("SELECT id,name FROM offers WHERE status='active' AND id NOT IN (SELECT offer_id FROM crm_catalog_items) ORDER BY id LIMIT 200")],
                "quotes":[self.quote(r[0]) for r in self.conn.execute("SELECT id FROM crm_quotes ORDER BY id")],
                "orders":[] if owner else [{**self.order(r[0]),"deliverables":deliverable_review.listing(self,r[0])} for r in self.conn.execute("SELECT id FROM crm_demo_orders ORDER BY id")]}
