"""Read-only event flows and frozen order estimates from the F snapshot."""
from datetime import date, datetime, timedelta
from .crm import Conflict
from .pipeline import day
from .pipeline_analytics import rate
from .pricing import estimate

FLOW=("quotes_created","quotes_accepted","quotes_refused","orders","ordered_cents",
      "issued_cents","credit_cents","received_cents","refunded_cents","net_received_cents")

def bounds(start,end,today):
    today=date.fromisoformat(today)
    if start is None and end is None:
        end=today.isoformat();start=(today-timedelta(days=29)).isoformat()
    a,b=date.fromisoformat(day(start)),date.fromisoformat(day(end))
    n=(b-a).days+1
    if not 1<=n<=366 or b>today:
        raise ValueError("Période de 1 à 366 jours, sans date future")
    try:
        p=a-timedelta(days=n);q=a-timedelta(days=1)
    except OverflowError as exc:
        raise ValueError("Période précédente hors limites") from exc
    return (a,b),(p,q)

def stamp(s):
    return datetime.fromisoformat(s).date()

def periods(conn,commercial,board,pipeline,totals,start=None,end=None):
    current,previous=bounds(start,end,pipeline["today"])
    events=[]
    cohorts={}
    first={}
    for row in conn.execute("SELECT quote_id,created_at FROM crm_quote_versions WHERE seq=1 ORDER BY quote_id"):
        if row["quote_id"] in first: raise Conflict("Première version devis dupliquée")
        first[row["quote_id"]]=stamp(row["created_at"])
    states={q["id"]:q["state"] for q in commercial["quotes"]}
    if set(first)!=set(states): raise Conflict("Cohortes devis divergentes")
    for ident,d in first.items():
        events.append((d,"quotes_created",1))
        m=d.isoformat()[:7]
        c=cohorts.setdefault(m,{"month":m,"created":0,"accepted":0,"refused":0,"converted":0,"open":0})
        c["created"]+=1
        state=states[ident]
        c[state if state in ("accepted","refused","converted") else "open"]+=1
    decisions={}
    for row in conn.execute("SELECT entity_id,event,created_at FROM crm_commercial_history WHERE entity='quote' AND event IN ('accepted','refused')"):
        ident=row["entity_id"];event=row["event"]
        if ident in decisions or ident not in states or (event=="accepted" and states[ident] not in ("accepted","converted")) or (event=="refused" and states[ident]!="refused"):
            raise Conflict("Décision devis divergente")
        decisions[ident]=event
        events.append((stamp(row["created_at"]),"quotes_"+event,1))
    if set(decisions)!={i for i,s in states.items() if s in ("accepted","converted","refused")}:
        raise Conflict("Décisions devis manquantes")
    for c in cohorts.values():
        c["accepted_rate_bps"]=rate(c["accepted"]+c["converted"],c["accepted"]+c["converted"]+c["refused"])
    for o in board["orders"]:
        d=stamp(o["created_at"])
        events.extend(((d,"orders",1),(d,"ordered_cents",o["total_cents"])))
    for doc in board["documents"]:
        if doc["state"]=="issued":
            events.append((stamp(doc["issued_at"]),"credit_cents" if doc["kind"]=="credit" else "issued_cents",doc["version"]["data"]["total_cents"]))
    for row in conn.execute("SELECT recorded_at,amount_cents FROM sales"):
        d=stamp(row["recorded_at"]);n=row["amount_cents"]
        events.extend(((d,"received_cents" if n>0 else "refunded_cents",abs(n)),(d,"net_received_cents",n)))
    def flow(window=None):
        out=dict.fromkeys(FLOW,0)
        for d,k,n in events:
            if window is None or window[0]<=d<=window[1]: out[k]+=n
        if out["received_cents"]-out["refunded_cents"]!=out["net_received_cents"]:
            raise Conflict("Flux périodiques divergents")
        return out
    all_flow=flow()
    if any(all_flow[k]!=totals[k] for k in ("issued_cents","credit_cents","received_cents","refunded_cents","net_received_cents")) or all_flow["ordered_cents"]!=sum(o["total_cents"] for o in board["orders"]):
        raise Conflict("Flux historiques non réconciliés")
    def report(w):
        return {"start":w[0].isoformat(),"end":w[1].isoformat(),"flow":flow(w)}
    a,b=report(current),report(previous)
    # Profitability is a frozen estimate for orders created in the selected
    # period. No supplier USD expense is treated as an attributable EUR cost.
    quotes={q["id"]:q["version"] for q in commercial["quotes"]}
    buckets={}
    def add(key,reference,oid,quantity,net,tax,cost):
        x=buckets.setdefault(key,{"offer_id":key,"reference":reference,"orders":set(),"quantity":0,"net_cents":0,"tax_cents":0,"known_net_cents":0,"known_cost_cents":0,"unknown_components":0})
        if x["reference"]!=reference: raise Conflict("Référence offre divergente")
        x["orders"].add(oid);x["quantity"]+=quantity;x["net_cents"]+=net;x["tax_cents"]+=tax
        if cost is None: x["unknown_components"]+=1
        else: x["known_net_cents"]+=net;x["known_cost_cents"]+=cost
    for o in board["orders"]:
        if not current[0]<=stamp(o["created_at"])<=current[1]: continue
        v=quotes[o["quote_id"]]
        if v["id"]!=o["quote_version_id"] or v["digest"]!=o["digest"]: raise Conflict("Version commande divergente")
        data=v["data"]
        for line in data["lines"]:
            add(line["offer_id"],line["reference"],o["id"],line["quantity"],line["net_cents"],line["tax_cents"],line.get("estimated_cost_cents"))
        if data["fee_cents"] or data["fee_tax_cents"] or data.get("fee_cost_cents"):
            add(None,"Frais hors offre",o["id"],0,data["fee_cents"],data["fee_tax_cents"],data.get("fee_cost_cents"))
    rows=[]
    for k in sorted(buckets,key=lambda x:(x is None,x or 0)):
        x=buckets[k];x["orders"]=len(x["orders"]);x["total_cents"]=x["net_cents"]+x["tax_cents"]
        x.update(estimate(x["net_cents"],None if x["unknown_components"] else x["known_cost_cents"]))
        rows.append(x)
    if sum(x["total_cents"] for x in rows)!=a["flow"]["ordered_cents"]:
        raise Conflict("Ventilation des offres divergente")
    net=sum(x["net_cents"] for x in rows);known_net=sum(x["known_net_cents"] for x in rows)
    known_cost=sum(x["known_cost_cents"] for x in rows);unknown=sum(x["unknown_components"] for x in rows)
    profitability={"net_cents":net,"known_net_cents":known_net,"known_cost_cents":known_cost,
                   "unknown_components":unknown,**estimate(net,None if unknown or not rows else known_cost),
                   "realized_cost_eur_cents":None,"realized_margin_eur_cents":None,
                   "realized_status":"unavailable_no_attributable_eur_cost_source"}
    return {"periods":{"current":a,"previous":b,"delta":{k:a["flow"][k]-b["flow"][k] for k in FLOW}},
            "quote_cohorts":[cohorts[k] for k in sorted(cohorts)],
            "pipeline_cohorts":pipeline["analytics"]["cohorts"],
            "offers":rows,"profitability":profitability}
