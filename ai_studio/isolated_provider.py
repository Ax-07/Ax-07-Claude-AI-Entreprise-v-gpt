"""Préparation interne d'un lot fournisseur ; les constructeurs n'appellent rien.

Le cycle natif utilise la copie pour le runner ET BudgetGuard, sous marqueur
durable. Les tarifs configurés ne constituent pas une vérification des prix
réels du fournisseur. Une modification non coopérative n'est pas couverte.
"""
from __future__ import annotations

from copy import deepcopy
import math

from .config import Config
from .llm import AnthropicClient, OpenAIClient, models_for
from .provider_registry import create_llm


def _positive_number(value):
    return type(value) in (int, float) and math.isfinite(value) and value > 0


def _check_prices(cfg, provider):
    models = cfg["models"]
    # Ne pas utiliser un modèle implicite ou le tarif de secours de compute_cost.
    explicit = models.get(provider)
    if provider == "anthropic" and "default" in models:
        raise ValueError("Format historique des modèles non admis pour un lot fournisseur.")
    if not isinstance(explicit, dict) or any(
            type(explicit.get(k)) is not str or not explicit[k].strip() for k in ("default", "strong")):
        raise ValueError("Deux références de modèles explicites sont requises.")
    if models_for(cfg) != explicit:
        raise ValueError("Sélection de modèles divergente.")
    prices = cfg["prices"]
    for model in {explicit["default"], explicit["strong"]}:
        price = prices.get(model)
        if not isinstance(price, dict) or any(not _positive_number(price.get(k)) for k in ("input", "output")):
            raise ValueError("Tarif de modèle absent ou invalide.")
        for key in ("cached_input", "long_input", "long_output", "long_threshold"):
            if key in price and not _positive_number(price[key]):
                raise ValueError("Tarif optionnel ou seuil invalide.")
        if "long_threshold" in price and not {"long_input", "long_output"} <= price.keys():
            raise ValueError("Tarif de contexte long incomplet.")
    web = prices.get("web_search_per_call")
    if type(web) not in (int, float) or not math.isfinite(web) or web < 0:
        raise ValueError("Tarif de recherche invalide.")


def prepare_provider_batch(cfg, historical, *, count=2):
    """Retourner (configuration de lot, un ou deux clients distincts), sans transport.

    Exige fournisseur explicite, adaptateur historique natif, identité et
    paramètres concordants. Pas de partage de transport injecté ; les
    constructeurs natifs n'effectuent aucun appel. Aucun secret n'est renvoyé
    dans un message ou journal. Ne pas sérialiser les objets clients.
    """
    if type(count) is not int or count not in (1, 2):
        raise ValueError("Nombre de clients natifs invalide.")
    snapshot = Config(deepcopy(cfg.data), cfg.root)
    for flag in ("isolated_documents_enabled", "parallel_documents_enabled",
                 "parallel_provider_clients_enabled"):
        if snapshot.get("runtime", flag, default=False) is not True:
            raise ValueError("Préparation fournisseur parallèle non autorisée.")
    if snapshot.get("runtime", "selected_text_enabled", default=False) is True:
        raise ValueError("Préparation interdite en mode individuel.")
    provider = snapshot.get("provider")
    expected = {"anthropic": AnthropicClient, "openai": OpenAIClient}.get(provider) if type(provider) is str else None
    if expected is None or type(historical) is not expected:
        raise ValueError("Fournisseur explicite et client historique concordant requis.")
    if historical.transport is not None:
        raise ValueError("Transport injecté non admissible à la préparation fournisseur native.")
    _check_prices(snapshot, provider)
    for key in ("daily_usd", "monthly_usd", "per_task_usd"):
        if not _positive_number(snapshot.get("budget", key)):
            raise ValueError("Plafond financier explicite positif requis.")
    if not _positive_number(snapshot.get("missions", "max_usd_per_mission")):
        raise ValueError("Plafond de mission explicite positif requis.")
    clients = tuple(create_llm(snapshot) for _ in range(count))
    if len({id(c) for c in clients}) != count or any(c is historical for c in clients):
        raise ValueError("Clients fournisseurs distincts requis.")
    for client in clients:
        if (type(client) is not expected or client.provider != provider
                or client.transport is not None or not client.api_key
                or client.api_key != historical.api_key or client.timeout != historical.timeout):
            raise ValueError("Paramètres du fournisseur divergents ; aucune admission.")
        if provider == "openai" and (client.url != historical.url
                                      or client.reasoning_effort != historical.reasoning_effort):
            raise ValueError("Paramètres OpenAI divergents ; aucune admission.")
    return snapshot, clients

def ensure_batch_config(live, snapshot):
    """Refuser une nouvelle admission si la configuration en mémoire a changé."""
    if live.data != snapshot.data or live.db_path != snapshot.db_path or live.workspace != snapshot.workspace:
        raise RuntimeError("Configuration du lot modifiée ; arrêt avant nouvelle réservation.")
