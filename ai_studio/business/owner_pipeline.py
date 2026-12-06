"""Pipeline commercial sur la vraie base (/api/business/pipeline), lot 4 du 06/12/2026.

Mêmes opérations que la démonstration (`demo_api.pipeline_action`), avec `Pipeline(mode="owner")` :
opportunités reliées aux vrais contacts du CRM ; une opportunité est gagnée quand un devis qui la cite
est accepté (`pipeline.quote_outcome`), jamais à la main. Rien n'est envoyé : aucun email, aucun agent
lancé. Les routes communes ont déjà vérifié Host, session propriétaire, X-AI-Studio et l'Origin exacte.
"""
from .crm import CRM
from .demo_api import pipeline_action
from .pipeline import Pipeline


def action(db, body):
    if not isinstance(body, dict) or not isinstance(body.get("action"), str):
        raise ValueError("Action pipeline requise")
    return pipeline_action(Pipeline(CRM(db), mode="owner"), body["action"], body)
