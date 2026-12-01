"""Current order cohorts and receivable ageing from already validated native projections."""
from datetime import date
from .crm import Conflict
from .indicator_periods import stamp
from .deliverable_review import read

AGING=(("future","Non échue"),("today","Échéance aujourd'hui"),("d1_30","Retard 1 à 30 jours"),("d31_60","Retard 31 à 60 jours"),("d61_90","Retard 61 à 90 jours"),("d91_plus","Retard supérieur à 90 jours"))
KEYS=("issued_cents","credit_cents","received_cents","refunded_cents","net_received_cents","due_cents","refund_due_cents","draft_cents")
def ageing(documents,today,expected):
    now=date.fromisoformat(today)
    rows={key:{"key":key,"label":label,"count":0,"due_cents":0} for key,label in AGING}
    for doc in documents:
        bal=doc["balance"]
        if not bal or not bal["due_cents"]: continue
        days=(now-date.fromisoformat(doc["version"]["data"]["due_on"])).days
        key="future" if days<0 else "today" if days==0 else "d1_30" if days<=30 else "d31_60" if days<=60 else "d61_90" if days<=90 else "d91_plus"
        rows[key]["count"]+=1
        rows[key]["due_cents"]+=bal["due_cents"]
    if sum(x["due_cents"] for x in rows.values())!=expected: raise Conflict("Échéances non réconciliées")
    return list(rows.values())

def current(billing,commercial,board,totals,today):
    cohorts={}
    by_id={o["id"]:o for o in commercial["orders"]}
    if set(by_id)!={o["id"] for o in board["orders"]}: raise Conflict("Commandes divergentes")
    quality={"orders_with_review":0,"approved":0,"rejected":0,"pending":0,"without_review":0}
    for o in board["orders"]:
        m=stamp(o["created_at"]).isoformat()[:7]
        c=cohorts.setdefault(m,{"month":m,"orders":0,"ordered_cents":0,"unbilled":0,"quality_approved":0,**dict.fromkeys(KEYS,0)})
        c["orders"]+=1;c["ordered_cents"]+=o["total_cents"]
        c["unbilled"]+=int(o["plan_id"] is None)
        for k in KEYS: c[k]+=o["billing_summary"][k]
        reviews=by_id[o["id"]]["deliverables"]
        if not reviews: quality["without_review"]+=1;continue
        quality["orders_with_review"]+=1
        # The latest version is the current quality outcome, not the number
        # of historical reviews. Verify it through the existing native port.
        checked=read(billing.c,o["id"],reviews[-1]["id"])
        decision=checked["decision"]
        verdict=decision["verdict"] if decision else None
        quality[{None:"pending","approve":"approved","reject":"rejected"}[verdict]]+=1
        c["quality_approved"]+=int(verdict=="approve")
    if any(sum(c[k] for c in cohorts.values())!=totals[k] for k in KEYS) or sum(c["orders"] for c in cohorts.values())!=len(board["orders"]):
        raise Conflict("Cohortes commandes non réconciliées")
    return {"order_cohorts":[cohorts[k] for k in sorted(cohorts)],
            "receivable_ageing":ageing(board["documents"],today,totals["due_cents"]),
            "quality":quality,
            "availability":{"acquisition_cost_eur_cents":None,"customer_satisfaction_bps":None,
                            "acquisition_status":"unavailable_no_qualified_attribution",
                            "satisfaction_status":"unavailable_no_qualified_demo_feedback"}}
