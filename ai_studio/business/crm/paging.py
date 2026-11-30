"""Bounded SQL pagination with global filters and deterministic order."""
from .store import clean, CONTACT_KINDS

def page(crm, options):
    if not isinstance(options,dict) or not options.keys() <= {"entity","page","size","query","archived","kind","status","opposed","organization","sort"}:
        raise ValueError("Invalid page options")
    entity=options.get("entity","contact")
    n,size=options.get("page",1),options.get("size",50)
    if type(n) is not int or type(size) is not int or not 1<=n<=100000 or not 1<=size<=100:
        raise ValueError("Invalid page bounds")
    query=clean(options.get("query",""))
    archived=options.get("archived")
    if archived is not None and type(archived) is not bool:
        raise ValueError("Invalid archive filter")
    args=[]; clauses=[]
    if entity=="contact":
        base="crm_contacts c LEFT JOIN crm_organizations o ON o.id=c.organization_id"
        select="c.*"
        alias="c"
        clauses.append("(instr(lower(c.name),lower(?))>0 OR instr(c.email,lower(?))>0 OR instr(lower(c.first_name),lower(?))>0 OR instr(lower(c.function),lower(?))>0 OR instr(lower(c.sector),lower(?))>0 OR instr(lower(coalesce(o.name,'')),lower(?))>0 OR EXISTS(SELECT 1 FROM crm_tags t WHERE t.contact_id=c.id AND instr(lower(t.tag),lower(?))>0))")
        args.extend([query]*7)
        for key,allowed in (("kind",CONTACT_KINDS),("status",{"nouveau","qualifie","actif","inactif"})):
            value=options.get(key,"")
            if value:
                if not isinstance(value,str) or value not in allowed: raise ValueError("Invalid filter")
                clauses.append("c."+key+"=?");args.append(value)
        opposed=options.get("opposed","")
        if opposed not in ("","yes","no"): raise ValueError("Invalid opposition filter")
        if opposed: clauses.append(("NOT " if opposed=="no" else "")+"(EXISTS(SELECT 1 FROM crm_blocked_emails b WHERE b.email=c.email) OR EXISTS(SELECT 1 FROM prospects p WHERE lower(trim(p.email))=c.email AND p.status='stop'))")
        org=options.get("organization","")
        if org=="none": clauses.append("c.organization_id IS NULL")
        elif org!="":
            if type(org) is not int or org<1: raise ValueError("Invalid organization filter")
            clauses.append("c.organization_id=?");args.append(org)
        orders={"id":"c.id","name":"c.name COLLATE NOCASE,c.id","email":"c.email,c.id","revision":"c.revision DESC,c.id"}
    elif entity=="organization":
        if set(options)&{"kind","status","opposed","organization"}: raise ValueError("Invalid organization filters")
        base="crm_organizations o";alias="o"
        select="o.*, (SELECT count(*) FROM crm_contacts c WHERE c.organization_id=o.id AND c.archived=0) AS active_contacts"
        clauses.append("(instr(lower(o.name),lower(?))>0 OR instr(lower(o.sector),lower(?))>0 OR instr(lower(o.kind),lower(?))>0 OR instr(lower(o.website),lower(?))>0)")
        args.extend([query]*4)
        orders={"id":"o.id","name":"o.name COLLATE NOCASE,o.id","revision":"o.revision DESC,o.id"}
    else: raise ValueError("Invalid entity")
    if archived is not None:
        clauses.append(alias+".archived=?");args.append(int(archived))
    order=options.get("sort","id")
    if not isinstance(order,str) or order not in orders: raise ValueError("Invalid sort")
    where=" FROM "+base+" WHERE "+" AND ".join(clauses)
    with crm.transaction():
        total=crm.conn.execute("SELECT count(*)"+where,args).fetchone()[0]
        rows=[dict(r) for r in crm.conn.execute("SELECT "+select+where+" ORDER BY "+orders[order]+" LIMIT ? OFFSET ?",[*args,size,(n-1)*size])]
        if entity=="contact":
            rows=[{**crm._snapshot(r["id"]),"opposed":crm.is_suppressed(r["email"]),
                   "organization_name": crm._org_snapshot(r["organization_id"])["name"] if r["organization_id"] is not None else "",
                   "organization_archived": bool(crm._org_snapshot(r["organization_id"])["archived"]) if r["organization_id"] is not None else False} for r in rows]
    return {"rows":rows,"page":n,"size":size,"total":total,"has_next":n*size<total}
