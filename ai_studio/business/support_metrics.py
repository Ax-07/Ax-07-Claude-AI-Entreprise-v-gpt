"""Aggregate only validated simulated support projections on F's memory snapshot."""
from .pipeline_analytics import rate

def summarize_support(db,crm):
    out={"delivered_orders":0,"responded_orders":0,"satisfied_orders":0,"dissatisfied_orders":0,
         "open_tickets":0,"in_progress_tickets":0,"resolved_tickets":0,"closed_tickets":0}
    if db.conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='crm_support_deliveries'").fetchone():
        from .support import Support
        s=Support(db,crm)
        after=0
        while True:
            page=s.board(after)
            for o in page["orders"]:
                current=o["current"]
                out["delivered_orders"]+=int(current["delivery"] is not None)
                feedback=current["feedback"]
                if feedback is not None:
                    out["responded_orders"]+=1
                    out["satisfied_orders" if feedback["satisfied"] else "dissatisfied_orders"]+=1
                for t in o["tickets"]: out[t["state"]+"_tickets"]+=1
            if page["next_after"] is None: break
            after=page["next_after"]
    out["satisfaction_demo_bps"]=rate(out["satisfied_orders"],out["responded_orders"])
    out["response_demo_bps"]=rate(out["responded_orders"],out["delivered_orders"])
    return out
