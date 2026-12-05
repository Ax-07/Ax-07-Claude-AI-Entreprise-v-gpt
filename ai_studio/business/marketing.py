"""G1: versioned offline marketing plans; no transport, scheduler or authorizations."""
import json
import re
from .commercial import canonical, fingerprint, confirmed, check_digest
from .crm import Conflict
from .crm.store import clean
from .pipeline import integer, day
from ..db import iso
from . import marketing_content, marketing_audience

TABLES={"brand":"crm_marketing_brands","campaign":"crm_marketing_campaigns","item":"crm_marketing_editorial_items"}
CHANNELS=("email","social","web","video")
STATES=("draft","prepared","archived")
MAX_ITEMS=100
MAX_REVISIONS=50
FIELDS={
    "brand":{"name","positioning","tone","language"},
    "campaign":{"name","objective","channel","start_on","end_on","segment_tag","brand_key","brand_revision","brand_digest"},
    "item":{"title","brief","planned_on","campaign_key","campaign_revision","campaign_digest"},
}

def identity(kind,key):
    if not isinstance(kind,str) or kind not in TABLES or not isinstance(key,str) or not re.fullmatch(kind+r"-[A-Za-z0-9_-]{1,80}",key):
        raise ValueError("Identité marketing fictive invalide")
    return key

def digest_row(row):
    return fingerprint({k:v for k,v in row.items() if k not in ("id","digest")})

def normalize(kind,data):
    if not isinstance(kind,str) or kind not in FIELDS or not isinstance(data,dict) or set(data)!=FIELDS[kind]:
        raise ValueError("Champs marketing invalides")
    if kind=="brand":
        language=data["language"]
        if language not in ("fr","en"): raise ValueError("Langue de préparation invalide")
        return {"name":clean(data["name"],120,True),"positioning":clean(data["positioning"],800,True),
                "tone":clean(data["tone"],160,True),"language":language}
    if kind=="campaign":
        start,end=day(data["start_on"]),day(data["end_on"])
        if start>end or data["channel"] not in CHANNELS: raise ValueError("Dates ou canal invalides")
        return {"name":clean(data["name"],160,True),"objective":clean(data["objective"],800,True),
                "channel":data["channel"],"start_on":start,"end_on":end,
                "segment_tag":clean(data["segment_tag"],50).casefold(),
                "brand_key":identity("brand",data["brand_key"]),"brand_revision":integer(data["brand_revision"],1,MAX_REVISIONS),
                "brand_digest":clean(data["brand_digest"],64,True)}
    return {"title":clean(data["title"],160,True),"brief":clean(data["brief"],1200,True),
            "planned_on":day(data["planned_on"]),"campaign_key":identity("campaign",data["campaign_key"]),
            "campaign_revision":integer(data["campaign_revision"],1,MAX_REVISIONS),
            "campaign_digest":clean(data["campaign_digest"],64,True)}

