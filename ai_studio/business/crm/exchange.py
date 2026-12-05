"""CRM v2 exchange, create-only atomic import. Not a backup or consent proof."""
import csv
import io
import json
from .store import CONTACT_FIELDS, ORG_FIELDS, clean, email_key, organization_key, profile_values, Conflict
from . import excel

HEADER=["version","record","payload_json"]
MAX=1000

def parse_json(s):
    def pairs(items):
        d={}
        for k,v in items:
            if k in d: raise ValueError("Duplicate JSON key")
            d[k]=v
        return d
    try:
        v=json.loads(s,object_pairs_hook=pairs,parse_constant=lambda v: (_ for _ in ()).throw(ValueError("Invalid JSON constant")))
    except (ValueError,RecursionError) as e: raise ValueError("Invalid record JSON") from e
    if not isinstance(v,dict) or not s.startswith("{"): raise ValueError("Object required")
    return v

def read(data):
    if not isinstance(data,bytes) or len(data)>1_000_000: raise ValueError("Invalid exchange size")
    try:
        reader=csv.reader(io.StringIO(data.decode("utf-8-sig"),newline=""),strict=True)
        if next(reader,None)!=HEADER: raise ValueError("Invalid v2 header")
        rows=[]
        for row in reader:
            if len(rows)>=MAX or len(row)!=3 or row[0]!="2" or row[1] not in ("organization","contact"):
                raise ValueError("Invalid v2 record")
            rows.append((row[1],parse_json(row[2])))
        return rows
    except csv.Error as e: raise ValueError("Malformed CSV") from e

def import_csv(crm,data,validate_email=email_key,validate_profile=lambda p:p):
    records=read(data)
    organizations=[];contacts=[]
    for kind,r in records:
        if kind=="organization":
            if set(r)!={"name","profile"}: raise ValueError("Invalid organization record")
            organizations.append((clean(r["name"],required=True),profile_values(validate_profile(r["profile"]),ORG_FIELDS)))
        else:
            if set(r)!={"email","name","source","organization","profile","tags","opposed"}: raise ValueError("Invalid contact record")
            if type(r["opposed"]) is not bool or not isinstance(r["tags"],list) or len(r["tags"])>30: raise ValueError("Invalid tags or opposition")
            tags=sorted({clean(t,50,True).casefold() for t in r["tags"]})
            org=r["organization"]
            if org is not None: org=clean(org,required=True)
            contacts.append((validate_email(r["email"]),clean(r["name"]),clean(r["source"],500,True),org,
                             profile_values(validate_profile(r["profile"]),CONTACT_FIELDS),tags,r["opposed"]))
    with crm.transaction():
        orgs={}
        for name,profile in organizations:
            oid=crm._organization(name,profile)
            orgs[organization_key(name)]=oid
        for email,name,source,org,profile,tags,opposed in contacts:
            if org is not None and organization_key(org) not in orgs:
                raise Conflict("Organization must be present in this exchange")
            cid=crm._contact(email,name,orgs.get(organization_key(org)) if org is not None else None,source,profile)
            if tags:
                before=crm._snapshot(cid)
                crm.conn.executemany("INSERT INTO crm_tags VALUES (?,?)",[(cid,t) for t in tags])
                crm.conn.execute("UPDATE crm_contacts SET revision=revision+1 WHERE id=?",(cid,))
                crm._history("contact",cid,2,"tags_import",before,crm._snapshot(cid))
            if opposed: crm._suppress(email)
    return {"count":len(contacts),"organizations":len(organizations)}

def export_csv(crm):
    out=io.StringIO(newline="")
    writer=csv.writer(out,quoting=csv.QUOTE_ALL)
    writer.writerow(HEADER)
    def emit(kind,data):
        # JSON object begins with '{', never a spreadsheet formula. All text is encoded, not evaluated.
        writer.writerow(["2",kind,json.dumps(data,ensure_ascii=True,separators=(",",":"),allow_nan=False)])
    with crm.transaction():
        orgs=[dict(r) for r in crm.conn.execute("SELECT * FROM crm_organizations WHERE archived=0 ORDER BY id LIMIT 1001")]
        contacts=[dict(r) for r in crm.conn.execute("SELECT * FROM crm_contacts WHERE archived=0 ORDER BY id LIMIT 1001")]
        if len(orgs)+len(contacts)>MAX: raise ValueError("Exchange limit exceeded")
        names={r["id"]:r["name"] for r in orgs}
        for r in orgs: emit("organization",{"name":r["name"],"profile":{k:r[k] for k in ORG_FIELDS}})
        for r in contacts:
            snap=crm._snapshot(r["id"])
            if r["organization_id"] is not None and r["organization_id"] not in names: raise Conflict("Invalid affiliation")
            emit("contact",{"email":r["email"],"name":r["name"],"source":r["source"],
                 "organization":names.get(r["organization_id"]),"profile":{k:r[k] for k in CONTACT_FIELDS},
                 "tags":snap["tags"],"opposed":crm.is_suppressed(r["email"])})
    data=out.getvalue().encode("utf-8")
    if len(data)>1_000_000: raise ValueError("Exchange size exceeded")
    return data

def export_xlsx(crm):
    openpyxl,_=excel.dependencies()
    book=openpyxl.Workbook()
    try:
        for row in csv.reader(io.StringIO(export_csv(crm).decode("utf-8"))):
            if any(len(v)>32767 for v in row): raise ValueError("Excel cell too large")
            book.active.append(row)
            for cell in book.active[book.active.max_row]: cell.data_type="s"
        out=io.BytesIO();book.save(out)
        data=out.getvalue()
        if len(data)>1_000_000: raise ValueError("Exchange size exceeded")
        return data
    finally: book.close()
