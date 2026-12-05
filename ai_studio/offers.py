"""Validation des offres : un agent propose, la marge est calculée, le propriétaire décide.

Une offre créée par un agent est un brouillon, puis active pour le catalogue descriptif après validation.
La vente exige une autorisation séparée, liée à la version et à un avis juridique favorable.
Une modification proposée reste pending jusqu’à décision. Les imports historiques explicites du propriétaire
restent utilisables pour compatibilité. Les commandes déjà payées ne sont pas annulées.
"""
from __future__ import annotations

import json

from .db import iso

FIELDS = ("price_eur", "summary", "deliverable", "delay_hours", "required_info", "producer", "activity", "next_offer")
LABELS = {"price_eur": "Prix", "summary": "Résumé", "deliverable": "Livrable", "delay_hours": "Délai",
          "required_info": "Infos à demander au client", "producer": "Producteur", "activity": "Activité",
          "next_offer": "Offre suivante proposée après livraison"}


def sale_snapshot(offer):
    """Version exacte approuvée ; jamais le brouillon pending ni les liens Stripe."""
    return {"id": offer["id"], "name": offer["name"], **{k: offer[k] for k in FIELDS}}


def sale_ready(db, offer):
    if not offer or offer["status"] != "active":
        return False
    # Compatibilité : import explicite par le propriétaire, sauf modification
    # ultérieure par le circuit agent. Les imports historiques restent utilisables.
    if offer["created_by"] == "proprietaire" and not db.kv_get(f"offer_sale_required:{offer['id']}"):
        return True
    raw = db.kv_get(f"offer_sale:{offer['id']}")
    if not raw:
        return False
    try:
        receipt = json.loads(raw)
        a = db.approval(receipt["approval_id"])
        from .legal import review_matches, material_count
        return bool(a and a["action"] == "offer_sale" and a["status"] == "approved"
                    and review_matches(a) and int(a["legal_read_next"] or 0) == material_count(a)
                    and a["legal_verdict"] == "ok" and not a["legal_block"]
                    and json.loads(a["payload"])["snapshot"] == sale_snapshot(offer))
    except (ValueError, KeyError, TypeError):
        return False


def sale_request(db, offer_id, terms):
    o = db.one("SELECT * FROM offers WHERE id=?", (offer_id,))
    if not o or o["status"] != "active":
        return "Refusé : offre inexistante ou non validée."
    if sale_ready(db, o):
        return "Cette version dispose déjà d'une autorisation commerciale."
    keys = ("client_scope", "price_tax", "contract", "withdrawal", "data", "feasibility")
    if not isinstance(terms, dict) or set(terms) != set(keys) or any(
            not isinstance(terms[k], str) or not 5 <= len(terms[k].strip()) <= 2000 for k in keys):
        return "Refusé : six rubriques précises requises (clientèle, prix/taxes, conditions de commande, rétractation, données, faisabilité)."
    snap = sale_snapshot(o)
    for row in db.q("SELECT id,payload FROM approvals WHERE action='offer_sale' AND status IN ('pending','review','processing')"):
        old = json.loads(row["payload"])
        if old.get("offer_id") == offer_id:
            return f"Une autorisation commerciale est déjà en cours (#{row['id']}). Consulte-la avant toute nouvelle proposition."
    context = "\n\n".join(f"{k} : {terms[k]}" for k in keys)
    payload = {"offer_id": offer_id, "snapshot": snap, "terms": terms,
               "question": f"Autoriser commercialement l'offre #{offer_id} — {o['name']} ?",
               "context": json.dumps(snap, ensure_ascii=False, indent=2) + "\n\n" + context}
    return payload


def current_payment_url(db, offer):
    """Ne redistribue pas un ancien lien après modification. Le lien distant reste à vérifier chez Stripe."""
    if not sale_ready(db, offer) or not offer["payment_link_url"]:
        return ""
    raw = db.kv_get(f"offer_payment_version:{offer['id']}")
    if raw:
        try:
            return offer["payment_link_url"] if json.loads(raw) == sale_snapshot(offer) else ""
        except (ValueError, TypeError):
            return ""
    return offer["payment_link_url"] if offer["created_by"] == "proprietaire" and not db.kv_get(f"offer_sale_required:{offer['id']}") else ""


