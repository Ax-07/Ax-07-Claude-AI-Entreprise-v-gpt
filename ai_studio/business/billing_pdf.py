"""Fictitious billing documents; use the existing isolated document renderer."""
from html import escape
from .quote_pdf import money, render_html
from .. import quality

LABELS={"invoice":"Facture","deposit":"Facture d'acompte","balance":"Facture de solde","credit":"Avoir"}

def document(doc,version):
    data=version["data"];e=lambda v:escape(str(v),quote=True)
    issued=doc["state"]=="issued" and doc["version"]["id"]==version["id"]
    number=doc["number"] if issued else "BROUILLON-DEMO-"+str(doc["id"])
    title=LABELS[doc["kind"]]+" "+number+" · version "+str(version["seq"])
    rows="".join("<tr>"+"".join("<td>"+e(v)+"</td>" for v in (r["label"],f'{r["tax_bps"]//100},{r["tax_bps"]%100:02d} %',money(r["net_cents"]),money(r["tax_cents"]),money(r["net_cents"]+r["tax_cents"])))+"</tr>" for r in data["lines"])
    customer=data["customer"]
    return ("<!doctype html><html lang='fr'><head><meta charset='utf-8'><title>"+e(title)+"</title>"
            "<style>body{font:12pt Arial,sans-serif;color:#17233a}h1{font-size:21pt}h2{font-size:14pt}"
            "table{width:100%;border-collapse:collapse;table-layout:fixed}td,th{padding:7px;border-bottom:1px solid #ccc;overflow-wrap:anywhere;text-align:left}th{background:#e8eef5}p{overflow-wrap:anywhere}.notice{border:2px solid #555;padding:10px}</style></head><body>"
            "<h1>"+e(title)+"</h1><p class='notice'>DEMONSTRATION FICTIVE — document non fiscal, sans valeur comptable, sans demande de paiement, aucune transaction réelle.</p>"
            "<p>Émetteur fictif : Command HQ démonstration · Client : "+e(customer["name"])+" · "+e(customer["email"])+" · "+e(customer["organization"])+"</p>"
            "<p>Commande "+e(data["order_number"])+" · Devis "+e(data["quote_number"])+"</p>"
            "<p>"+("Émis fictivement : "+e(doc["issued_at"]) if issued else "Brouillon non émis")+" · Échéance : "+e(data["due_on"])+"</p>"
            +("<p>Avoir référencé à "+e(data["original_number"])+"</p>" if data.get("original_number") else "")
            +"<h2>Montants alloués à ce document</h2><table><thead><tr><th>Référence</th><th>Taux source</th><th>HT</th><th>Taxe</th><th>TTC</th></tr></thead><tbody>"+rows+"</tbody></table>"
            "<p>Total HT : "+money(data["net_cents"])+" · Taxes : "+money(data["tax_cents"])+" · <strong>Total TTC : "+money(data["total_cents"])+"</strong></p>"
            "<p>Conditions : "+e(data["terms"])+"</p></body></html>")

def inspect(doc,version):
    return quality.check_document("facture.html",document(doc,version))

def render(doc,version,cfg=None):
    return render_html(document(doc,version),cfg)
