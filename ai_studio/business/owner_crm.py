"""CRM sur la vraie base (/api/business/crm), adopté le 05/12/2026.

Mêmes opérations que le Sales Center de démonstration (`demo_api.crm_action`), sans les contrôles
« données fictives » : les adresses et champs sont validés par le CRM natif. Le CRM n'envoie rien :
aucun email, aucune action externe ; un STOP enregistré ici bloque aussi la prospection et les envois
validés (registre d'opposition commun, migration v4).

Les routes communes ont déjà vérifié Host, session propriétaire et X-AI-Studio ; le serveur exige
en plus l'Origin exacte pour tout POST. Devis et factures : `owner_commercial` ; pipeline : `owner_pipeline` ;
support et marketing restent en démonstration isolée.
"""
from .crm import CRM
from .crm.store import email_key
from .demo_api import crm_action

SOURCE = "owner"
LIMIT = 200


def _email(value):
    return email_key(value)


def _profile(data):
    if data is not None and not isinstance(data, dict):
        raise ValueError("Profil invalide")
    return data


def board(db, query=""):
    crm = CRM(db)

    def entries(archived):
        return [{**crm._snapshot(r["id"]), "opposed": crm.is_suppressed(r["email"])}
                for r in crm.search(query or "", LIMIT, archived=archived)]
    return {"mode": "owner", "contacts": entries(False), "archived_contacts": entries(True),
            "organizations": crm.organizations(), "limit": LIMIT}


def action(db, body):
    if not isinstance(body, dict) or not isinstance(body.get("action"), str):
        raise ValueError("Action CRM requise")
    crm = CRM(db)
    if body["action"] == "project_legacy":
        if set(body) != {"action"}:
            raise ValueError("Paramètres inconnus")
        return {"count": crm.project_legacy()}
    result = crm_action(crm, body["action"], body, email=_email, profile=_profile, source=SOURCE)
    if result is NotImplemented:
        raise ValueError("Opération CRM inconnue")
    return result
