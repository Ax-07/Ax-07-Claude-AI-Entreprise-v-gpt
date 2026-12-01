"""Audit H2 : preuve historique, jamais une autorisation réutilisable."""
import re
from ..models import fields, ident, integer, label, require

KEYS=("id","project_id","revision","digest","status","created","approved","rejected","applied","applied_revision")
MAX_AUDIT=5000
SHA=re.compile("[0-9a-f]{64}")


def snapshot(conn,pid=None):
    tables={r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name IN ('studio_arrangements','studio_arrangement_audit')")}
    records={}
    for table in ("studio_arrangement_audit","studio_arrangements"):
        if table not in tables:
            continue
        sql="SELECT "+",".join(KEYS)+" FROM "+table
        if pid is not None:
            rows=conn.execute(sql+" WHERE project_id=?",(ident(pid),))
        else:
            rows=conn.execute(sql)
        for row in rows:
            record=dict(row)
            require(record["id"] not in records,"Identifiant d’audit dupliqué")
            records[record["id"]]=record
            require(len(records)<=MAX_AUDIT,"Audit trop volumineux")
    return sorted(records.values(),key=lambda r:(r["created"],r["id"]),reverse=True)


def validate_audit(records,projects):
    require(isinstance(records,list) and len(records)<=MAX_AUDIT,"Audit invalide")
    heads={p["id"]:p["head"] for p in projects}
    seen=set()
    for r in records:
        fields(r,KEYS)
        aid=ident(r["id"]);pid=ident(r["project_id"])
        require(aid not in seen and pid in heads,"Référence d’audit invalide")
        seen.add(aid)
        rev=integer(r["revision"],1,heads[pid])
        require(isinstance(r["digest"],str) and SHA.fullmatch(r["digest"]),"Empreinte d’audit invalide")
        status=r["status"]
        require(isinstance(status,str) and status in ("pending","approved","rejected","applied"),"État d’audit invalide")
        label(r["created"],100)
        for key in ("approved","rejected","applied"):
            if r[key] is not None:
                label(r[key],100)
        if status=="applied":
            require(r["approved"] is not None and r["applied"] is not None and r["rejected"] is None,
                    "Application d’audit incohérente")
            require(integer(r["applied_revision"],1,heads[pid])==rev+1,"Révision d’audit incohérente")
        else:
            require(r["applied"] is None and r["applied_revision"] is None,"Audit non appliqué incohérent")
            require((r["rejected"] is not None)==(status=="rejected"),"Rejet d’audit incohérent")
            require(status!="pending" or r["approved"] is None,"Approbation d’audit incohérente")
            require(status!="approved" or r["approved"] is not None,"Approbation d’audit absente")


def restore(conn,records):
    if not records:
        return
    conn.execute("""CREATE TABLE IF NOT EXISTS studio_arrangement_audit(
        id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES studio_projects(id),
        revision INTEGER NOT NULL,digest TEXT NOT NULL,status TEXT NOT NULL,created TEXT NOT NULL,
        approved TEXT,rejected TEXT,applied TEXT,applied_revision INTEGER)""")
    for record in records:
        conn.execute("INSERT INTO studio_arrangement_audit VALUES(?,?,?,?,?,?,?,?,?,?)",
                     tuple(record[k] for k in KEYS))