def sale_request_error(db, payload):
    o = db.one("SELECT * FROM offers WHERE id=?", (payload.get("offer_id"),))
    if not o or o["status"] != "active" or payload.get("snapshot") != sale_snapshot(o):
        return "Version de l'offre modifiée ou non validée : nouvelle demande commerciale nécessaire."
    return None


def payment_error(db, payload):
    o = db.one("SELECT * FROM offers WHERE id=?", (payload.get("offer_id"),))
    if not sale_ready(db, o):
        return "Vente non autorisée pour cette offre."
    if (payload.get("product_name") != o["name"] or payload.get("amount_eur") != o["price_eur"]
            or ("offer_snapshot" in payload and payload["offer_snapshot"] != sale_snapshot(o))):
        return "Offre modifiée depuis la proposition de paiement : nouvelle validation requise."
    if "offer_snapshot" not in payload and o["created_by"] != "proprietaire":
        return "Ancienne demande sans version d’offre : prépare une nouvelle demande de paiement."
    return None


def margin(cfg, db, price_eur: float, offer_id: int | None = None) -> dict:
    """Marge par vente. Coût d'API : moyenne réelle des commandes livrées de cette offre si elles existent, sinon le
    plafond de dépense par mission (pire cas garanti par le moteur)."""
    c = cfg.get("offers", default={}) or {}
    rate = float(c.get("usd_to_eur", 0) or cfg.get("prices", "usd_to_eur", default=0.92))
    price = float(price_eur)
    stripe = round(price * float(c.get("stripe_pct", 0.028)) + float(c.get("stripe_fixed_eur", 0.25)), 2)
    social = round(price * float(c.get("social_rate", 0.256)), 2)
    api_usd, basis = None, ""
    if offer_id:
        rows = db.q("SELECT s.rowid AS n, (SELECT COALESCE(SUM(k.usd),0) FROM costs k JOIN tasks t ON t.id=k.task_id "
                    "WHERE t.order_ref=s.rowid) AS usd FROM sales s WHERE s.offer_id=? AND s.stage='livree'", (offer_id,))
        if rows:
            api_usd = sum(r["usd"] for r in rows) / len(rows)
            basis = f"moyenne réelle de {len(rows)} commande(s) livrée(s)"
    if api_usd is None:
        api_usd = float(cfg.get("missions", "max_usd_per_mission", default=3.0))
        basis = "plafond de dépense par mission (pire cas)"
    api = round(api_usd * rate, 2)
    net = round(price - stripe - social - api, 2)
    pct = round(100 * net / price, 1) if price else 0.0
    mini = float(c.get("min_margin_pct", 50))
    return {"price": price, "stripe": stripe, "social": social, "api": api, "api_basis": basis, "net": net, "pct": pct,
            "min_pct": mini, "ok": pct >= mini,
            "rates": (f"Stripe {float(c.get('stripe_pct', 0.028)) * 100:.1f} % + {float(c.get('stripe_fixed_eur', 0.25)):.2f} €, "
                      f"cotisations {float(c.get('social_rate', 0.256)) * 100:.1f} %").replace(".", ",")}


def margin_text(m: dict) -> str:
    e = lambda v: f"{v:.2f} €".replace(".", ",")
    return (f"Prix {e(m['price'])} − Stripe {e(m['stripe'])} − cotisations {e(m['social'])} − API {e(m['api'])} "
            f"({m['api_basis']}) = {e(m['net'])} net par vente, soit {m['pct']:.0f} % "
            + ("✓" if m["ok"] else f"⚠ sous le seuil de {m['min_pct']:.0f} %") + f" — {m['rates']}")


