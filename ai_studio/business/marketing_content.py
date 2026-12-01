"""G2 editorial text review: local evidence only, never R07 or publication."""
import unicodedata
from .commercial import confirmed, check_digest, fingerprint
from .crm import Conflict
from .crm.store import clean
from .pipeline import integer
from ..db import iso

TABLE="crm_marketing_content_reviews"
MAX=50
def install(conn):
    if not conn.in_transaction: raise RuntimeError("Transactional marketing schema required")
    conn.execute("""CREATE TABLE IF NOT EXISTS crm_marketing_content_reviews(
        id INTEGER PRIMARY KEY,item_key TEXT NOT NULL,revision INTEGER NOT NULL CHECK(revision BETWEEN 1 AND 50),
        item_revision INTEGER NOT NULL,item_digest TEXT NOT NULL,
        state TEXT NOT NULL CHECK(state IN ('draft','approved','rejected')),
        body TEXT NOT NULL,reason TEXT NOT NULL,previous_digest TEXT,created_at TEXT NOT NULL,digest TEXT NOT NULL,
        UNIQUE(item_key,revision))""")
    for op in ("UPDATE","DELETE"):
        conn.execute(f"CREATE TRIGGER IF NOT EXISTS {TABLE}_no_{op.lower()} BEFORE {op} ON {TABLE} BEGIN SELECT RAISE(ABORT,'Immutable editorial evidence'); END")
    conn.execute(f"CREATE TRIGGER IF NOT EXISTS {TABLE}_no_replace BEFORE INSERT ON {TABLE} WHEN EXISTS(SELECT 1 FROM {TABLE} WHERE id=NEW.id OR (item_key=NEW.item_key AND revision=NEW.revision)) BEGIN SELECT RAISE(ABORT,'Immutable editorial identity'); END")

def text_body(value):
    if not isinstance(value,str) or not value.strip() or len(value)>12000 or any(unicodedata.category(c) in ("Cc","Cf") and c not in "\n\r\t" for c in value):
        raise ValueError("Contenu éditorial fictif invalide")
    return value

def digest(row):
    return fingerprint({k:v for k,v in row.items() if k not in ("id","digest")})

def history(m,key):
    items=m._history("item",key)
    result=[]
    for raw in m.conn.execute("SELECT * FROM "+TABLE+" WHERE item_key=? ORDER BY revision",(key,)):
        r=dict(raw);check_digest(r["digest"],digest(r))
        prev=result[-1] if result else None
        if r["revision"]!=len(result)+1 or r["previous_digest"]!=(prev["digest"] if prev else None) or not 1<=r["item_revision"]<=len(items):
            raise Conflict("Chaîne éditoriale divergente")
        anchor=items[r["item_revision"]-1]
        check_digest(r["item_digest"],anchor["digest"])
        if anchor["state"]!="prepared": raise Conflict("Ancre éditoriale non préparée")
        m._reference("item",anchor["data"],prepared=True)
        text_body(r["body"])
        if r["state"]=="draft":
            if r["reason"] or (prev and r["item_revision"]<prev["item_revision"]): raise Conflict("Brouillon historique invalide")
        elif r["state"] in ("approved","rejected"):
            if not prev or prev["state"]!="draft" or any(prev[k]!=r[k] for k in ("body","item_revision","item_digest")):
                raise Conflict("Décision éditoriale historique divergente")
            clean(r["reason"],500,True)
        else: raise Conflict("État éditorial inconnu")
        result.append(r)
    return result

def current(m,item):
    rows=history(m,item["entity_key"])
    if not rows:return None
    r=rows[-1]
    return {**r,"current":item["state"]=="prepared" and item["references_current"] and r["item_digest"]==item["digest"],"authorization":False}

def save(m,key,item_revision,item_digest,revision,expected,state,body,reason,confirm):
    confirmed(confirm);integer(revision,0,MAX-1);integer(item_revision,1,50)
    if state not in ("draft","approved","rejected"):raise ValueError("Décision éditoriale invalide")
    body=text_body(body);reason=clean(reason,500,state!="draft")
    if state=="draft" and reason:raise ValueError("Motif réservé à la décision")
    with m.crm.transaction():
        items=m._history("item",key)
        if not items or items[-1]["revision"]!=item_revision or items[-1]["state"]!="prepared":
            raise Conflict("Version éditoriale préparée courante requise")
        item=items[-1];check_digest(item_digest,item["digest"])
        m._reference("item",item["data"],current=True,prepared=True)
        rows=history(m,key);prev=rows[-1] if rows else None
        if len(rows)!=revision:raise Conflict("Révision de contenu périmée")
        if prev:check_digest(expected,prev["digest"])
        elif expected is not None:raise Conflict("Empreinte de création invalide")
        if state!="draft" and (not prev or prev["state"]!="draft" or prev["item_digest"]!=item_digest or prev["body"]!=body):
            raise Conflict("Décider le texte exact du brouillon courant")
        row={"item_key":key,"revision":revision+1,"item_revision":item_revision,"item_digest":item_digest,
             "state":state,"body":body,"reason":reason,"previous_digest":expected,"created_at":iso()}
        row["digest"]=digest(row)
        keys=",".join(row);marks=",".join("?" for _ in row)
        ident=m.conn.execute("INSERT INTO "+TABLE+"("+keys+") VALUES ("+marks+")",tuple(row.values())).lastrowid
        return {"id":ident,**row,"authorization":False}

def handoff(m,key):
    """Closed local document, not a workflow request or a media reference."""
    with m.crm.transaction():
        rows=m._history("item",key)
        if not rows or rows[-1]["state"]!="prepared":raise Conflict("Contenu préparé requis")
        item=rows[-1];campaign=m._reference("item",item["data"],current=True,prepared=True)
        brand=m._reference("campaign",campaign["data"],current=True,prepared=True)
        reviews=history(m,key)
        if not reviews or reviews[-1]["state"]!="approved" or reviews[-1]["item_digest"]!=item["digest"]:
            raise Conflict("Texte courant approuvé localement requis")
        r=reviews[-1]
        data={"schema_version":1,"kind":"marketing_editorial_fixture","mode":"demo",
              "item":{"key":key,"revision":item["revision"],"digest":item["digest"]},
              "campaign":{"key":campaign["entity_key"],"revision":campaign["revision"],"digest":campaign["digest"]},
              "brand":{"key":brand["entity_key"],"revision":brand["revision"],"digest":brand["digest"]},
              "review":{"revision":r["revision"],"digest":r["digest"]},
              "title":item["data"]["title"],"body":r["body"],"planned_on":item["data"]["planned_on"],
              "channel":campaign["data"]["channel"],"authorization":False,"external_effect":False,
              "media_references":[],"automation_receipts":[]}
        return {**data,"digest":fingerprint(data)}
