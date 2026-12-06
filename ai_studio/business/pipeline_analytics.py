"""Read-only statistics on the existing local pipeline, not a financial ledger."""
import json
from datetime import date, datetime

HORIZONS=(
    ("overdue","Date dépassée"),("d0_30","0 à 30 jours"),("d31_60","31 à 60 jours"),
    ("d61_90","61 à 90 jours"),("later","Au-delà de 90 jours"),("undated","Sans date"))

def weighted(cents,probability):
    # Round each opportunity to the nearest cent, ties upwards (non-negative values).
    return (cents*probability+50)//100

def rate(numerator,denominator):
    return (numerator*10000+denominator//2)//denominator if denominator else None

def horizon(close_on,today):
    if not close_on:
        return "undated"
    days=(date.fromisoformat(close_on)-today).days
    if days<0: return "overdue"
    if days<=30: return "d0_30"
    if days<=60: return "d31_60"
    if days<=90: return "d61_90"
    return "later"

def summarize(conn,opportunities,stages,today):
    """Call under the same transaction as the board. Current outcomes, grouped by creation month.
    Actual reached stages and direct transition pairs are deduplicated per opportunity.
    This is not a historical as-of reconstruction or a causal conversion model.
    """
    day=date.fromisoformat(today)
    stage_map={s["id"]:s for s in stages}
    horizons={key:{"key":key,"label":label,"count":0,"amount_cents":0,"weighted_cents":0} for key,label in HORIZONS}
    cohorts={}
    owner={}
    # Sets prevent repeated visits / backward moves inflating conversions.
    reached={};moves={}
    for o in opportunities:
        oid=o["id"]
        month=datetime.fromisoformat(o["created_at"]).date().isoformat()[:7]
        owner[oid]=month
        c=cohorts.setdefault(month,{"month":month,"created":0,"open":0,"won":0,"lost":0})
        c["created"]+=1
        stage=stage_map[o["stage_id"]]
        c[stage["kind"]]+=1
        reached[oid]={o["stage_id"]};moves[oid]=set()
        if stage["kind"]=="open":
            h=horizons[horizon(o["close_on"],day)]
            h["count"]+=1;h["amount_cents"]+=o["amount_cents"]
            h["weighted_cents"]+=weighted(o["amount_cents"],stage["probability"])
    for row in conn.execute("SELECT entity_id,event,before_json,after_json FROM crm_pipeline_history WHERE entity='opportunity' AND event IN ('created','moved') ORDER BY id"):
        oid=row["entity_id"]
        if oid not in owner:
            raise ValueError("Orphan pipeline history")
        after=json.loads(row["after_json"])
        target=after["stage_id"]
        if type(target) is not int or target not in stage_map:
            raise ValueError("Invalid stage history")
        reached[oid].add(target)
        if row["event"]=="moved":
            before=json.loads(row["before_json"])
            source=before["stage_id"]
            if type(source) is not int or source not in stage_map:
                raise ValueError("Invalid stage history")
            reached[oid].add(source);moves[oid].add((source,target))
    for month,c in cohorts.items():
        ids=[oid for oid,m in owner.items() if m==month]
        counts={sid:0 for sid in stage_map};pairs={}
        for oid in ids:
            for sid in reached[oid]: counts[sid]+=1
            for pair in moves[oid]: pairs[pair]=pairs.get(pair,0)+1
        c["won_rate_bps"]=rate(c["won"],c["created"])
        c["closed_win_rate_bps"]=rate(c["won"],c["won"]+c["lost"])
        c["stages"]=[{"stage_id":s["id"],"name":s["name"],"archived":bool(s["archived"]),
                      "reached":counts[s["id"]],"share_bps":rate(counts[s["id"]],c["created"])}
                     for s in stages if counts[s["id"]]]
        c["transitions"]=[{"from_id":a,"to_id":b,"from_name":stage_map[a]["name"],"to_name":stage_map[b]["name"],
                           "count":n,"source_reached":counts[a],"share_bps":rate(n,counts[a])}
                          for (a,b),n in sorted(pairs.items())]
    return {"version":1,"as_of":today,"currency":"EUR","authorization":False,
            "cohorts":[cohorts[m] for m in sorted(cohorts,reverse=True)],"horizons":list(horizons.values())}


def quote_summary(conn):
    """Devis réels : nombre et montant TTC par état, taux d'acceptation des devis tranchés."""
    states=("draft","submitted","validated","accepted","refused")
    out={k:{"count":0,"total_cents":0} for k in states}
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='crm_quotes'").fetchone():
        for r in conn.execute("SELECT q.state,v.payload FROM crm_quotes q JOIN crm_quote_versions v ON v.id=q.version_id"):
            if r["state"] in out:
                out[r["state"]]["count"]+=1
                out[r["state"]]["total_cents"]+=json.loads(r["payload"]).get("total_cents",0)
    pending=out["submitted"]["total_cents"]+out["validated"]["total_cents"]
    return {"by_state":out,"pending_cents":pending,
            "accepted_rate_bps":rate(out["accepted"]["count"],out["accepted"]["count"]+out["refused"]["count"])}
