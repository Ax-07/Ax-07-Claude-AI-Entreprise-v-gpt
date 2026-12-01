"""Portable CRM v3 directory, including archived identities and durable opposition graph.
Not a backup, not a way to import authorization or legal evidence.
"""
import csv
import io
import json
from .store import CONTACT_FIELDS, ORG_FIELDS, clean, email_key, organization_key, profile_values, Conflict
from .exchange import HEADER, MAX, parse_json
from . import excel
from .. import suppression
from ...db import iso

KINDS={"organization","contact","suppression","edge","merge"}

def read(data):
    if not isinstance(data,bytes) or len(data)>1_000_000: raise ValueError("Invalid exchange size")
    try:
        reader=csv.reader(io.StringIO(data.decode("utf-8-sig"),newline=""),strict=True)
        if next(reader,None)!=HEADER: raise ValueError("Invalid v3 header")
        rows=[]
        for row in reader:
            if len(rows)>=MAX or len(row)!=3 or row[0]!="3" or row[1] not in KINDS: raise ValueError("Invalid v3 record")
            rows.append((row[1],parse_json(row[2])))
        return rows
    except csv.Error as e: raise ValueError("Malformed CSV") from e

def import_csv(crm,data,validate_email=email_key,validate_profile=lambda p:p):
    records=read(data)
    orgs={};contacts={};stops=set();edges=set();merges={}
    for kind,r in records:
        if kind=="organization":
            if set(r)!={"name","profile","archived"} or type(r["archived"]) is not bool: raise ValueError("Invalid organization")
            name=clean(r["name"],required=True);key=organization_key(name)
            if key in orgs: raise Conflict("Duplicate organization")
            orgs[key]=(name,profile_values(validate_profile(r["profile"]),ORG_FIELDS),r["archived"])
        elif kind=="contact":
            if set(r)!={"email","name","source","organization","profile","tags","archived"} or type(r["archived"]) is not bool or not isinstance(r["tags"],list) or len(r["tags"])>30: raise ValueError("Invalid contact")
            email=validate_email(r["email"])
            if email in contacts: raise Conflict("Duplicate contact")
            org=organization_key(clean(r["organization"],required=True)) if r["organization"] is not None else None
            contacts[email]=(clean(r["name"]),clean(r["source"],500,True),org,profile_values(validate_profile(r["profile"]),CONTACT_FIELDS),sorted({clean(t,50,True).casefold() for t in r["tags"]}),r["archived"])
        elif kind=="suppression":
            if set(r)!={"email"}: raise ValueError("Invalid opposition")
            email=validate_email(r["email"])
            if email in stops: raise Conflict("Duplicate opposition")
            stops.add(email)
        else:
            if set(r)!={"source","target"}: raise ValueError("Invalid relationship")
            a,b=validate_email(r["source"]),validate_email(r["target"])
            if a==b: raise Conflict("Self relationship")
            if kind=="edge":
                if (a,b) in edges: raise Conflict("Duplicate edge")
                edges.add((a,b))
            else:
                if a in merges: raise Conflict("Duplicate merge")
                merges[a]=b
    for email,(_,_,org,_,_,archived) in contacts.items():
        if org is not None and (org not in orgs or (orgs[org][2] and not archived)): raise Conflict("Invalid organization relationship")
    for a,b in merges.items():
        if a not in contacts or b not in contacts or not contacts[a][5]: raise Conflict("Invalid historical merge")
        seen={a};end=b
        while end in merges:
            if end in seen: raise Conflict("Merge cycle")
            seen.add(end);end=merges[end]
        if end in seen: raise Conflict("Merge cycle")
    # Edges may include historical addresses with no contact, but must never silently link
    # an existing identity in the destination. Standalone STOP is intentionally monotone.
    with crm.transaction():
        for email in {e for pair in edges for e in pair}|set(contacts):
            if crm.conn.execute("SELECT 1 FROM crm_contacts WHERE email=? UNION SELECT 1 FROM crm_identity_edges WHERE email=? OR peer=? UNION SELECT 1 FROM prospects WHERE lower(trim(email))=?",(email,email,email,email)).fetchone():
                raise Conflict("Existing identity relationship")
        oids={key:crm._organization(name,profile) for key,(name,profile,_) in orgs.items()}
        ids={}
        for email,(name,source,org,profile,tags,archived) in contacts.items():
            cid=crm._contact(email,name,oids.get(org),source,profile);ids[email]=cid
            if tags:
                crm.conn.executemany("INSERT INTO crm_tags VALUES (?,?)",[(cid,t) for t in tags])
            if tags or archived:
                before=crm._snapshot(cid)
                crm.conn.execute("UPDATE crm_contacts SET archived=?,revision=revision+1 WHERE id=?",(int(archived),cid))
                crm._history("contact",cid,2,"directory_import",before,crm._snapshot(cid))
        for key,(_,_,archived) in orgs.items():
            if archived:
                oid=oids[key];before=crm._org_snapshot(oid)
                crm.conn.execute("UPDATE crm_organizations SET archived=1,revision=revision+1 WHERE id=?",(oid,))
                crm._history("organization",oid,2,"directory_import",before,crm._org_snapshot(oid))
        for a,b in merges.items():
            crm.conn.execute("INSERT INTO crm_merges VALUES (?,?,?)",(ids[a],ids[b],iso()))
            end=b
            while end in merges: end=merges[end]
            crm.conn.execute("INSERT INTO crm_aliases VALUES (?,?)",(a,end))
            crm.conn.execute("INSERT OR IGNORE INTO crm_identity_edges VALUES (?,?)",(a,b))
        for a,b in edges:
            crm.conn.execute("INSERT OR IGNORE INTO crm_identity_edges VALUES (?,?)",(a,b))
        for email in stops: crm._suppress(email)
        suppression.enforce(crm.conn)
    return {"count":len(contacts),"organizations":len(orgs),"suppressions":len(stops),"merges":len(merges)}

