"""Interface de fournisseur sans accès au stockage, réseau ou outils."""
from typing import Protocol
from ..models import TICKS


class ArrangementProvider(Protocol):
    def propose(self, context: dict) -> dict:
        """Retourner exclusivement un objet conforme au contrat H1."""


class LocalSimulation:
    """Heuristique déterministe, ni GPT réel ni compréhension sémantique."""
    def propose(self, context):
        if context.get("mode")=="reorganize":
            from .edits import simulate_edits
            return simulate_edits(context)
        position=context["end_ticks"]
        remaining=context["duration_ticks"]
        groups={}
        for asset in context["media"]:
            if remaining<=0:
                break
            kind=asset["kind"]
            duration=min(remaining,5*TICKS if kind=="image" else asset["duration_ticks"])
            track=groups.setdefault(kind,{"type":kind,"name":"Suggestion locale · "+kind,"clips":[]})
            track["clips"].append({"asset_id":asset["id"],"start":position,"source_in":0,"duration":duration})
            position+=duration
            remaining-=duration
        return {"schema":1,"tracks":list(groups.values())}