class Marketing:
    def __init__(self,db,crm):
        if db.kv_get("crm_demo_initialized")!="1":
            raise ValueError("Marketing uniquement dans la base fictive initialisée")
        self.crm=crm;self.conn=crm.conn
        with crm.transaction():
            for table in TABLES.values():
                self.conn.execute(f"""CREATE TABLE IF NOT EXISTS {table}(
                    id INTEGER PRIMARY KEY, entity_key TEXT NOT NULL, revision INTEGER NOT NULL CHECK(revision BETWEEN 1 AND 50),
                    state TEXT NOT NULL CHECK(state IN ('draft','prepared','archived')),
                    previous_digest TEXT, payload TEXT NOT NULL, created_at TEXT NOT NULL,digest TEXT NOT NULL,
                    UNIQUE(entity_key,revision))""")
                for op in ("UPDATE","DELETE"):
                    self.conn.execute(f"CREATE TRIGGER IF NOT EXISTS {table}_no_{op.lower()} BEFORE {op} ON {table} BEGIN SELECT RAISE(ABORT,'Immutable marketing evidence'); END")
                self.conn.execute(f"CREATE TRIGGER IF NOT EXISTS {table}_no_replace BEFORE INSERT ON {table} WHEN EXISTS(SELECT 1 FROM {table} WHERE id=NEW.id OR (entity_key=NEW.entity_key AND revision=NEW.revision)) BEGIN SELECT RAISE(ABORT,'Immutable marketing identity'); END")
            self.conn.execute("INSERT OR IGNORE INTO crm_schema_features VALUES ('marketing-g1',1)")
            marketing_content.install(self.conn)
            self.conn.execute("INSERT OR IGNORE INTO crm_schema_features VALUES ('marketing-g2-content',1)")

    def _history(self,kind,key):
        identity(kind,key)
        result=[];prev=None
        for raw in self.conn.execute("SELECT * FROM "+TABLES[kind]+" WHERE entity_key=? ORDER BY revision",(key,)):
            row=dict(raw)
            check_digest(row["digest"],digest_row(row))
            if row["revision"]!=len(result)+1 or row["previous_digest"]!=prev:
                raise Conflict("Chaîne marketing divergente")
            old=result[-1]["state"] if result else None
            if (old is None and row["state"]!="draft") or old=="archived" or row["state"] not in STATES:
                raise Conflict("Transition marketing historique invalide")
            data=json.loads(row.pop("payload"))
            if normalize(kind,data)!=data: raise Conflict("Données marketing non canoniques")
            if row["state"]!="draft" and (not result or result[-1]["data"]!=data or (row["state"]=="prepared" and old!="draft")):
                raise Conflict("Préparation marketing historique invalide")
            row["data"]=data;result.append(row);prev=row["digest"]
        return result

    def _reference(self,kind,data,current=False,prepared=False):
        if kind=="brand": return None
        parent="brand" if kind=="campaign" else "campaign"
        history=self._history(parent,data[parent+"_key"])
        revision=data[parent+"_revision"]
        if len(history)<revision: raise Conflict("Référence marketing absente")
        ref=history[revision-1]
        check_digest(data[parent+"_digest"],ref["digest"])
        if current and ref["revision"]!=history[-1]["revision"]: raise Conflict("Référence marketing périmée")
        if current and ref["state"]=="archived": raise Conflict("Référence marketing archivée")
        if prepared and ref["state"]!="prepared": raise Conflict("Référence marketing non préparée")
        if kind=="item":
            if not ref["data"]["start_on"]<=data["planned_on"]<=ref["data"]["end_on"]:
                raise Conflict("Date éditoriale hors campagne")
            self._reference("campaign",ref["data"],current=current,prepared=prepared)
        return ref

    def save(self,kind,key,revision,digest,state,data,confirm):
        confirmed(confirm);identity(kind,key);integer(revision,0,MAX_REVISIONS-1)
        if state not in STATES: raise ValueError("État marketing invalide")
        data=normalize(kind,data)
        with self.crm.transaction():
            history=self._history(kind,key)
            if revision!=len(history): raise Conflict("Révision marketing périmée")
            if revision==0:
                if digest is not None or state!="draft": raise Conflict("Création en brouillon uniquement")
                if self.conn.execute("SELECT COUNT(DISTINCT entity_key) FROM "+TABLES[kind]).fetchone()[0]>=MAX_ITEMS:
                    raise Conflict("Limite marketing atteinte")
            else:
                prior=history[-1];check_digest(digest,prior["digest"])
                if prior["state"]=="archived": raise Conflict("Historique archivé")
                if state!="draft" and (prior["data"]!=data or (state=="prepared" and prior["state"]!="draft")):
                    raise Conflict("Préparer ou archiver la version exacte")
            self._reference(kind,data,current=state!="archived",prepared=state=="prepared")
            row={"entity_key":key,"revision":revision+1,"state":state,"previous_digest":digest,
                 "payload":canonical(data),"created_at":iso()}
            row["digest"]=digest_row(row)
            columns=",".join(row);marks=",".join("?" for _ in row)
            ident=self.conn.execute("INSERT INTO "+TABLES[kind]+"("+columns+") VALUES ("+marks+")",tuple(row.values())).lastrowid
            return {"id":ident,**{k:v for k,v in row.items() if k!="payload"},"data":data}

    def history(self,kind,key):
        with self.crm.transaction():
            rows=self._history(kind,key)
            for row in rows:self._reference(kind,row["data"])
            return {"mode":"demo","authorization":False,"kind":kind,"versions":rows}

    def calendar(self,start,end,campaign_key,state):
        start,end=day(start),day(end)
        if start>end:raise ValueError("Intervalle calendrier inversé")
        if campaign_key is not None:identity("campaign",campaign_key)
        if state is not None and state not in STATES:raise ValueError("État calendrier invalide")
        board=self.board()
        if campaign_key is not None and not any(r["entity_key"]==campaign_key for r in board["campaigns"]):
            raise Conflict("Campagne inconnue")
        return {"mode":"demo","authorization":False,"start":start,"end":end,
                "items":[r for r in board["items"] if start<=r["data"]["planned_on"]<=end
                         and (campaign_key is None or r["data"]["campaign_key"]==campaign_key)
                         and (state is None or r["state"]==state)]}

    def review(self,*args):
        return marketing_content.save(self,*args)

    def review_history(self,key):
        with self.crm.transaction():
            return {"mode":"demo","authorization":False,"versions":marketing_content.history(self,key)}

    def handoff(self,key):
        return marketing_content.handoff(self,key)

    def board(self):
        with self.crm.transaction():
            result={"mode":"demo","authorization":False,"brands":[],"campaigns":[],"items":[]}
            for kind,table in TABLES.items():
                keys=[r[0] for r in self.conn.execute("SELECT DISTINCT entity_key FROM "+table+" ORDER BY entity_key")]
                if len(keys)>MAX_ITEMS: raise Conflict("Registre marketing hors limite")
                for key in keys:
                    history=self._history(kind,key)
                    for version in history:self._reference(kind,version["data"])
                    row=history[-1]
                    try:
                        self._reference(kind,row["data"],current=True,prepared=row["state"]=="prepared")
                        row["references_current"]=True
                    except Conflict:
                        row["references_current"]=False
                    if kind=="campaign":row["audience"]=marketing_audience.audience(self,row["data"]["segment_tag"],row["data"]["channel"])
                    if kind=="item":row["content_review"]=marketing_content.current(self,row)
                    result[{"brand":"brands","campaign":"campaigns","item":"items"}[kind]].append(row)
            result["items"].sort(key=lambda r:(r["data"]["planned_on"],r["entity_key"]))
            return result