def export_csv(crm):
    out=io.StringIO(newline="");w=csv.writer(out,quoting=csv.QUOTE_ALL);w.writerow(HEADER)
    count=0
    def emit(kind,data):
        nonlocal count
        count+=1
        if count>MAX: raise ValueError("Exchange limit exceeded")
        w.writerow(["3",kind,json.dumps(data,ensure_ascii=True,separators=(",",":"),allow_nan=False)])
    with crm.transaction():
        names={}
        for r in crm.conn.execute("SELECT * FROM crm_organizations ORDER BY id"):
            names[r["id"]]=r["name"];emit("organization",{"name":r["name"],"profile":{k:r[k] for k in ORG_FIELDS},"archived":bool(r["archived"])})
        for r in crm.conn.execute("SELECT * FROM crm_contacts ORDER BY id"):
            snap=crm._snapshot(r["id"])
            emit("contact",{"email":r["email"],"name":r["name"],"source":r["source"],"organization":names.get(r["organization_id"]),"profile":{k:r[k] for k in CONTACT_FIELDS},"tags":snap["tags"],"archived":bool(r["archived"])})
        for r in crm.conn.execute("SELECT email FROM crm_suppressions UNION SELECT lower(trim(email)) FROM prospects WHERE status='stop' ORDER BY 1"): emit("suppression",{"email":r[0]})
        for a,b in crm.conn.execute("SELECT email,peer FROM crm_identity_edges ORDER BY email,peer"): emit("edge",{"source":a,"target":b})
        for a,b in crm.conn.execute("SELECT a.email,b.email FROM crm_merges m JOIN crm_contacts a ON a.id=m.source_id JOIN crm_contacts b ON b.id=m.target_id ORDER BY m.source_id"): emit("merge",{"source":a,"target":b})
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
        out=io.BytesIO();book.save(out);data=out.getvalue()
        if len(data)>1_000_000: raise ValueError("Exchange size exceeded")
        return data
    finally: book.close()
