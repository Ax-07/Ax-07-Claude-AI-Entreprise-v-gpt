"""Contrats P2 : modules Python de confiance, services explicites du socle.

Ce n'est pas un bac à sable Python. Le registre n'importe aucun code à partir
de config.json, d'un manifeste utilisateur, d'un chemin ou d'une URL. Les
modules sont explicitement assemblés par le code de l'application.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable

CONTRACT_VERSION = 1
WRITE_CONTRACT_VERSION = 2
# Liste fermée de services sans écriture métier ou transport fournisseur.
READ_TOOLS = frozenset(("list_tasks", "get_task_result", "budget_status"))
V2_READ_TOOLS = READ_TOOLS | frozenset(("recall", "read_file"))
WRITE_TOOLS = frozenset(("remember", "write_file"))
PROPOSAL_TOOLS = frozenset(("request_owner_decision",))


def permitted_tools(version):
    if version == CONTRACT_VERSION:
        return READ_TOOLS
    if version == WRITE_CONTRACT_VERSION:
        return V2_READ_TOOLS | WRITE_TOOLS | PROPOSAL_TOOLS
    return frozenset()


def _compatible_tool(name):
    from .tools import REGISTRY, SENSITIVE_PROPOSALS
    t = REGISTRY.get(name)
    if name in PROPOSAL_TOOLS:
        return bool(t and t.sensitive and SENSITIVE_PROPOSALS.get(name) == "decision")
    return bool(t and not t.sensitive and name not in SENSITIVE_PROPOSALS)


def _validate_args(name, args):
    from .tools import REGISTRY
    schema = REGISTRY[name].schema
    props = schema["properties"]
    if set(args) - props.keys() or not set(schema["required"]) <= args.keys():
        raise ModuleContractError("Arguments de service inconnus ou manquants.")
    types = {"string": str, "integer": int, "boolean": bool}
    for key, value in args.items():
        expected = types.get(props[key].get("type"))
        if expected is None or type(value) is not expected:
            raise ModuleContractError("Type d'argument invalide.")
        if isinstance(value, str) and (len(value) > 200000 or "\x00" in value):
            raise ModuleContractError("Argument texte invalide.")
    if "limit" in args and not 1 <= args["limit"] <= 40:
        raise ModuleContractError("Limite invalide.")
    if "task_id" in args and args["task_id"] <= 0:
        raise ModuleContractError("Identifiant de tâche invalide.")
    if "offset" in args and args["offset"] < 0:
        raise ModuleContractError("Position invalide.")
    # Ne pas masquer les troncatures historiques pour les nouveaux modules.
    if name == "remember" and (not args["topic"].strip() or len(args["topic"].strip()) > 80
                               or not args["content"].strip() or len(args["content"]) > 4000):
        raise ModuleContractError("Mémoire vide ou hors limites.")
    if name == "request_owner_decision" and (not args["question"].strip() or len(args["question"]) > 1000
                                              or len(args.get("context", "")) > 12000):
        raise ModuleContractError("Demande de décision hors limites.")
    if "path" in args and (not args["path"].strip() or len(args["path"]) > 1024):
        raise ModuleContractError("Chemin de service invalide.")


def current_task(ctx):
    """Contrôle additionnel pour écritures : pas de tâche absente/périmée."""
    if ctx.task is None:
        raise ModuleContractError("Tâche acquise requise.")
    try:
        row = ctx.db.task(ctx.task["id"])
        if (row is None or row["agent"] != ctx.agent or ctx.task["agent"] != ctx.agent
                or row["status"] != "running" or ctx.task["status"] != "running"
                or row["attempts"] != ctx.task["attempts"]):
            raise ModuleContractError("Acquisition de tâche périmée.")
    except (KeyError, IndexError, TypeError):
        raise ModuleContractError("Contexte de tâche invalide.") from None
    return row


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
        if type(self.contract_version) is not int or not permitted_tools(self.contract_version):
            raise ModuleContractError("Contrat de module incompatible.")
        if (type(self.tools) is not tuple or not self.tools
                or any(not isinstance(tool, str) or tool not in permitted_tools(self.contract_version) for tool in self.tools)
                or len(set(self.tools)) != len(self.tools)):
            raise ModuleContractError("Services de module inconnus, dupliqués ou non autorisés.")
        if any(not _compatible_tool(tool) for tool in self.tools):
            raise ModuleContractError("Service du socle incompatible.")


class ModuleServices:
    """Façade étroite ; le ToolContext fourni par l'appelant reste la source des droits."""

    def __init__(self, manifest, ctx):
        self._manifest = manifest
        self._ctx = ctx

    def invoke(self, name: str, args: dict | None = None) -> str:
        from .tools import allowed_tools, run_tool
        if (not isinstance(name, str) or name not in self._manifest.tools
                or name not in permitted_tools(self._manifest.contract_version)
                or name not in allowed_tools(self._ctx) or not _compatible_tool(name)):
            raise ModuleContractError("Service non autorisé dans ce contexte.")
        if args is not None and not isinstance(args, dict):
            raise ModuleContractError("Arguments de service invalides.")
        # Ne jamais invoquer directement Tool.func ; contrôles R07 et limites
        # de sortie sont maintenus par run_tool.
        ctx = self._ctx
        if self._manifest.contract_version == WRITE_CONTRACT_VERSION:
            from pathlib import Path
            if Path(ctx.db.path).resolve() != Path(ctx.cfg.db_path).resolve():
                raise ModuleContractError("Base du socle incohérente.")
            _validate_args(name, args or {})
        if name in WRITE_TOOLS | PROPOSAL_TOOLS | {"read_file"}:
            from dataclasses import replace
            # Recharger notamment order_ref : ne pas utiliser une ancienne attribution
            # de commande pour contourner le cloisonnement des fichiers.
            ctx = replace(ctx, task=current_task(ctx))
        return run_tool(name, ctx, args or {})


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
