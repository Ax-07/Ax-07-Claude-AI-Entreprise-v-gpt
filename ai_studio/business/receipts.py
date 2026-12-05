"""Livre des recettes et récapitulatif URSSAF depuis les factures réelles (05/12/2026). Lecture seule.

Comptabilité d'encaissement (micro-entreprise) : une recette compte à la date où l'argent est reçu.
- Facture réglée : recette du montant encaissé à `paid_on` (part hors taxes dans la proportion de la facture).
- Avoir remboursé : recette négative à `refunded_on`. Un avoir émis avant le règlement réduit déjà
  le montant réglé ; il ne produit donc aucune ligne.
- Les ventes Stripe réelles (`sales`, livemode=1, en euros) s'ajoutent au récapitulatif sur une ligne à
  part ; ces factures n'ont aucun paiement en ligne, il n'y a donc pas de double comptage. Les
  remboursements Stripe ne sont pas suivis par l'application.

Les cotisations sont une estimation (taux `offers.social_rate` de config.json). La déclaration
reste à faire par le propriétaire sur autoentrepreneur.urssaf.fr.
"""
from __future__ import annotations

import csv
import io
import json
import sqlite3

METHOD_LABELS = {"virement": "Virement", "carte": "Carte", "cheque": "Chèque", "especes": "Espèces", "autre": "Autre"}


def _tables(conn) -> set:
    """Tables présentes parmi celles lues ici. Une connexion qui interdit la lecture du schéma (base scellée
    de la distribution P4, autoriseur SQLite) n'a pas de factures : ensemble vide."""
    try:
        return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' "
                                           "AND name IN ('crm_invoices','crm_credit_notes','sales')")}
    except sqlite3.DatabaseError:
        return set()


def _split(amount, net, tax):
    from .invoices import split
    return split(amount, net, tax)


def _origin(data) -> str:
    c = data.get("customer") or {}
    org, name = (c.get("organization") or "").strip(), (c.get("name") or "").strip()
    return f"{org} ({name})" if org and name else org or name


def entries(conn, start: str = "0000-01-01", end: str = "9999-12-31") -> list[dict]:
    """Recettes encaissées entre deux dates incluses (AAAA-MM-JJ), dans l'ordre chronologique."""
    have = _tables(conn)
    out = []
    if "crm_invoices" in have:
        for r in conn.execute("SELECT issue_seq,payload,paid_on,paid_cents,payment_method FROM crm_invoices "
                              "WHERE paid_on IS NOT NULL AND paid_on BETWEEN ? AND ?", (start, end)):
            d = json.loads(r[1])
            net, tax = _split(r[3], d["net_cents"], d["tax_cents"])
            out.append({"date": r[2], "kind": "encaissement", "piece": f"FAC-{r[0]:06d}", "origin": _origin(d),
                        "method": r[4], "amount_cents": r[3], "net_cents": net, "tax_cents": tax})
    if "crm_credit_notes" in have:
        for r in conn.execute("SELECT n.credit_seq,n.amount_cents,n.refunded_on,n.refund_method,i.issue_seq,i.payload "
                              "FROM crm_credit_notes n JOIN crm_invoices i ON i.id=n.invoice_id "
                              "WHERE n.refunded_on IS NOT NULL AND n.refunded_on BETWEEN ? AND ?", (start, end)):
            d = json.loads(r[5])
            net, tax = _split(r[1], d["net_cents"], d["tax_cents"])
            out.append({"date": r[2], "kind": "remboursement", "piece": f"AV-{r[0]:06d} (FAC-{r[4]:06d})",
                        "origin": _origin(d), "method": r[3], "amount_cents": -r[1], "net_cents": -net, "tax_cents": -tax})
    out.sort(key=lambda e: (e["date"], e["kind"] == "remboursement", e["piece"]))
    return out


def month_net_eur(conn, month: str) -> float:
    """Recettes hors taxes encaissées sur factures pendant le mois AAAA-MM (euros)."""
    return round(sum(e["net_cents"] for e in entries(conn, month + "-01", month + "-31")) / 100, 2)


def total_net_eur(conn) -> float:
    return round(sum(e["net_cents"] for e in entries(conn)) / 100, 2)


