"""Exemple indépendant P2, exclusivement destiné aux recettes fictives.

Aucune clé, base propre, appel de modèle, route HTTP ou activation automatique.
"""
from ai_studio.module_contracts import CONTRACT_VERSION, ModuleContractError, ModuleManifest

MANIFEST = ModuleManifest("demo_readonly", "1.0.0", CONTRACT_VERSION,
                          ("list_tasks", "budget_status"))


def report(services, payload):
    if set(payload) - {"limit"}:
        raise ModuleContractError("Paramètre de démonstration inconnu.")
    limit = payload.get("limit", 5)
    if type(limit) is not int or not 1 <= limit <= 40:
        raise ModuleContractError("Limite de démonstration invalide.")
    return {"tasks": services.invoke("list_tasks", {"limit": limit}),
            "budget": services.invoke("budget_status"), "mode": "demo-readonly"}


def register(registry):
    registry.register(MANIFEST, report)
