"""Stable cursor snapshots, explicit demo-only export, no paths or formula injection."""
import base64
import csv
import io
import json
from .pipeline import integer

SCOPES={
    "documents":("crm_billing_documents","id,plan_id,kind,original_id,revision,state,issue_seq,issued_at"),
    "versions":("crm_billing_versions","id,document_id,seq,digest,created_at"),
    "intents":("crm_billing_intents","id,document_id,digest,revision,state,created_at"),
    "events":("crm_billing_events","id,intent_id,event_key,digest,result,created_at"),
    "decisions":("crm_commercial_history","id,entity,entity_id,revision,event,digest,created_at"),
}
def history(b,kind,after=0,until=None,size=50):
    if not isinstance(kind,str) or kind not in SCOPES: raise ValueError("Historique inconnu")
    after=integer(after,0);size=integer(size,1,100)
    table,cols=SCOPES[kind]
    scope=" AND substr(event,1,8)='billing_'" if kind=="decisions" else ""
    with b.crm.transaction():
        maximum=b.conn.execute("SELECT COALESCE(MAX(id),0) FROM "+table).fetchone()[0]
        until=maximum if until is None else integer(until,0,maximum)
        if after>until: raise ValueError("Curseur invalide")
        rows=[dict(r) for r in b.conn.execute(f"SELECT {cols} FROM {table} WHERE id>? AND id<=?{scope} ORDER BY id LIMIT ?",(after,until,size+1))]
        more=len(rows)>size;rows=rows[:size]
        for r in rows:
            if kind=="documents":
                d=b.doc(r["id"]);r.update(number=d["number"],total_cents=d["version"]["data"]["total_cents"],currency="EUR")
            elif kind=="versions":
                v=b.c.read_version("crm_billing_versions",r["id"]);x=v["data"];r.update(net_cents=x["net_cents"],tax_cents=x["tax_cents"],total_cents=x["total_cents"],currency=x["currency"])
            elif kind=="intents":
                i=b.intent(r["id"]);x=i["data"];r.update(kind=x.get("kind","payment"),amount_cents=x["amount_cents"],currency="EUR",receipt_intent_id=x.get("receipt_intent_id"),credit_id=x.get("credit_id"),receipt_id="hq-demo-payment-"+str(i["id"]) if i["state"]=="succeeded" else None,signed_cents=(-x["amount_cents"] if x.get("kind")=="refund" else x["amount_cents"]) if i["state"]=="succeeded" else None)
        return {"schema_version":1,"mode":"demo","authorization":False,"kind":kind,"after":after,"until":until,"next_after":rows[-1]["id"] if more else None,"rows":rows}

def export_page(page,fmt):
    if fmt=="json": raw=json.dumps(page,ensure_ascii=False,sort_keys=True).encode("utf-8")
    elif fmt=="csv":
        out=io.StringIO(newline="")
        fields=["schema_version","mode","kind_scope"]+list(page["rows"][0]) if page["rows"] else ["schema_version","mode","kind_scope","id"]
        writer=csv.DictWriter(out,fieldnames=fields);writer.writeheader()
        def safe(x):
            if isinstance(x,str) and x.lstrip().startswith(("=","+","-","@","\t","\r")): return "'"+x
            return x
        for row in page["rows"]:
            writer.writerow({"schema_version":1,"mode":"demo","kind_scope":page["kind"],**{k:safe(v) for k,v in row.items()}})
        raw=out.getvalue().encode("utf-8-sig")
    else: raise ValueError("Format export inconnu")
    return {"filename":"facturation-demo-"+page["kind"]+"."+fmt,"data":base64.b64encode(raw).decode("ascii"),"next_after":page["next_after"],"until":page["until"]}
