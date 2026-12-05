"""Catalogue et devis sur la vraie base (/api/business/commercial), adopté le 05/12/2026.

Même interface que la démonstration (`demo_api.commercial_action`), en mode réel de `Commercial` :
vrais clients du CRM, numéros DEV-000001 continus, mentions légales du profil (Paramètres) figées
dans chaque version, TVA à 0 % imposée en franchise. Aucun envoi au client : le PDF se télécharge.
Factures (05/12/2026) : depuis un devis accepté, numéros FAC-000001 continus attribués à l'émission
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


def action(cfg, db, body):
    if not isinstance(body, dict) or not isinstance(body.get("action"), str):
        raise ValueError("Action commerciale requise")
    c = Commercial(db, CRM(db), owner_legal=legal_profile.current(cfg))
    if body["action"] in INVOICE_FIELDS:
        return invoice_action(cfg, c, body)
    result = commercial_action(c, body["action"], body, cfg, allowed=ALLOWED)
    if body["action"] == "commercial_board":
        result["legal_missing"] = legal_profile.missing(c.legal)
        result["invoices"] = Invoices(c).listing()
    return result
