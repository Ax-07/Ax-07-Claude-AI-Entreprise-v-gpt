"""Catalogue et devis sur la vraie base (/api/business/commercial), adopté le 05/12/2026.

Même interface que la démonstration (`demo_api.commercial_action`), en mode réel de `Commercial` :
vrais clients du CRM, numéros DEV-000001 continus, mentions légales du profil (Paramètres) figées
dans chaque version, TVA à 0 % imposée en franchise. Aucun envoi au client : le PDF se télécharge.
Factures (05/12/2026) et acomptes (06/12/2026) : depuis un devis accepté, numéros FAC-000001 continus attribués à l'émission
(`invoices.py`) ; le règlement reçu hors application s'enregistre à la main ; avoirs AV continus. Pas de livrable ni de mission.
"""
import base64
from . import legal_profile
from .commercial import Commercial
from .crm import CRM
from .demo_api import commercial_action
from .invoices import Invoices

ALLOWED = frozenset(("commercial_board", "commercial_offer", "commercial_offer_decide", "commercial_duplicate",
                     "commercial_quote", "commercial_quote_decide", "commercial_pdf", "commercial_quality",
                     "commercial_history", "commercial_versions"))


INVOICE_FIELDS = {
    "invoice_create": {"action", "quote_id", "revision", "digest", "service_date"},
    "deposit_create": {"action", "quote_id", "revision", "digest", "percent_bps", "amount_cents"},
    "invoice_issue": {"action", "id", "revision", "digest", "confirm"},
    "invoice_cancel": {"action", "id", "revision", "confirm"},
    "invoice_paid": {"action", "id", "revision", "paid_on", "method", "confirm"},
    "invoice_pdf": {"action", "id"},
    "invoice_history": {"action", "id"},
    "credit_issue": {"action", "id", "revision", "digest", "amount_cents", "reason", "confirm"},
    "credit_refund": {"action", "id", "refunded_on", "method", "confirm"},
    "credit_pdf": {"action", "id"},
}


def invoice_action(cfg, c, body):
    name = body["action"]
    if set(body) != INVOICE_FIELDS[name]:
        raise ValueError("Paramètres de facture invalides")
    inv = Invoices(c)
    if name == "invoice_create":
        return inv.create(body["quote_id"], body["revision"], body["digest"], body["service_date"])
    if name == "deposit_create":
        return inv.create_deposit(body["quote_id"], body["revision"], body["digest"], body["percent_bps"], body["amount_cents"])
    if name == "invoice_issue":
        return inv.issue(body["id"], body["revision"], body["digest"], body["confirm"])
    if name == "invoice_cancel":
        return inv.cancel(body["id"], body["revision"], body["confirm"])
    if name == "invoice_paid":
        return inv.mark_paid(body["id"], body["revision"], body["paid_on"], body["method"], body["confirm"])
    if name == "invoice_history":
        return {"history": inv.history(body["id"])}
    if name == "credit_issue":
        return inv.issue_credit(body["id"], body["revision"], body["digest"], body["amount_cents"], body["reason"], body["confirm"])
    if name == "credit_refund":
        return inv.mark_refunded(body["id"], body["refunded_on"], body["method"], body["confirm"])
    from . import invoice_pdf
    if name == "credit_pdf":
        note = inv.credit(body["id"])
        raw = invoice_pdf.render_credit(note, cfg)
        return {"data": base64.b64encode(raw).decode("ascii"), "filename": note["number"] + ".pdf"}
    document = inv.get(body["id"])
    raw = invoice_pdf.render(document, cfg)
    return {"data": base64.b64encode(raw).decode("ascii"), "filename": document["number"] + ".pdf"}


SEND_FIELDS = {"quote_send": {"action", "id", "version_id"}, "invoice_send": {"action", "id"}, "credit_send": {"action", "id"}}
ACTIVE = ("pending", "review", "processing", "uncertain")


def _fr(day):
    y, m, d = day.split("-")
    return f"{d}/{m}/{y}"


def _sends(db, number):
    rows = db.q("SELECT id,status FROM approvals WHERE action='send_email' AND json_extract(payload,'$.business_document')=? "
                "ORDER BY id", (number,))
    return [{"approval_id": r["id"], "status": r["status"]} for r in rows]


