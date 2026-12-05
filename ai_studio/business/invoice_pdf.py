"""Présentation des factures réelles ; réutilise le service PDF local isolé des devis."""
from html import escape

from .quote_pdf import _date, eur, render_html


def document(inv):
    d = inv["data"]
    if inv["state"] != "issued":
        raise ValueError("Seule une facture émise a un document")
    e = lambda v: escape(str(v), quote=True)
    seller = d["seller"]
    exempt = seller["vat_exempt"]
    pct = lambda bps: f"{bps // 100},{bps % 100:02d} %"

    def label(r):
        text = r["name"]
        if r.get("variant"):
            text += " · " + r["variant"]["name"]
        if r.get("options"):
            text += " · " + ", ".join(o["name"] for o in r["options"])
        if r.get("promotion"):
            text += " · Promotion " + r["promotion"]["code"]
        return text
    if exempt:
        head = "<th>Désignation</th><th>Qté</th><th>Prix unitaire</th><th>Remise</th><th>Montant</th>"
        rows = ["<tr>" + "".join("<td>" + e(v) + "</td>" for v in (label(r), r["quantity"], eur(r["unit_cents"]),
                pct(r["discount_bps"]), eur(r["net_cents"]))) + "</tr>" for r in d["lines"]]
        totals = ("<p>Frais : " + eur(d["fee_cents"]) + "</p>" if d["fee_cents"] else "") + \
            "<p><strong>Total à payer : " + eur(d["total_cents"]) + "</strong></p>"
    else:
        head = ("<th>Désignation</th><th>Qté</th><th>PU HT</th><th>Remise</th><th>TVA</th>"
                "<th>Total HT</th><th>Total TTC</th>")
        rows = ["<tr>" + "".join("<td>" + e(v) + "</td>" for v in (label(r), r["quantity"], eur(r["unit_cents"]),
                pct(r["discount_bps"]), pct(r["tax_bps"]), eur(r["net_cents"]), eur(r["total_cents"]))) + "</tr>"
                for r in d["lines"]]
        totals = (("<p>Frais HT : " + eur(d["fee_cents"]) + " · TVA sur frais : " + eur(d["fee_tax_cents"]) + "</p>")
                  if d["fee_cents"] else "") + \
            ("<p>Total HT : " + eur(d["net_cents"]) + " · TVA : " + eur(d["tax_cents"]) +
             " · <strong>Total TTC à payer : " + eur(d["total_cents"]) + "</strong></p>")
    identity, others = seller["mentions"][:4], seller["mentions"][4:]
    c = d["customer"]
    client = [c["name"]] + ([c["organization"]] if c.get("organization") else []) + [c["address"], c["email"]]
    paid = ("<p><strong>Facture acquittée le " + e(_date(inv["paid_on"])) + "</strong></p>") if inv["paid_on"] else ""
    return ("<!doctype html><html lang='fr'><head><meta charset='utf-8'><title>Facture " + e(inv["number"]) + "</title>"
            "<style>body{font:11pt Arial,sans-serif;color:#17233a}h1{font-size:20pt;margin:0 0 4px}h2{font-size:13pt;margin:18px 0 6px}"
            ".parties{display:flex;gap:24px}.parties div{flex:1}p{margin:2px 0;overflow-wrap:anywhere}"
            "table{width:100%;border-collapse:collapse;table-layout:fixed;margin-top:6px}td,th{border-bottom:1px solid #ccc;"
            "padding:6px;overflow-wrap:anywhere;text-align:left}th{background:#e8eef5;font-size:9.5pt}td{font-size:9.5pt}"
            ".small{font-size:9pt;color:#444}</style></head><body>"
            "<h1>Facture n° " + e(inv["number"]) + "</h1>"
            "<p class='small'>Émise le " + e(_date(d["issued_on"])) + " · date de la prestation : " + e(_date(d["service_date"]))
            + " · devis " + e(d["quote_number"]) + " (version " + e(d["quote_version"]) + ")</p>"
            "<div class='parties'><div><h2>Prestataire</h2>" + "".join("<p>" + e(x) + "</p>" for x in identity) + "</div>"
            "<div><h2>Client</h2>" + "".join("<p>" + e(x) + "</p>" for x in client if x) + "</div></div>"
            "<h2>Prestations</h2><table><thead><tr>" + head + "</tr></thead><tbody>" + "".join(rows) + "</tbody></table>"
            "<h2>Total</h2>" + totals + paid +
            "<h2>Règlement</h2><p>Date d'échéance : " + e(_date(d["due_on"])) + "</p>"
            + "".join("<p class='small'>" + e(x) + "</p>" for x in others) + "</body></html>")


def render(inv, cfg=None):
    return render_html(document(inv), cfg)


def credit_document(note):
    """Avoir : référence à la facture d'origine, motif, montant (HT/TVA si assujetti)."""
    d = note["data"]
    e = lambda v: escape(str(v), quote=True)
    seller = d["seller"]
    c = d["customer"]
    client = [c["name"]] + ([c["organization"]] if c.get("organization") else []) + [c["address"], c["email"]]
    identity, others = seller["mentions"][:4], seller["mentions"][4:]
    if seller["vat_exempt"]:
        amounts = "<p><strong>Montant de l'avoir : " + eur(d["total_cents"]) + "</strong></p>"
    else:
        amounts = ("<p>Montant HT : " + eur(d["net_cents"]) + " · TVA : " + eur(d["tax_cents"]) +
                   " · <strong>Montant TTC de l'avoir : " + eur(d["total_cents"]) + "</strong></p>")
    refund = ("<p>Remboursé le " + e(_date(note["refunded_on"])) + "</p>") if note["refunded_on"] else ""
    return ("<!doctype html><html lang='fr'><head><meta charset='utf-8'><title>Avoir " + e(note["number"]) + "</title>"
            "<style>body{font:11pt Arial,sans-serif;color:#17233a}h1{font-size:20pt;margin:0 0 4px}h2{font-size:13pt;margin:18px 0 6px}"
            ".parties{display:flex;gap:24px}.parties div{flex:1}p{margin:2px 0;overflow-wrap:anywhere}.small{font-size:9pt;color:#444}"
            "</style></head><body><h1>Avoir n° " + e(note["number"]) + "</h1>"
            "<p class='small'>Émis le " + e(_date(d["issued_on"])) + " · " + ("annule" if d["full"] else "corrige partiellement")
            + " la facture " + e(d["invoice_number"]) + " du " + e(_date(d["invoice_issued_on"])) + "</p>"
            "<div class='parties'><div><h2>Prestataire</h2>" + "".join("<p>" + e(x) + "</p>" for x in identity) + "</div>"
            "<div><h2>Client</h2>" + "".join("<p>" + e(x) + "</p>" for x in client if x) + "</div></div>"
            "<h2>Motif</h2><p>" + e(d["reason"]) + "</p><h2>Montant</h2>" + amounts + refund
            + "".join("<p class='small'>" + e(x) + "</p>" for x in others) + "</body></html>")


def render_credit(note, cfg=None):
    return render_html(credit_document(note), cfg)
