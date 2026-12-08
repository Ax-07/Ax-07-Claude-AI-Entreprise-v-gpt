"""Démonstrateur P2 v2 : aucune activation automatique ni transport."""
from ai_studio.module_contracts import ModuleManifest, ModuleContractError, WRITE_CONTRACT_VERSION

MANIFEST = ModuleManifest("demo_write", "1.0.0", WRITE_CONTRACT_VERSION,
                          ("remember", "recall", "write_file", "read_file", "request_owner_decision"))


def handle(services, payload):
    if set(payload) != {"service", "args"}:
        raise ModuleContractError("Entrée de démonstration invalide.")
    return services.invoke(payload["service"], payload["args"])


def register(registry):
    registry.register(MANIFEST, handle)
