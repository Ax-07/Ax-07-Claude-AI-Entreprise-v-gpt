"""Catalogue et devis sur la vraie base (/api/business/commercial), adopté le 05/12/2026.

Même interface que la démonstration (`demo_api.commercial_action`), en mode réel de `Commercial` :
vrais clients du CRM, numéros DEV-000001 continus, mentions légales du profil (Paramètres) figées
dans chaque version, TVA à 0 % imposée en franchise. Aucun envoi au client : le PDF se télécharge.
Pas encore de commande réelle, de livrable ni de mission depuis un devis.
"""
from . import legal_profile
from .commercial import Commercial
from .crm import CRM
from .demo_api import commercial_action

ALLOWED = frozenset(("commercial_board", "commercial_offer", "commercial_offer_decide", "commercial_duplicate",
                     "commercial_quote", "commercial_quote_decide", "commercial_pdf", "commercial_quality",
                     "commercial_history", "commercial_versions"))


def action(cfg, db, body):
    if not isinstance(body, dict) or not isinstance(body.get("action"), str):
        raise ValueError("Action commerciale requise")
    c = Commercial(db, CRM(db), owner_legal=legal_profile.current(cfg))
    result = commercial_action(c, body["action"], body, cfg, allowed=ALLOWED)
    if body["action"] == "commercial_board":
        result["legal_missing"] = legal_profile.missing(c.legal)
    return result
