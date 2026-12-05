"""Catalogue explicite des adaptateurs P2 : aucun chargement dynamique, aucun transport.

La construction des clients LLM existants passe par ce registre. Les services
financiers, de voix et de recherche conservent leurs points d'exécution R05.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from types import MappingProxyType
from typing import Callable


@dataclass(frozen=True)
class ProviderSpec:
    id: str
    capabilities: tuple[str, ...]
    credential_env: str
    llm_factory: Callable | None = None


def _anthropic(cfg, timeout):
    from .llm import AnthropicClient
    return AnthropicClient(timeout=timeout)


def _openai(cfg, timeout):
    from .llm import OpenAIClient
    return OpenAIClient(timeout=timeout,
                        reasoning_effort=cfg.get("openai", "reasoning_effort", default="none"))


# Ordre historique de résolution auto conservé, même si les deux clés sont présentes.
PROVIDERS = MappingProxyType({
    "anthropic": ProviderSpec("anthropic", ("llm", "native_search"), "ANTHROPIC_API_KEY", _anthropic),
    "openai": ProviderSpec("openai", ("llm", "tts"), "OPENAI_API_KEY", _openai),
    "elevenlabs": ProviderSpec("elevenlabs", ("tts",), "ELEVENLABS_API_KEY"),
    "brave": ProviderSpec("brave", ("search",), "BRAVE_API_KEY"),
})


def provider_ids(capability: str) -> tuple[str, ...]:
    return tuple(p.id for p in PROVIDERS.values() if capability in p.capabilities)


def provider_catalog() -> tuple[dict, ...]:
    """Métadonnées publiques, sans valeur de secret ni objet de transport."""
    return tuple({"id": p.id, "capabilities": p.capabilities,
                  "configured": bool(os.environ.get(p.credential_env))}
                 for p in PROVIDERS.values())


def resolve_llm_provider(cfg) -> str:
    p = (cfg.get("provider", default="auto") or "auto").lower()
    candidates = provider_ids("llm")
    if p in candidates:
        return p
    for candidate in candidates:
        if os.environ.get(PROVIDERS[candidate].credential_env):
            return candidate
    return "anthropic"


def create_llm(cfg):
    """Construction uniquement : appel et comptabilité restent dans le moteur existant."""
    spec = PROVIDERS[resolve_llm_provider(cfg)]
    return spec.llm_factory(cfg, int(cfg["runtime"]["request_timeout_seconds"]))
