"""Présentation des devis (démonstration et réel) ; réutilise le service PDF local isolé."""
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory
from .. import pdf, quality

def money(cents):
    return f"{cents//100},{cents%100:02d} EUR"

def document(number,version,data):
    if "seller" in data:
        return owner_document(number,version,data)
    e=lambda v: escape(str(v),quote=True)
    lines=[]
    for r in data["lines"]:
        label=r["name"]
        if r.get("variant"): label+=" · "+r["variant"]["name"]
        if r.get("options"): label+=" · "+", ".join(o["name"] for o in r["options"])
        if r.get("promotion"): label+=" · Promotion "+r["promotion"]["code"]
        lines.append("<tr>"+"".join("<td>"+e(v)+"</td>" for v in (
            label,r["quantity"],money(r["unit_cents"]),f'{r["discount_bps"]//100},{r["discount_bps"]%100:02d} %',f'{r["tax_bps"]//100},{r["tax_bps"]%100:02d} %',
            money(r["net_cents"]),money(r["total_cents"])))+"</tr>")
    return ("<!doctype html><html lang='fr'><head><meta charset='utf-8'><title>Devis fictif "+e(number)+"</title>"
            "<style>body{font:12pt Arial,sans-serif;color:#17233a}h1{font-size:22pt}h2{font-size:14pt}"
            "table{width:100%;border-collapse:collapse;table-layout:fixed}td,th{border-bottom:1px solid #ccc;padding:6px;overflow-wrap:anywhere;text-align:left}"
            "th{background:#e8eef5;font-size:10pt}td{font-size:10pt} .notice{border:2px solid #555;padding:10px}"
            "p{overflow-wrap:anywhere}</style></head><body><h1>Devis "+e(number)+" · version "+e(version)+"</h1>"
            "<p class='notice'>DEMONSTRATION FICTIVE — sans valeur contractuelle, ni facture, ni signature, ni demande de paiement.</p>"
            "<h2>Destinataire fictif</h2><p>"+e(data["customer"]["name"])+" · "+e(data["customer"]["email"])+" · "+e(data["customer"]["organization"])+"</p>"
            "<p>Émis : "+e(data["issued_on"])+" · Validité : "+e(data["valid_until"])+"</p>"
            "<h2>Prestations et produits</h2><table><thead><tr><th>Offre</th><th>Qté</th><th>PU HT</th><th>Remise</th><th>Taxe</th><th>Net HT</th><th>Total</th></tr></thead><tbody>"
            +"".join(lines)+"</tbody></table><h2>Totaux indicatifs</h2><p>Frais HT : "+money(data["fee_cents"])+" · Taxe frais : "+money(data["fee_tax_cents"])+"</p>"
            "<p>Total HT : "+money(data["net_cents"])+" · Taxes : "+money(data["tax_cents"])+" · <strong>Total TTC : "+money(data["total_cents"])+"</strong></p>"
            "<h2>Conditions de démonstration</h2><p>"+e(data["terms"])+"</p><p>Délai : "+e(data["delivery"])+"</p></body></html>")

def eur(cents):
    sign="-" if cents<0 else ""
    units=f"{abs(cents)//100:,}".replace(",","\u202f")
    return f"{sign}{units},{abs(cents)%100:02d} €"


def _date(iso_day):
    y,m,d=iso_day.split("-")
    return f"{d}/{m}/{y}"