def send_request(cfg, db, c, body):
    """Prépare l'envoi d'un document au client : PDF figé au coffre + demande « send_email » dans la file de
    validation. Rien ne part avant ta décision (objet et texte modifiables) ; mode test et oppositions appliqués."""
    from . import invoice_pdf, quote_pdf
    from ..outgoing import freeze_bytes
    name = body["action"]
    if set(body) != SEND_FIELDS[name]:
        raise ValueError("Paramètres d'envoi invalides")
    seller = c.legal["name"]
    if name == "quote_send":
        q = c.quote(body["id"])
        v = next((x for x in c.versions("quote", q["id"]) if x["id"] == body["version_id"]), None)
        if v is None or v["id"] != q["version"]["id"]:
            raise ValueError("Version courante du devis requise")
        if q["state"] not in ("validated", "accepted") or "seller" not in v["data"]:
            raise ValueError("Seul un devis réel validé peut être envoyé")
        document, filename = q["number"], f'{q["number"]}-v{v["seq"]}.pdf'
        raw = quote_pdf.render(q["number"], v["seq"], v["data"], cfg)
        customer = v["data"]["customer"]
        subject = f"Devis {document} — {seller}"
        text = (f"Veuillez trouver ci-joint notre devis {document} (version {v['seq']}), valable jusqu'au "
                f"{_fr(v['data']['valid_until'])}.\n\nPour l'accepter, merci de nous le retourner daté et signé, "
                "précédé de la mention « Bon pour accord ».")
    else:
        inv = Invoices(c)
        if name == "invoice_send":
            doc = inv.get(body["id"])
            if doc["state"] != "issued":
                raise ValueError("Seule une facture émise peut être envoyée")
            raw = invoice_pdf.render(doc, cfg)
            d = doc["data"]
            kind = "facture d'acompte" if doc["kind"] == "deposit" else "facture"
            text = (f"Veuillez trouver ci-joint la {kind} {doc['number']} d'un montant de "
                    f"{quote_pdf.eur(doc['due_cents'])}, à régler avant le {_fr(d['due_on'])}.")
            if doc["deposits_cents"]:
                text += f" Les acomptes déjà versés ({quote_pdf.eur(doc['deposits_cents'])}) sont déduits."
            if doc["paid"]:
                text = f"Veuillez trouver ci-joint la {kind} acquittée {doc['number']}. Merci pour votre règlement."
            subject = f"{kind[0].upper() + kind[1:]} {doc['number']} — {seller}"
        else:
            doc = inv.credit(body["id"])
            raw = invoice_pdf.render_credit(doc, cfg)
            d = doc["data"]
            text = (f"Veuillez trouver ci-joint l'avoir {doc['number']} d'un montant de {quote_pdf.eur(d['total_cents'])}, "
                    f"relatif à la facture {d['invoice_number']}.")
            subject = f"Avoir {doc['number']} — {seller}"
        document, filename, customer = doc["number"], doc["number"] + ".pdf", d["customer"]
    if any(x["status"] in ACTIVE for x in _sends(db, document)):
        raise ValueError("Un envoi de ce document attend déjà ta décision")
    payload = {"to": customer["email"], "subject": subject,
               "body": f"Bonjour {customer['name']},\n\n{text}\n\nCordialement,\n{seller}",
               "business_document": document, **freeze_bytes(cfg, filename, raw)}
    aid = db.add_approval("systeme", None, "send_email", payload, f"Envoi de {document} au client")
    return {"approval_id": aid, "document": document, "to": customer["email"]}


def action(cfg, db, body):
    if not isinstance(body, dict) or not isinstance(body.get("action"), str):
        raise ValueError("Action commerciale requise")
    c = Commercial(db, CRM(db), owner_legal=legal_profile.current(cfg))
    if body["action"] in INVOICE_FIELDS:
        return invoice_action(cfg, c, body)
    if body["action"] in SEND_FIELDS:
        return send_request(cfg, db, c, body)
    result = commercial_action(c, body["action"], body, cfg, allowed=ALLOWED)
    if body["action"] == "commercial_board":
        result["legal_missing"] = legal_profile.missing(c.legal)
        result["invoices"] = Invoices(c).listing()
        for q in result.get("quotes", []):
            q["sends"] = _sends(db, q["number"])
        for i in result["invoices"]:
            i["sends"] = _sends(db, i["number"]) if i["number"] else []
            for note in i["credits"]:
                note["sends"] = _sends(db, note["number"])
    return result