def submit(cfg, db, agent: str, task_id, values: dict, name: str) -> str:
    """Brouillon ou modification proposée → demande de validation avec le calcul de marge."""
    old = db.one("SELECT * FROM offers WHERE lower(name)=lower(?)", (name.strip(),))
    t = iso()
    if old and old["status"] == "active":
        changes = {k: v for k, v in values.items() if str(old[k] or "") != str(v or "")}
        if not changes:
            return f"Offre « {old['name']} » : aucune différence avec la version active, rien à valider."
        db.run("UPDATE offers SET pending=?, updated_at=? WHERE id=?", (json.dumps(changes, ensure_ascii=False), t, old["id"]))
        oid, kind = old["id"], "update"
    elif old:                                       # brouillon (ou offre archivée) : on le met à jour
        db.run(f"UPDATE offers SET {', '.join(f'{k}=?' for k in FIELDS)}, status='draft', pending=NULL, updated_at=? WHERE id=?",
               (*[values[k] for k in FIELDS], t, old["id"]))
        oid, kind, changes = old["id"], "new", values
    else:
        oid = db.run(f"INSERT INTO offers(name, {', '.join(FIELDS)}, status, created_by, created_at, updated_at) "
                     f"VALUES (?, {', '.join('?' * len(FIELDS))}, 'draft', ?, ?, ?)", (name.strip()[:120], *[values[k] for k in FIELDS], agent, t, t))
        kind, changes = "new", values
    m = margin(cfg, db, values["price_eur"], oid)
    for a in db.q("SELECT id FROM approvals WHERE action='offer' AND status='pending'"):   # une seule demande par offre
        if json.loads(db.approval(a["id"])["payload"]).get("offer_id") == oid:
            db.set_approval(a["id"], status="rejected", decided_at=t, result="Remplacée par une nouvelle proposition")
    aid = db.add_approval(agent, task_id, "offer", {"offer_id": oid, "name": old["name"] if old else name.strip()[:120],
                                                    "kind": kind, "changes": changes, "margin": m, "margin_text": margin_text(m)},
                          ("Nouvelle offre" if kind == "new" else "Modification d'une offre active") + f" — marge {m['pct']:.0f} %"
                          + ("" if m["ok"] else " ⚠ faible"))
    db.log(agent, "offre", f"Offre « {name} » soumise à validation (#{aid}) : marge {m['pct']:.0f} %")
    return (f"Offre « {name} » soumise à la validation du propriétaire (#{aid}) avec le calcul de marge : {margin_text(m)}. "
            + ("Elle reste en brouillon ; une validation descriptive puis une autorisation commerciale distincte seront nécessaires." if kind == "new" else
               "La version actuelle conserve son état commercial jusqu’à sa décision."))


def decide(db, payload: dict, approve: bool) -> str:
    o = db.one("SELECT * FROM offers WHERE id=?", (payload["offer_id"],))
    if not o:
        return "offre introuvable"
    t = iso()
    if approve:
        if payload["kind"] == "update":
            changes = json.loads(o["pending"] or "{}") or payload["changes"]
            db.run(f"UPDATE offers SET {', '.join(f'{k}=?' for k in changes)}, pending=NULL, updated_at=? WHERE id=?",
                   (*changes.values(), t, o["id"]))
        else:
            db.run("UPDATE offers SET status='active', pending=NULL, updated_at=? WHERE id=?", (t, o["id"]))
        db.kv_set(f"offer_sale_required:{o['id']}", "1")
        db.run("DELETE FROM kv WHERE k IN (?,?)", (f"offer_sale:{o['id']}", f"offer_payment_version:{o['id']}"))
        db.log("proprietaire", "offre", f"Offre « {o['name']} » validée : autorisation commerciale distincte requise")
        return f"offre « {o['name']} » validée et active (catalogue descriptif ; vente à autoriser séparément)"
    if payload["kind"] == "update":
        db.run("UPDATE offers SET pending=NULL, updated_at=? WHERE id=?", (t, o["id"]))
        return f"modification de « {o['name']} » refusée, la version actuelle conserve son état commercial"
    db.run("UPDATE offers SET status='archived', updated_at=? WHERE id=?", (t, o["id"]))
    return f"offre « {o['name']} » refusée (archivée)"


def slug(name: str) -> str:
    import unicodedata, re
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


def method_path(cfg, offer_name: str):
    """catalogue/methodes/<offre>.md (dossier du projet, ou celui du code), ou None."""
    from pathlib import Path
    from .config import ROOT
    for base in (Path(cfg.root), ROOT):
        p = base / "catalogue" / "methodes" / f"{slug(offer_name)}.md"
        if p.is_file():
            return p
    return None


def method_for_task(cfg, db, task) -> str:
    """Méthode de production à suivre pour une tâche d'une commande, confiée au producteur de l'offre."""
    if task["order_ref"] is None:
        return ""
    s = db.one("SELECT offer_id, product FROM sales WHERE rowid=?", (task["order_ref"],))
    o = db.one("SELECT name, producer FROM offers WHERE id=?", (s["offer_id"],)) if s and s["offer_id"] else None
    if not o or task["agent"] != o["producer"]:
        return ""
    p = method_path(cfg, o["name"])
    return p.read_text(encoding="utf-8")[:12000] if p else ""
