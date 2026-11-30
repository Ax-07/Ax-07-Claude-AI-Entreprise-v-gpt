"""Quote presentation only; reuse the existing isolated browser PDF service."""
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory
from .. import pdf, quality

def money(cents):
    return f"{cents//100},{cents%100:02d} EUR"

def document(number,version,data):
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

def inspect(number,version,data):
    return quality.check_document("devis.html",document(number,version,data))

def render(number,version,data,cfg=None):
    return render_html(document(number,version,data),cfg)

def render_html(html,cfg=None):
    result=quality.check_document("devis.html",html)
    if result["errors"]: raise ValueError("Contrôle qualité du devis refusé")
    with TemporaryDirectory(prefix="hq-quote-demo-") as tmp:
        src=Path(tmp)/"devis.html";dest=Path(tmp)/"devis.pdf"
        src.write_text(html,encoding="utf-8")
        try:
            pdf.html_to_pdf(cfg,src,dest)
        except (pdf.PdfError,OSError) as exc:
            raise ValueError("Génération PDF locale indisponible") from exc
        raw=dest.read_bytes()
        if not raw.startswith(b"%PDF-") or len(raw)>8_000_000 or pdf.page_count(dest)<1:
            raise ValueError("PDF fictif invalide ou trop volumineux")
        return raw
