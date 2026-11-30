"""Phase F: aggregate-only indicators on one isolated SQLite snapshot."""
from datetime import datetime
from ..db import DB
from .crm import CRM, Conflict
from .billing import Billing
from .pipeline import Pipeline
from .pipeline_analytics import rate

MONEY=("issued_cents","credit_cents","received_cents","refunded_cents",
       "net_received_cents","due_cents","refund_due_cents","draft_cents")
DOC_FIELDS={"issued_cents":"total_cents","credit_cents":"credit_cents",
            "received_cents":"received_cents","refunded_cents":"refunded_cents",
            "net_received_cents":"net_received_cents","due_cents":"due_cents",
            "refund_due_cents":"refund_due_cents"}

def summarize(db,start=None,end=None):
    if db.conn.in_transaction or db.kv_get("crm_demo_initialized")!="1":
        raise ValueError("Base de démonstration inactive ou transaction ouverte")
    copy=DB(":memory:")
    try:
        # One SQLite snapshot; native constructors may initialize empty feature
        # schemas on the clone, never on the live demo database.
        db.conn.backup(copy.conn)
        crm=CRM(copy)
        billing=Billing(copy,crm)
        pipeline=Pipeline(crm).board()
        board=billing.board()
        commercial=billing.c.board()
        totals={k:sum(o["billing_summary"][k] for o in board["orders"]) for k in MONEY}
        documents=[d["balance"] for d in board["documents"] if d["balance"] is not None]
        if any(totals[k]!=sum(d[v] for d in documents) for k,v in DOC_FIELDS.items()):
            raise Conflict("Indicateurs : rapprochement documents/commandes divergent")
        if totals["received_cents"]-totals["refunded_cents"]!=totals["net_received_cents"] or (
            totals["issued_cents"]-totals["credit_cents"]-totals["net_received_cents"]
            !=totals["due_cents"]-totals["refund_due_cents"]):
            raise Conflict("Indicateurs : rapprochement financier divergent")
        months={}
        for row in copy.conn.execute("SELECT recorded_at,amount_cents FROM sales"):
            month=datetime.fromisoformat(row["recorded_at"]).date().isoformat()[:7]
            m=months.setdefault(month,{"month":month,"received_cents":0,"refunded_cents":0,"net_received_cents":0,"receipt_count":0})
            n=row["amount_cents"]
            m["received_cents"]+=max(n,0)
            m["refunded_cents"]+=max(-n,0)
            m["net_received_cents"]+=n
            m["receipt_count"]+=1
        if any(sum(m[k] for m in months.values())!=totals[k] for k in ("received_cents","refunded_cents","net_received_cents")):
            raise Conflict("Indicateurs : rapprochement des reçus divergent")
        quotes={s:0 for s in ("draft","submitted","validated","accepted","refused","converted")}
        for q in commercial["quotes"]:
            quotes[q["state"]]+=1
        orders=board["orders"]
        if quotes["converted"]!=len(orders) or {q["id"] for q in commercial["quotes"] if q["state"]=="converted"}!={o["quote_id"] for o in orders}:
            raise Conflict("Indicateurs : conversion devis/commandes divergente")
        closed=quotes["accepted"]+quotes["converted"]+quotes["refused"]
        p=pipeline["stats"]
        stages=[{"id":s["id"],"name":s["name"],"kind":s["kind"],
                 "count":sum(o["stage_id"]==s["id"] for o in pipeline["opportunities"])}
                for s in pipeline["stages"]]
        contacts=copy.conn.execute("SELECT COUNT(*) FROM crm_contacts WHERE archived=0").fetchone()[0]
        organizations=copy.conn.execute("SELECT COUNT(*) FROM crm_organizations WHERE archived=0").fetchone()[0]
        from .indicator_periods import periods
        extended=periods(copy.conn,commercial,board,pipeline,totals,start,end)
        from .indicator_current import current
        extra=current(billing,commercial,board,totals,pipeline["today"])
        from .support_metrics import summarize_support
        extra["support"]=summarize_support(copy,crm)
        return {"schema_version":4,"mode":"demo","authorization":False,"currency":"EUR",
                "as_of":pipeline["today"],"scope":"all_demo_history","reconciled":True,
                "crm":{"active_contacts":contacts,"active_organizations":organizations},
                "pipeline":{"stats":p,"stages":stages,"horizons":pipeline["analytics"]["horizons"],
                            "closed_win_rate_bps":rate(p["won"],p["won"]+p["lost"])},
                "commercial":{"quotes":quotes,"accepted_rate_bps":rate(quotes["accepted"]+quotes["converted"],closed),
                              "orders":len(orders),"ordered_cents":sum(o["total_cents"] for o in orders),
                              "unbilled_orders":sum(o["plan_id"] is None for o in orders)},
                "finance":totals,"receipt_months":[months[k] for k in sorted(months)],**extended,**extra}
    finally:
        copy.conn.close()
