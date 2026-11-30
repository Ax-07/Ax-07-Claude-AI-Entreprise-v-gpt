"""Read-only local rights dossier. All sections bounded and scoped to actual CRM merges."""
import json
from .evidence import GROUP, group_ids
from . import evidence, retention

SECTIONS=("contacts","organizations","history","legal","retention","merges","oppositions",
          "prospects","messages","outgoing","documents","sales")
# Fixed queries only, no user-controlled identifiers.
SPECS={
    "contacts":("crm_contacts c","c.id","c.*","c.id IN (SELECT id FROM linked)"),
    "organizations":("crm_organizations o","o.id","o.*","o.id IN (SELECT organization_id FROM crm_contacts WHERE id IN (SELECT id FROM linked))"),
    "history":("crm_history h LEFT JOIN crm_history_details d ON h.id=d.id","h.id","h.*,d.before_json,d.after_json","h.entity='contact' AND h.entity_id IN (SELECT id FROM linked)"),
    "legal":("crm_legal_evidence e","e.id","e.*","e.contact_id IN (SELECT id FROM linked)"),
    "retention":("crm_retention_reviews r","r.id","r.*","r.contact_id IN (SELECT id FROM linked)"),
    "merges":("crm_merges m","m.source_id","m.*","m.source_id IN (SELECT id FROM linked)"),
    "oppositions":("crm_suppressions s","s.rowid","s.email,s.created_at","s.email IN (SELECT email FROM crm_contacts WHERE id IN (SELECT id FROM linked))"),
    "prospects":("prospects p","p.id","p.id,p.status,p.created_at,p.updated_at,p.first_contact_at,p.last_contact_at,p.replied_at","lower(trim(p.email)) IN (SELECT email FROM crm_contacts WHERE id IN (SELECT id FROM linked))"),
    "messages":("inbox i","i.id","i.id,i.status,i.received_at,i.recorded_at,i.task_id","lower(trim(i.from_addr)) IN (SELECT email FROM crm_contacts WHERE id IN (SELECT id FROM linked))"),
    "sales":("sales s","s.rowid","s.id,s.created_at,s.recorded_at,s.livemode,s.task_id","lower(trim(s.customer_email)) IN (SELECT email FROM crm_contacts WHERE id IN (SELECT id FROM linked))"),
}
MAX_EXPORT_BYTES=8_000_000
MAX_EXPORT_ROWS=20000

def validate(cid,section,after,size):
    if type(cid) is not int or not 1<=cid<=9223372036854775807:
        raise ValueError("Invalid contact identity")
    if not isinstance(section,str) or section not in SECTIONS:
        raise ValueError("Invalid dossier section")
    if type(after) is not int or not 0<=after<=9223372036854775807:
        raise ValueError("Invalid dossier cursor")
    if type(size) is not int or not 1<=size<=100:
        raise ValueError("Invalid dossier page size")

def _page(crm,cid,section,after,size):
    validate(cid,section,after,size)
    group_ids(crm,cid)
    rows=[];cursor=None
    if section in ("outgoing","documents"):
        # Scan bounded chunks without relying on SQLite JSON extensions or opening files.
        emails={r[0] for r in crm.conn.execute(GROUP+"SELECT email FROM crm_contacts WHERE id IN (SELECT id FROM linked)",(cid,))}
        scanned=0
        for r in crm.conn.execute("SELECT id,payload,status,created_at,decided_at,task_id FROM approvals WHERE action='send_email' AND status='executed' AND id>? ORDER BY id LIMIT 1000",(after,)):
            scanned+=1;cursor=r["id"]
            try: p=json.loads(r["payload"])
            except (ValueError,TypeError,RecursionError): continue
            if not isinstance(p,dict): continue
            to=p.get("to")
            if not isinstance(to,str) or to.strip().lower() not in emails: continue
            item={k:r[k] for k in ("id","status","created_at","decided_at","task_id")}
            if section=="documents":
                import re
                digest=p.get("attachment_sha256")
                if not p.get("attachment") or not isinstance(digest,str) or not re.fullmatch(r"[0-9a-f]{64}",digest): continue
                item["sha256"]=digest
            rows.append(item)
            if len(rows)==size: break
        if scanned<1000 and len(rows)<size: cursor=None
    else:
        table,key,columns,where=SPECS[section]
        q=GROUP+"SELECT "+key+" AS _cursor,"+columns+" FROM "+table+" WHERE ("+where+") AND "+key+">? ORDER BY "+key+" LIMIT ?"
        result=list(crm.conn.execute(q,(cid,after,size+1)))
        if len(result)>size: cursor=result[size-1]["_cursor"]
        for r in result[:size]:
            item=dict(r);item.pop("_cursor")
            if section=="contacts":
                item=crm._snapshot(item["id"]);item["opposed"]=crm.is_suppressed(item["email"])
            rows.append(item)
    return {"contact_id":cid,"section":section,"rows":rows,"next_after":cursor,
            "policy_version":retention.POLICY_VERSION,"authorization":False}

def page(crm,cid,section="contacts",after=0,size=25):
    with crm.transaction():
        return _page(crm,cid,section,after,size)

def export(crm,cid):
    """Complete coherent metadata export within explicit size bound; never silently truncate."""
    sections={}
    total=0;encoded_size=0
    with crm.transaction():
        for section in SECTIONS:
            after=0;rows=[]
            while True:
                p=_page(crm,cid,section,after,100)
                for item in p["rows"]:
                    total+=1
                    encoded_size+=len(json.dumps(item,ensure_ascii=True,allow_nan=False).encode("utf-8"))+2
                    if total>MAX_EXPORT_ROWS or encoded_size>MAX_EXPORT_BYTES:
                        raise ValueError("Dossier trop volumineux : exporter les pages séparément")
                    rows.append(item)
                if p["next_after"] is None: break
                after=p["next_after"]
            sections[section]=rows
        data={"format":"command-hq-crm-rights","version":1,"contact_id":cid,
              "policy_version":retention.POLICY_VERSION,"authorization":False,"sections":sections}
        raw=json.dumps(data,ensure_ascii=True,allow_nan=False,separators=(",",":")).encode("utf-8")
        if len(raw)>MAX_EXPORT_BYTES: raise ValueError("Dossier trop volumineux : exporter les pages séparément")
        return raw
