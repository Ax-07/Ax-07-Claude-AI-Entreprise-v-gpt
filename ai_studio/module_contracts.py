"""Premier contrat P2 : modules Python de confiance, accès en lecture aux outils existants.

Ce n'est pas un bac à sable Python. Le registre n'importe aucun code à partir
de config.json, d'un manifeste utilisateur, d'un chemin ou d'une URL. Les
modules sont explicitement assemblés par le code de l'application.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable

CONTRACT_VERSION = 1
# Liste fermée de services sans écriture métier ou transport fournisseur.
READ_TOOLS = frozenset(("list_tasks", "get_task_result", "budget_status"))
_ID = re.compile(r"[a-z][a-z0-9_]{0,63}\Z")
_VERSION = re.compile(r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\Z")


class ModuleContractError(ValueError):
    pass


@dataclass(frozen=True)
class ModuleManifest:
    id: str
    version: str
    contract_version: int
    tools: tuple[str, ...]

    def validate(self):
        if not isinstance(self.id, str) or not _ID.fullmatch(self.id):
            raise ModuleContractError("Identifiant de module invalide.")
        if not isinstance(self.version, str) or not _VERSION.fullmatch(self.version):
            raise ModuleContractError("Version de module invalide.")
        if type(self.contract_version) is not int or self.contract_version != CONTRACT_VERSION:
            raise ModuleContractError("Contrat de module incompatible.")
        if (type(self.tools) is not tuple or not self.tools
                or any(not isinstance(tool, str) or tool not in READ_TOOLS for tool in self.tools)
                or len(set(self.tools)) != len(self.tools)):
            raise ModuleContractError("Services de module inconnus, dupliqués ou non autorisés.")
        from .tools import REGISTRY, SENSITIVE_PROPOSALS
        if any(tool not in REGISTRY or REGISTRY[tool].sensitive or tool in SENSITIVE_PROPOSALS
               for tool in self.tools):
            raise ModuleContractError("Service du socle incompatible.")


class ModuleServices:
    """Façade étroite ; le ToolContext fourni par l'appelant reste la source des droits."""

    def __init__(self, manifest, ctx):
        self._manifest = manifest
        self._ctx = ctx

    def invoke(self, name: str, args: dict | None = None) -> str:
        from .tools import REGISTRY, allowed_tools, run_tool, SENSITIVE_PROPOSALS
        if (not isinstance(name, str) or name not in self._manifest.tools
                or name not in READ_TOOLS or name not in allowed_tools(self._ctx)
                or name not in REGISTRY or REGISTRY[name].sensitive
                or name in SENSITIVE_PROPOSALS):
            raise ModuleContractError("Service non autorisé dans ce contexte.")
        if args is not None and not isinstance(args, dict):
            raise ModuleContractError("Arguments de service invalides.")
        # Ne jamais invoquer directement Tool.func ; contrôles R07 et limites
        # de sortie sont maintenus par run_tool.
        return run_tool(name, self._ctx, args or {})


class ModuleRegistry:
    """Registre local à la composition, sans mutation de REGISTRY ni de ROLES."""

    def __init__(self):
        self._modules: dict[str, tuple[ModuleManifest, Callable]] = {}

    def register(self, manifest: ModuleManifest, handler: Callable):
        if not isinstance(manifest, ModuleManifest) or not callable(handler):
            raise ModuleContractError("Déclaration de module invalide.")
        manifest.validate()
        if manifest.id in self._modules:
            raise ModuleContractError("Identifiant de module déjà enregistré.")
        self._modules[manifest.id] = (manifest, handler)

    def manifests(self) -> tuple[ModuleManifest, ...]:
        return tuple(self._modules[name][0] for name in sorted(self._modules))

    def run(self, module_id: str, ctx, payload: dict):
        from .tools import allowed_tools
        if not isinstance(module_id, str) or module_id not in self._modules:
            raise ModuleContractError("Module non enregistré.")
        if not isinstance(payload, dict):
            raise ModuleContractError("Entrée de module invalide.")
        manifest, handler = self._modules[module_id]
        manifest.validate()
        # Refus avant toute lecture si un droit déclaré manque. Le rôle,
        # l'attribution de tâche et ctx.allowed ne sont jamais étendus.
        if not set(manifest.tools) <= allowed_tools(ctx):
            raise ModuleContractError("Droits du contexte insuffisants pour ce module.")
        return handler(ModuleServices(manifest, ctx), payload)
