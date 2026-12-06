"""API du tableau de bord : profil légal, CRM, devis et factures, pipeline, support et marketing réels.

Déplacé de server.py le 06/12/2026 (lot 10), sans changement de comportement."""

from __future__ import annotations


from .common import ApiError


def _get_settings_company(cfg, db, q):
    from ..business.legal_profile import view as legal_view
    return legal_view(cfg)


def _get_business_crm(cfg, db, q):
    # CRM sur la vraie base (05/12/2026) ; en démonstration isolée, route servie avant la table.
    from ..business.owner_crm import board as crm_board
    return crm_board(db, q("q") or "")


def _post_settings_company(cfg, db, body, **_):
    # Profil légal (company.legal de config.json, fichier local) depuis Paramètres.
    from ..business.legal_profile import save as legal_save
    try:
        return legal_save(cfg, body)
    except ValueError as exc:
        raise ApiError(400, str(exc)[:200]) from None


def _post_business_commercial(cfg, db, body, **_):
    # Catalogue, devis et factures réels ; en démonstration isolée, route servie plus haut par la démo.
    from ..business.owner_commercial import action
    from ..business.crm import Conflict
    try:
        return action(cfg, db, body)
    except Conflict as exc:
        raise ApiError(409, str(exc)[:200] or "Conflit : recharger") from None
    except (ValueError, TypeError) as exc:
        raise ApiError(400, str(exc)[:200] or "Paramètres refusés") from None


def _post_business_pipeline(cfg, db, body, **_):
    # Pipeline réel (lot 4) ; en démonstration isolée, route servie plus haut par la démo.
    from ..business.owner_pipeline import action
    from ..business.crm import Conflict
    try:
        return action(db, body)
    except Conflict as exc:
        raise ApiError(409, str(exc)[:200] or "Conflit : recharger le pipeline") from None
    except (ValueError, TypeError) as exc:
        raise ApiError(400, str(exc)[:200] or "Paramètres du pipeline refusés") from None


SUPPORT_FIELDS = {"support_board": ({"action"}, {"state"}), "support_decide": ({"action", "id", "revision", "decision"}, {"reason"})}


def _post_business_support(cfg, db, body, **_):
    # Support réel (lot 5) : tickets depuis la boîte mail ; en démonstration isolée, route servie par la démo.
    from .. import support_tickets as st
    name = body.get("action") if isinstance(body, dict) else None
    if name not in SUPPORT_FIELDS:
        raise ApiError(400, "Action support inconnue")
    required, optional = SUPPORT_FIELDS[name]
    if not required <= set(body) or set(body) - required - optional:
        raise ApiError(400, "Paramètres support invalides")
    try:
        if name == "support_board":
            return st.board(db, body.get("state", "open"))
        return st.decide(db, body["id"], body["revision"], body["decision"], body.get("reason", ""))
    except st.Conflict as exc:
        raise ApiError(409, str(exc)[:200]) from None
    except ValueError as exc:
        raise ApiError(400, str(exc)[:200]) from None


MARKETING_FIELDS = {
    "marketing_board": {"action"},
    "campaign_create": {"action", "name", "tag", "brief"},
    "campaign_update": {"action", "id", "revision", "name", "tag", "brief", "subject", "body"},
    "campaign_ask_agent": {"action", "id", "revision"},
    "campaign_prepare": {"action", "id", "revision", "confirm"},
    "campaign_send": {"action", "id", "confirm"},
    "campaign_cancel": {"action", "id", "revision", "confirm"},
}


def _post_business_marketing(cfg, db, body, **_):
    # Marketing réel (lot 6) : campagnes email vers le CRM ; en démonstration isolée, route servie par la démo.
    from .. import marketing_campaigns as mc
    name = body.get("action") if isinstance(body, dict) else None
    if name not in MARKETING_FIELDS or set(body) != MARKETING_FIELDS[name]:
        raise ApiError(400, "Action ou paramètres marketing invalides")
    try:
        if name == "marketing_board":
            return mc.board(db)
        if name == "campaign_create":
            return mc.create(db, body["name"], body["tag"], body["brief"])
        if name == "campaign_update":
            return mc.update(db, body["id"], body["revision"], body["name"], body["tag"], body["brief"], body["subject"], body["body"])
        if name == "campaign_ask_agent":
            return mc.ask_agent(db, body["id"], body["revision"])
        if name == "campaign_prepare":
            return mc.prepare(cfg, db, body["id"], body["revision"], body["confirm"])
        if name == "campaign_send":
            return mc.send_batch(cfg, db, body["id"], body["confirm"])
        return mc.cancel(cfg, db, body["id"], body["revision"], body["confirm"])
    except mc.Conflict as exc:
        raise ApiError(409, str(exc)[:200]) from None
    except ValueError as exc:
        raise ApiError(400, str(exc)[:200]) from None


def _post_business_crm(cfg, db, body, **_):
    from ..business.owner_crm import action
    from ..business.crm import Conflict
    try:
        return action(db, body)
    except Conflict as exc:
        raise ApiError(409, str(exc)[:200] or "Conflit : recharger la fiche") from None
    except (ValueError, TypeError) as exc:
        raise ApiError(400, str(exc)[:200] or "Paramètres CRM refusés") from None
