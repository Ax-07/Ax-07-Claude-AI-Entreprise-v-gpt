"""Versioned catalogue pricing, estimates only; no ledger or payments."""
import re
from .crm.store import clean, Conflict
from .pipeline import integer, day

def cents(v):
    return integer(v,0,100_000_000)

def bps(v):
    return integer(v,0,10000)

def rounded(v,rate):
    return (v*rate+5000)//10000

def code(v):
    v=clean(v,32,True)
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9_-]{0,31}",v): raise ValueError("Code ASCII majuscule invalide")
    return v

def optional_cost(v):
    return None if v is None else cents(v)

def entries(data,kind):
    if not isinstance(data,list) or len(data)>20: raise ValueError("Liste tarifaire invalide")
    seen=set();out=[]
    for r in data:
        if not isinstance(r,dict) or set(r)!={"code","name","price_cents","cost_cents"}: raise ValueError("Variante ou option invalide")
        k=code(r["code"])
        if k in seen: raise ValueError("Code dupliqué")
        seen.add(k)
        out.append({"code":k,"name":clean(r["name"],100,True),"price_cents":cents(r["price_cents"]),"cost_cents":optional_cost(r["cost_cents"])})
    return out

def extras(data):
    promotions=data.get("promotions",[])
    if not isinstance(promotions,list) or len(promotions)>20: raise ValueError("Promotions invalides")
    seen=set();out=[]
    for p in promotions:
        if not isinstance(p,dict) or set(p)!={"code","discount_bps","start_on","end_on"}: raise ValueError("Promotion invalide")
        k=code(p["code"]);start=day(p["start_on"]);end=day(p["end_on"])
        if k in seen or start>end: raise ValueError("Promotion dupliquée ou dates invalides")
        seen.add(k);out.append({"code":k,"discount_bps":integer(p["discount_bps"],1,10000),"start_on":start,"end_on":end})
    variants=entries(data.get("variants",[]),"variant");options=entries(data.get("options",[]),"option")
    if {r["code"] for r in variants}&{r["code"] for r in options}: raise ValueError("Codes variantes/options ambigus")
    return {"cost_cents":optional_cost(data.get("cost_cents")),"variants":variants,"options":options,"promotions":out}

def line_selection(data,line,today):
    variant=line.get("variant","")
    if not isinstance(variant,str): raise ValueError("Variante invalide")
    variants={r["code"]:r for r in data.get("variants",[])}
    if variant and variant not in variants: raise Conflict("Variante inconnue")
    base=variants[variant] if variant else data
    options=line.get("options",[])
    if not isinstance(options,list) or len(options)>20 or any(not isinstance(x,str) for x in options) or len(set(options))!=len(options):
        raise ValueError("Options invalides")
    available={r["code"]:r for r in data.get("options",[])}
    if any(x not in available for x in options): raise Conflict("Option inconnue")
    selected=[available[x] for x in sorted(options)]
    unit=cents(base["price_cents"]+sum(r["price_cents"] for r in selected))
    costs=[base.get("cost_cents")]+[r["cost_cents"] for r in selected]
    cost=None if None in costs else sum(costs)
    discount=bps(line["discount_bps"])
    promotion=line.get("promotion","")
    if not isinstance(promotion,str): raise ValueError("Promotion invalide")
    promos={p["code"]:p for p in data.get("promotions",[])}
    selected_promo=None
    if promotion:
        if discount: raise ValueError("Remise manuelle et promotion non cumulables")
        selected_promo=promos.get(promotion)
        if not selected_promo or not selected_promo["start_on"]<=today<=selected_promo["end_on"]: raise Conflict("Promotion inconnue ou hors période")
        discount=selected_promo["discount_bps"]
    return unit,cost,discount,{"variant":variants.get(variant),"options":selected,"promotion":selected_promo,"manual_discount_bps":line["discount_bps"]}

def estimate(net,cost):
    if cost is None: return {"estimated_cost_cents":None,"estimated_margin_cents":None,"margin_bps":None}
    margin=net-cost
    ratio=(abs(margin)*10000+net//2)//net if net else None
    if ratio is not None and margin<0: ratio=-ratio
    return {"estimated_cost_cents":cost,"estimated_margin_cents":margin,"margin_bps":ratio}