def summary(cfg, conn, year: int) -> dict:
    """Recettes de l'année par mois et par trimestre, cotisations estimées, seuils à surveiller."""
    rate = float(cfg.get("offers", "social_rate", default=0.256))
    f = cfg.get("finance", default={}) or {}
    vat_base = int(f.get("vat_threshold_eur", 37500))
    vat_major = int(f.get("vat_threshold_major_eur", 41250))
    rows = entries(conn, f"{year:04d}-01-01", f"{year:04d}-12-31")
    months = [{"month": f"{year:04d}-{m:02d}", "invoices_cents": 0, "stripe_cents": 0, "tax_cents": 0, "count": 0}
              for m in range(1, 13)]
    for e in rows:
        m = months[int(e["date"][5:7]) - 1]
        m["invoices_cents"] += e["net_cents"]
        m["tax_cents"] += e["tax_cents"]
        m["count"] += 1
    if "sales" in _tables(conn):
        for mon, cents in conn.execute("SELECT substr(created_at,6,2), SUM(CAST(ROUND(amount*100) AS INTEGER)) FROM sales "
                                       "WHERE livemode=1 AND currency='EUR' AND substr(created_at,1,4)=? GROUP BY 1",
                                       (f"{year:04d}",)):
            months[int(mon) - 1]["stripe_cents"] += int(cents or 0)
    for m in months:
        m["net_cents"] = m["invoices_cents"] + m["stripe_cents"]
    for m in months:
        m["social_cents"] = round(max(m["net_cents"], 0) * rate)
    quarters = []
    for q in range(4):
        part = months[q * 3:q * 3 + 3]
        net = sum(m["net_cents"] for m in part)
        quarters.append({"quarter": f"T{q + 1}", "net_cents": net, "social_cents": round(max(net, 0) * rate)})
    total = sum(m["net_cents"] for m in months)
    vat_exempt = bool((cfg.get("company", "legal", default={}) or {}).get("vat_exempt", True))
    alert = None
    if vat_exempt:                                   # seuils en euros, recettes en centimes
        if total > vat_major * 100:
            alert = (f"Recettes au-delà du seuil majoré de franchise de TVA ({vat_major:,} €) : la TVA est due dès le jour "
                     "du dépassement. Mets à jour le régime de TVA dans Paramètres.")
        elif total > vat_base * 100:
            alert = (f"Recettes au-delà du seuil de franchise de TVA ({vat_base:,} €) : la franchise prend fin l'an "
                     f"prochain, et immédiatement au-delà de {vat_major:,} €.")
        elif total >= vat_base * 90:
            alert = f"Recettes à 90 % du seuil de franchise de TVA ({vat_base:,} €)."
        alert = alert and alert.replace(",", " ")
    return {"year": year, "social_rate": rate, "months": months, "quarters": quarters, "net_cents": total,
            "social_cents": round(max(total, 0) * rate), "entries": rows, "vat_exempt": vat_exempt,
            "vat_threshold_eur": vat_base, "vat_threshold_major_eur": vat_major, "alert": alert,
            "invoices_cents": sum(m["invoices_cents"] for m in months), "stripe_cents": sum(m["stripe_cents"] for m in months),
            "note": "Estimation à partir des factures réglées et des ventes Stripe réelles enregistrées dans l'application. "
                    "La déclaration se fait sur autoentrepreneur.urssaf.fr."}


def csv_text(rows: list[dict]) -> str:
    """Livre des recettes : date, pièce, client, mode de règlement, montants (séparateur ; pour Excel français)."""
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    w.writerow(["Date d'encaissement", "Pièce", "Client", "Mode de règlement", "Montant HT", "TVA", "Montant encaissé"])
    fr = lambda c: f"{c / 100:.2f}".replace(".", ",")
    for e in rows:
        origin = e["origin"]
        if origin[:1] in ("=", "+", "-", "@"):
            origin = "'" + origin                     # pas de formule dans un tableur
        w.writerow([e["date"], e["piece"], origin, METHOD_LABELS.get(e["method"], e["method"] or ""),
                    fr(e["net_cents"]), fr(e["tax_cents"]), fr(e["amount_cents"])])
    return "﻿" + buf.getvalue()