def owner_document(number,version,data):
    """Devis réel : mentions légales figées dans la version (profil légal du moment de l'enregistrement)."""
    e=lambda v: escape(str(v),quote=True)
    seller=data["seller"];exempt=seller["vat_exempt"];c=data["customer"]
    def label(r):
        text=r["name"]
        if r.get("variant"): text+=" · "+r["variant"]["name"]
        if r.get("options"): text+=" · "+", ".join(o["name"] for o in r["options"])
        if r.get("promotion"): text+=" · Promotion "+r["promotion"]["code"]
        return text
    pct=lambda bps: f"{bps//100},{bps%100:02d} %"
    if exempt:
        head="<th>Désignation</th><th>Qté</th><th>Prix unitaire</th><th>Remise</th><th>Montant</th>"
        rows=["<tr>"+"".join("<td>"+e(v)+"</td>" for v in (label(r),r["quantity"],eur(r["unit_cents"]),pct(r["discount_bps"]),eur(r["net_cents"])))+"</tr>" for r in data["lines"]]
        totals=("<p>Frais : "+eur(data["fee_cents"])+"</p>" if data["fee_cents"] else "")+"<p><strong>Total à payer : "+eur(data["total_cents"])+"</strong></p>"
    else:
        head="<th>Désignation</th><th>Qté</th><th>PU HT</th><th>Remise</th><th>TVA</th><th>Total HT</th><th>Total TTC</th>"
        rows=["<tr>"+"".join("<td>"+e(v)+"</td>" for v in (label(r),r["quantity"],eur(r["unit_cents"]),pct(r["discount_bps"]),pct(r["tax_bps"]),eur(r["net_cents"]),eur(r["total_cents"])))+"</tr>" for r in data["lines"]]
        totals=(("<p>Frais HT : "+eur(data["fee_cents"])+" · TVA sur frais : "+eur(data["fee_tax_cents"])+"</p>") if data["fee_cents"] else "")+\
            "<p>Total HT : "+eur(data["net_cents"])+" · TVA : "+eur(data["tax_cents"])+" · <strong>Total TTC : "+eur(data["total_cents"])+"</strong></p>"
    identity,others=seller["mentions"][:4],seller["mentions"][4:]
    client=[c["name"]]+([c["organization"]] if c.get("organization") else [])+[c["address"],c["email"]]
    return ("<!doctype html><html lang='fr'><head><meta charset='utf-8'><title>Devis "+e(number)+"</title>"
            "<style>body{font:11pt Arial,sans-serif;color:#17233a}h1{font-size:20pt;margin:0 0 4px}h2{font-size:13pt;margin:18px 0 6px}"
            ".parties{display:flex;gap:24px}.parties div{flex:1}p{margin:2px 0;overflow-wrap:anywhere}"
            "table{width:100%;border-collapse:collapse;table-layout:fixed;margin-top:6px}td,th{border-bottom:1px solid #ccc;padding:6px;overflow-wrap:anywhere;text-align:left}"
            "th{background:#e8eef5;font-size:9.5pt}td{font-size:9.5pt}.sign{border:1px solid #999;height:90px;margin-top:6px;padding:6px}"
            ".small{font-size:9pt;color:#444}</style></head><body>"
            "<h1>Devis n° "+e(number)+"</h1><p class='small'>Version "+e(version)+" · émis le "+e(_date(data["issued_on"]))+" · valable jusqu'au "+e(_date(data["valid_until"]))+"</p>"
            "<div class='parties'><div><h2>Prestataire</h2>"+"".join("<p>"+e(x)+"</p>" for x in identity)+"</div>"
            "<div><h2>Client</h2>"+"".join("<p>"+e(x)+"</p>" for x in client if x)+"</div></div>"
            "<h2>Prestations</h2><table><thead><tr>"+head+"</tr></thead><tbody>"+"".join(rows)+"</tbody></table>"
            "<h2>Total</h2>"+totals+
            "<h2>Conditions</h2><p>"+e(data["terms"])+"</p><p>Délai de réalisation : "+e(data["delivery"])+"</p>"
            +"".join("<p class='small'>"+e(x)+"</p>" for x in others)+
            "<h2>Bon pour accord</h2><p class='small'>Date, nom et signature du client, précédés de la mention « Bon pour accord » :</p>"
            "<div class='sign'></div></body></html>")


def inspect(number,version,data):
    return quality.check_document("devis.html",document(number,version,data))

def render(number,version,data,cfg=None):
    return render_html(document(number,version,data),cfg)

def render_html(html,cfg=None):
    result=quality.check_document("devis.html",html)
    if result["errors"]: raise ValueError("Contrôle qualité du devis refusé")
    with TemporaryDirectory(prefix="hq-quote-") as tmp:
        src=Path(tmp)/"devis.html";dest=Path(tmp)/"devis.pdf"
        src.write_text(html,encoding="utf-8")
        try:
            pdf.html_to_pdf(cfg,src,dest)
        except pdf.PdfError as exc:
            raise ValueError("Génération PDF locale indisponible : "+str(exc)[:200]) from exc
        except OSError as exc:
            raise ValueError("Génération PDF locale indisponible") from exc
        raw=dest.read_bytes()
        if not raw.startswith(b"%PDF-") or len(raw)>8_000_000 or pdf.page_count(dest)<1:
            raise ValueError("PDF invalide ou trop volumineux")
        return raw
