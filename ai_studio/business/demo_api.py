"""Only fictitious CRM data, scoped to a server-owned temporary DB."""
import base64
import csv
import io
from .crm import CRM, Conflict
from .crm.store import email_key
from .crm import excel
from ..db import DB

def fictional(email):
    email=email_key(email)
    if not email.endswith(".invalid"):
        raise ValueError("Adresse fictive .invalid obligatoire")
    return email

def dispatch(path, method, query, body):
    db=DB(path)
    try:
        crm=CRM(db)
        if not db.kv_get("crm_demo_initialized"):
            with crm.transaction():
                crm._contact("demo@example.invalid","Contact fictif",None,"demo")
                db.conn.execute("INSERT INTO kv(k,v) VALUES ('crm_demo_initialized','1')")
        if method=="GET":
            rows=crm.search(query,200)
            return {"mode":"demo","contacts":[{**crm._snapshot(r["id"]),"opposed":crm.is_suppressed(r["email"])} for r in rows]}
        action=body.get("action")
        if action=="create":
            return {"id":crm.contact(fictional(body.get("email")),body.get("name",""),source="demo")}
        if action=="update":
            return {"revision":crm.update_contact(body.get("id"),body.get("revision"),name=body.get("name"))}
        if action=="tags":
            return {"revision":crm.tags(body.get("id"),body.get("revision"),body.get("tags"))}
        if action=="suppress":
            crm.suppress(fictional(body.get("email")))
            return {"ok":True}
        if action=="archive":
            crm.archive(body.get("id"),body.get("revision"))
            return {"ok":True}
        if action=="merge":
            return {"revision":crm.merge(body.get("target"),body.get("target_revision"),body.get("source"),body.get("source_revision"))}
        if action=="history":
            return {"history":crm.history(body.get("id"))}
        if action in ("import_csv","import_xlsx"):
            encoded=body.get("data")
            if not isinstance(encoded,str) or len(encoded)>80_000:
                raise ValueError("Fichier de démonstration limité à 60 ko")
            data=base64.b64decode(encoded,validate=True)
            if action=="import_xlsx":
                data=excel.to_csv(data)
            try:
                reader=csv.reader(io.StringIO(data.decode("utf-8-sig"),newline=""),strict=True)
                next(reader,None)
                for row in reader:
                    if not row: raise ValueError("Invalid row")
                    fictional(row[0])
                return {"count":crm.import_csv(data)}
            except csv.Error as e:
                raise ValueError("CSV invalide") from e
        if action in ("export_csv","export_xlsx"):
            data=excel.export_xlsx(crm) if action=="export_xlsx" else crm.export_csv()
            return {"data":base64.b64encode(data).decode("ascii")}
        raise ValueError("Opération de démonstration inconnue")
    finally:
        db.conn.close()
